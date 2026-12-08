"""Serve a verified league candidate on loopback for a moderated supporter session."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
from threading import Event
from zipfile import ZipFile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="Directory containing the league staging folder")
    parser.add_argument("--league", choices=("SA", "DED"), default="SA")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    stage = args.candidate.resolve()
    league = args.league
    edition = (stage / league / "edition.json").read_bytes()
    receipt = json.loads((stage / league / "holdout.json").read_bytes())
    edition_sha = hashlib.sha256(edition).hexdigest()
    indexes = []
    for directory in (stage / "index", stage / "SA/index"):
        for path in directory.glob("SA-*.zip"):
            with ZipFile(path) as archive:
                if json.loads(archive.read("metadata.json"))[0]["edition"] == edition_sha:
                    indexes.append(path)
    if league == "SA" and len(indexes) != 1:
        parser.error("The candidate directory must contain one pinned Serie A index.")
    os.environ.update(
        FOOTBALL_QUALIFICATION_STAGING=str(stage),
        FOOTBALL_PROJECT_JOURNAL_WAL="1",
    )
    if league == "SA":
        os.environ.update(FOOTBALL_SA_RETRIEVAL="dense", FOOTBALL_SA_EVIDENCE_PORT="18049",
                          FOOTBALL_SA_INDEX=str(indexes[0]))
    else:
        for setting in ("INDEX", "EVIDENCE_PORT", "RETRIEVAL"):
            os.environ.pop(f"FOOTBALL_SA_{setting}", None)
            os.environ.pop(f"FOOTBALL_DED_{setting}", None)
    sys.path.insert(0, str(root / "files/pipeline"))
    from kg_rag_pipeline import bilingual_hybrid

    qa = runpy.run_path(str(root / "scripts/qualify-europe-holdout.py"))
    if (
        receipt["receipt_sha256"] != qa["signature"]({k: v for k, v in receipt.items() if k != "receipt_sha256"})
        or not receipt.get("qualified") and league == "DED"
        or edition_sha != receipt["edition_sha256"]
        or qa["runtime_digests"]() != receipt["runtime_sha256"]
    ):
        parser.error("The edition or runtime differs from the independent receipt.")
    if league == "SA":
        index_path = indexes[0]
        index = bilingual_hybrid.open_index(
            index_path, index_path.stat().st_mtime_ns, int(os.getenv("FOOTBALL_EMBED_PORT", "18051"))
        )
        if index.pins["edition"] != edition_sha:
            parser.error("The retrieval index belongs to a different edition.")
    qa["use_project_temp"]()
    ids = {str(c["id"]) for c in json.loads(edition)["clubs"]}
    with qa["candidate_client"](league, edition, ids) as client:
        page = client.get("/")
        page.raise_for_status()
        print(f'Supporter preview: {page.url.rstrip("/")}/?project=holdout', flush=True)
        print(f"Edition SHA-256: {edition_sha}", flush=True)
        print(f'Independent receipt: {receipt["receipt_sha256"]}', flush=True)
        print("Save session notes before stopping the preview with Ctrl+C.", flush=True)
        try:
            Event().wait()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
