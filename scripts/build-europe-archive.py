"""Package pinned passages by page, retaining their original IDs and attribution."""

from pathlib import Path
import gzip
import io
import os
from tempfile import NamedTemporaryFile
import json

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "files/research/europe"
OUTPUT = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"


def write_archive(path, data):
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, filename="", mode="wb", mtime=0) as archive:
        archive.write(data)
    payload = compressed.getvalue()
    if path.exists() and path.read_bytes() == payload:
        return
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(payload)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def main():
    clubs = {}
    count = 0
    for code in ("DED", "PD", "SA"):
        raw = json.loads(
            gzip.decompress((INPUT / f"archive-{code}.json.gz").read_bytes())
        )
        supplement_path = INPUT / f"supplement-{code}.json.gz"
        if supplement_path.exists():
            for club, additions in json.loads(
                gzip.decompress(supplement_path.read_bytes())
            ).items():
                current = {record["id"]: record for record in raw.setdefault(club, [])}
                for record in additions:
                    if record["id"] in current and current[record["id"]] != record:
                        raise ValueError(f"Conflicting archived passage {record['id']}")
                    current[record["id"]] = record
                raw[club] = list(current.values())
        for club, passages in raw.items():
            pages = {}
            ids = set()
            for p in passages:
                if p["id"] in ids:
                    raise ValueError(f"Duplicate passage {p['id']}")
                ids.add(p["id"])
                meta = {
                    field: p[field]
                    for field in p
                    if field not in {"id", "section", "text"}
                }
                page = pages.setdefault(
                    tuple(sorted(meta.items())), {"meta": meta, "rows": []}
                )
                page["rows"].append([p["id"], p["section"], p["text"]])
                count += 1
            clubs[f"{code}-{club}"] = list(pages.values())
    encoded = json.dumps(
        clubs, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode()
    write_archive(OUTPUT, encoded)
    print(f"{count} passages for {len(clubs)} clubs in {OUTPUT.stat().st_size:,} bytes")

    results = {
        code: json.loads(
            gzip.decompress((INPUT / f"local-matches-{code}.json.gz").read_bytes())
        )
        for code in ("SA", "PD", "DED")
    }
    output = OUTPUT.with_name("results-europe.json.gz")
    blob = json.dumps(
        results, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    write_archive(output, blob)
    print(
        f"{sum(len(x['matches']) for x in results.values())} historical results in {output.stat().st_size:,} bytes"
    )


if __name__ == "__main__":
    main()
