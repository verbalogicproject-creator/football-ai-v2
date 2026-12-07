"""Rebuild additive, reviewed passages for clubs whose history review found gaps."""

import argparse
import base64
import gzip
from hashlib import sha256
import json
import os
import shutil
import ssl
import subprocess
from pathlib import Path
import tempfile
from urllib.error import URLError
from urllib.parse import urlsplit

from wiki_source_research import captures, reader

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "files/research/europe"


def digest(text):
    return sha256(text.encode("utf8")).hexdigest()


def fetch_bytes(url):
    response = subprocess.run(
        [
            "curl",
            "-q",
            "--fail",
            "--silent",
            "--show-error",
            "--proto",
            "=https",
            "--max-time",
            "25",
            "--max-filesize",
            "6000000",
            "--write-out",
            "\\n%{http_code}",
            url,
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    data, status = response.stdout.rsplit(b"\n", 1)
    if status != b"200" or len(data) > 6000000:
        raise ValueError("Expected a bounded successful archive response")
    return data


def fetch_pdf(url):
    # The research cache stores documents as text; keep the exact PDF bytes recoverable.
    data = fetch_bytes(url)
    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a PDF document")
    return base64.b64encode(data).decode("ascii")


def fetch_page(url):
    try:
        return captures.fetch_document(url)
    except URLError as exc:
        if not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
        # Use curl's system trust store when Python cannot build the publisher's certificate chain.
        return fetch_bytes(url).decode("utf8")


def pdf_page(state, edition, source):
    checked, encoded = captures.capture(state, edition, source["url"], fetch=fetch_pdf)
    data = base64.b64decode(encoded, validate=True)
    if sha256(data).hexdigest() != source["revision"]:
        raise ValueError("Supplement PDF changed since review")
    page = source["page"]
    if type(page) is not int or page < 1:
        raise ValueError("Expected a positive PDF page number")
    binary = shutil.which("pdftotext")
    if not binary and os.name == "nt" and (git := shutil.which("git")):
        candidate = Path(git).parents[1] / "ucrt64/bin/pdftotext.exe"
        if candidate.is_file():
            binary = str(candidate)
    if not binary:
        raise ValueError(
            "Install pdftotext in the research environment to rebuild PDF supplements"
        )
    with tempfile.TemporaryDirectory() as folder:
        document = Path(folder) / "source.pdf"
        output = Path(folder) / "page.txt"
        document.write_bytes(data)
        subprocess.run(
            [
                binary,
                "-f",
                str(page),
                "-l",
                str(page),
                "-enc",
                "UTF-8",
                "-raw",
                str(document),
                str(output),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        text = " ".join(output.read_text(encoding="utf8").split())
    return checked, [{"section": f"Page {page}", "tag": "p", "text": text}]


def source_passages(source, state, edition, hosts):
    if source["publisher"] == "Wikipedia":
        page, blocks = captures.read_indexed(state, edition, source)
        checked = page["checked"]
    else:
        url = urlsplit(source["url"])
        if url.scheme != "https" or url.netloc not in hosts:
            raise ValueError("Unapproved supplement publisher")
        if source.get("format") == "pdf":
            checked, blocks = pdf_page(state, edition, source)
        else:
            checked, document = captures.capture(
                state, edition, source["url"], fetch=fetch_page
            )
            if digest(document) != source["revision"]:
                raise ValueError("Supplement document changed since review")
            blocks = reader.passages(document)
    indexed = {digest(b["text"]): b for b in blocks if b["tag"] == "p"}
    result = []
    for selection in source["selections"]:
        block = indexed[selection["block_sha256"]]
        text = block["text"][selection["start"] : selection["end"]]
        if not text or len(text) > 1500 or digest(text) != selection["sha256"]:
            raise ValueError("Supplement excerpt changed since review")
        record = {
            k: source[k]
            for k in (
                "title",
                "language",
                "publisher",
                "revision",
                "url",
                "attribution",
            )
        }
        if "evidence_note" in source:
            record["evidence_note"] = source["evidence_note"]
        stable_id = digest(
            json.dumps([source["url"], source["revision"], text], ensure_ascii=False)
        )
        result.append(
            dict(
                record,
                id="supp-" + stable_id[:24],
                checked=checked,
                section=block["section"] or source["title"],
                text=text,
                origin_group=(
                    source["url"]
                    if "entity" not in source
                    else f"wikipedia:{source['language']}:{source['pageid']}"
                ),
            )
        )
    return result


def build(code, state, edition):
    plan = json.loads((DATA / f"supplement-{code}-sources.json").read_bytes())
    roster = json.loads((DATA / f"observations/{code}-teams.json").read_bytes())["body"]
    members = {str(row["id"]) for row in roster["teams"]}
    if (
        plan["competition"] != roster["competition"]["code"]
        or str(plan["season"]) != roster["season"]["startDate"][:4]
        or not set(plan["clubs"]) <= members
    ):
        raise ValueError("Supplement roster scope mismatch")
    output = {}
    for cid, sources in plan["clubs"].items():
        rows = [
            p
            for s in sources
            for p in source_passages(s, state, edition, plan["approved_hosts"])
        ]
        if not rows or len({p["id"] for p in rows}) != len(rows):
            raise ValueError("Empty or duplicate supplement passages")
        output[cid] = rows
    path = DATA / f"supplement-{code}.json.gz"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(
                gzip.compress(json.dumps(output, ensure_ascii=False).encode(), mtime=0)
            )
            tmp.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    print(code, sum(map(len, output.values())), "supplement passages")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("competition", nargs="+", choices=("SA", "PD", "DED"))
    parser.add_argument("--state", type=Path, default=ROOT / ".runtime/europe-wiki")
    parser.add_argument("--edition", default="pilot-2026-27")
    args = parser.parse_args()
    for code in args.competition:
        build(code, args.state, args.edition)
