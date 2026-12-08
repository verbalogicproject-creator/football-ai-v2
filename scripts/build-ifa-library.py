"""Compile reviewed club YAML and pinned sources into a supporter library."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from urllib.parse import urlparse

from kg_rag_pipeline.supporter_guard import directive


YAML_READER = """
const fs = require('node:fs'), yaml = require('js-yaml');
console.log(JSON.stringify(process.argv.slice(1).map(p => yaml.load(fs.readFileSync(p, 'utf8'), { schema: yaml.JSON_SCHEMA }))));
"""
PUBLISHERS = {"www.football.org.il", "www.maccabi-tlv.co.il", "www.uefa.com",
              "www.tel-aviv.gov.il", "www.hapoelta.org.il", "www.hapoelta.com"}


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sources(root, spec):
    if "revision" in spec:
        lang, rev = spec["language"], spec["revision"]
        page, blocks = json.loads((root / "wiki" / f"{lang}-{rev}.json").read_bytes())
        if page["entity"] != spec["entity"] or page["revision"] != rev:
            raise ValueError("Wikipedia pin does not match the reviewed identity")
        block = next(b for b in blocks if spec["anchor"] in b["text"])
        return dict(type="wikipedia", **page, section=block["section"], passage=block["text"])
    disk = (root / spec["capture"]).resolve(strict=True)
    if not disk.is_relative_to(root.resolve()):
        raise ValueError("Capture escapes the input directory")
    url = urlparse(spec["url"])
    if url.scheme != "https" or url.netloc not in PUBLISHERS:
        raise ValueError(f"Unreviewed publisher {url.netloc}")
    capture = disk.read_bytes()
    if spec["passage"] not in capture.decode("utf8"):
        raise ValueError(f"Passage not found in {disk.name}")
    return dict(type="primary", **{k: spec[k] for k in (
        "language", "url", "title", "publisher", "checked", "passage"
    )}, capture_sha256=sha256(capture).hexdigest())


def build(db, folder, root, pack):
    db.executescript("""
        pragma user_version=1;
        create table profile(club_id text primary key,data text not null);
        create table record(club_id text,ordinal integer,data text not null,primary key(club_id,ordinal));
        create table source(ref text primary key,data text not null);
    """)
    seen = set()
    for directory in sorted(folder.iterdir()):
        if not directory.is_dir():
            continue
        files = [directory / (name + ".yaml") for name in ("profile", "people", "stories", "matches")]
        profile, *documents = json.loads(subprocess.check_output(
            ["node", "-e", YAML_READER, *map(str, files)]
        ))
        club = pack[directory.name]
        if profile["club_id"] != club["id"] or profile["entity"] != club["entity"] or directive(profile):
            raise ValueError(f"Club binding mismatch: {directory.name}")
        db.execute("insert into profile values (?,?)", (club["id"], encode(profile)))
        for index, record in enumerate(r for doc in documents for r in doc["records"]):
            if record["id"] in seen or not record["beats"] or directive(record):
                raise ValueError(f"Duplicate or empty record {record['id']}")
            seen.add(record["id"])
            for beat in record["beats"]:
                if not all(beat.get(lang) for lang in ("en", "he")):
                    raise ValueError(f"Missing bilingual content in {record['id']}")
                refs = []
                for spec in beat.pop("evidence"):
                    if isinstance(spec, str):
                        refs.append(spec)
                        continue
                    source = sources(root, spec)
                    if directive(source):
                        raise ValueError("Source requires review")
                    data = encode(source)
                    ref = "history-ifa-library-" + sha256(data.encode()).hexdigest()[:32]
                    db.execute("insert or ignore into source values (?,?)", (ref, data))
                    refs.append(ref)
                if not refs:
                    raise ValueError(f"Missing evidence for {record['id']}")
                beat["refs"] = list(dict.fromkeys(refs))
            db.execute("insert into record values (?,?,?)", (club["id"], index, encode(record)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("yaml", "sources", "pack", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    pack = json.loads(args.pack.read_bytes())
    clubs = {club["id"]: club for club in pack["clubs"]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        path = Path(tmp) / "edition.sqlite"
        with closing(sqlite3.connect(path)) as db, db:
            build(db, args.yaml, args.sources, clubs)
            referenced = {ref for data, in db.execute("select data from record")
                          for beat in json.loads(data)["beats"] for ref in beat["refs"]}
            new = {ref for ref, in db.execute("select ref from source")}
            if referenced - new - pack["sources"].keys():
                raise ValueError("Library refers to a source outside the edition")
        path.replace(args.output)
    print(sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
