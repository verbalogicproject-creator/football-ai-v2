"""Pin bilingual IFA club histories with the wiki-source reader."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from urllib.error import URLError

from wiki_source_research import reader


def save(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        output.write(json.dumps(value, ensure_ascii=False, sort_keys=True).encode())
    Path(output.name).replace(path)


def capture(root, club, lang):
    store = root / "sources/wiki"
    binding = store / f"{club['team_id']}-{lang}-binding.json"
    specification = club["pages"][lang]
    reader.rate_store.set(store)
    errors = []
    for _ in range(2):
        try:
            if binding.exists():
                saved = json.loads(binding.read_bytes())
                if saved["specification"] == specification and (store / saved["capture"]).is_file():
                    captured = (store / saved["capture"]).read_bytes()
                    digest = sha256(captured).hexdigest()
                    pinned, _ = json.loads(captured)
                    if (pinned["entity"], pinned["language"], pinned["revision"]) != (
                        saved["identity"], lang, saved["revision"]
                    ) or saved.get("capture_sha256", digest) != digest:
                        raise ValueError("Saved capture failed its binding check")
                    if "capture_sha256" not in saved:
                        saved["capture_sha256"] = digest
                        save(binding, saved)
                    return saved
            page = reader.resolve(specification["title"], lang)
            rev = specification.get("revision", page["revision"])
            path = store / f"{lang}-{rev}.json"
            if path.exists():
                prior, _ = json.loads(path.read_bytes())
                if any(prior[k] != page[k] for k in ("pageid", "entity", "language")) or prior["revision"] != rev:
                    raise ValueError("Saved Wikipedia capture belongs to another identity or revision")
            else:
                parsed = reader.fetch(lang, action="parse", oldid=rev, prop="text|revid")["parse"]
                if (parsed["pageid"], parsed["revid"]) != (page["pageid"], rev):
                    raise ValueError("Requested Wikipedia revision belongs to another page")
                page.update(revision=rev, url=f"https://{lang}.wikipedia.org/wiki/Special:PermanentLink/{rev}")
                save(path, [page, reader.passages(parsed["text"])])
            receipt = dict(team_id=club["team_id"], language=lang, specification=specification,
                           identity=page["entity"], revision=rev, capture=path.name,
                           capture_sha256=sha256(path.read_bytes()).hexdigest(), errors=errors)
            save(binding, receipt)
            return receipt
        except (OSError, ValueError, URLError, KeyError) as error:
            errors.append(f"{type(error).__name__}: {error}")
    return dict(team_id=club["team_id"], language=lang, errors=errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    roster = json.loads((args.root / "sources/roster.json").read_bytes())
    members = {row["team_id"] for row in roster["roster"]}
    clubs = json.loads(args.input.read_bytes())["clubs"]
    if {club["team_id"] for club in clubs} - members:
        parser.error("Wikipedia inputs include a team outside the IFA roster capture")
    (args.root / "sources/wiki").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(capture, args.root, club, lang) for club in clubs for lang in ("en", "he")]
        receipts = [job.result() for job in jobs]
    output = {}
    for i, club in enumerate(clubs):
        sources = receipts[2 * i:2 * i + 2]
        identities = {source.get("identity") for source in sources}
        verified = len(identities) == 1 and None not in identities and (
            not club.get("entity") or club["entity"] in identities
        )
        output[str(club["team_id"])] = dict(same_entity=verified, sources=sources)
    save(args.receipt, output)
    print(f"Captured paired histories for {sum(row['same_entity'] for row in output.values())}/{len(clubs)} roster clubs")
    return 0 if all(row["same_entity"] for row in output.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
