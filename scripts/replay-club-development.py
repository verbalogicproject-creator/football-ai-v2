"""Replay frozen club development questions and reopen the evidence for each answer."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline"))
from kg_rag_pipeline.bilingual_supporters import normal

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("fixture", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
data = args.fixture.read_bytes()
pins = {
    "qualification-development-milan.json": "4e3d1e398714d7c0e54bbf3a00939f887aeb0faf9dae7f1bf0cdf862aaad6e1f",
    "qualification-development-transfer.json": "289983956c93d202dfa61c2899f8f67c9fa29610999a244306a30d22ba9fd31c",
    "qualification-development-origins.json": "096901120b56a81a1e5f9dfab54169bfbdadd39cb1ce289e09825fe16ce33fa7",
}
if pins.get(args.fixture.name) != hashlib.sha256(data).hexdigest():
    parser.error("Unknown or modified development fixture")
cases = json.loads(data)
qa = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
stage = Path(os.getenv("FOOTBALL_QUALIFICATION_STAGING", ROOT / "release/europe/staging")) / "SA"
edition = (stage / "edition.json").read_bytes()
rows = []
with qa["candidate_client"](
    "SA", edition, {r["club"] for r in cases}, diagnose=True
) as client:
    for i, case in enumerate(cases):
        response = client.post(
            "/api/projects/holdout/fans/chat",
            json=dict(
                club_id="SA-2026-" + case["club"],
                message=case["question"],
                timezone="UTC",
                conversation_id=f"fresh-dev-{i}",
            ),
        )
        response.raise_for_status()
        body = response.json()
        answer = normal(body["response"])
        required = all(
            any(normal(term) in answer for term in group.split("|"))
            for group in case["required"].split(";")
        )
        refs = []
        for source in body["sources"]:
            ref = source["ref"]
            opened = client.get(source["url"])
            opened.raise_for_status()
            record = opened.json()
            if (
                not (record.get("original") or record.get("effective"))
                or record.get("ref", ref) != ref
            ):
                raise ValueError("Citation did not reopen")
            refs.append(ref)
        ranked = [c["ref"] for c in client.ranking["candidates"]]
        accepted = set(case["acceptable_refs"])
        passed = bool(
            required
            and accepted.intersection(refs)
            and body.get("discussion", {}).get("language") == case["language"]
        )
        rows.append(
            dict(
                question=case["question"],
                answer=body["response"],
                refs=refs,
                ranked=ranked,
                stages=client.ranking["stages"],
                passed=passed,
            )
        )
        print(
            i + 1, passed, bool(accepted.intersection(ranked)), body["response"][:200]
        )
report = dict(
    fixture_sha256=hashlib.sha256(data).hexdigest(),
    edition_sha256=hashlib.sha256(edition).hexdigest(),
    runtime_sha256=qa["runtime_digests"](),
    rows=rows,
)
args.output.write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
)
