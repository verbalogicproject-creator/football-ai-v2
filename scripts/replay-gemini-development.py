"""Replay the club workers' independently written development questions through HTTP."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline"))
from kg_rag_pipeline import bilingual_archive
from kg_rag_pipeline.bilingual_supporters import normal

QA = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
PACK = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"


def load_cases(folders, league="SA"):
    cases = []
    pins = {}
    for path in sorted(folders):
        club = path.parent.name
        if not club.isdecimal() or club in pins:
            raise ValueError(f"Duplicate or invalid worker club at {path}")
        data = path.read_bytes()
        pins[club] = hashlib.sha256(data).hexdigest()
        rows = json.loads(data)
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"Empty or invalid assignment at {path}")
        archive = bilingual_archive.index(PACK, PACK.stat().st_mtime_ns, f"{league}-{club}")
        for case in rows:
            if case["language"] not in {"en", QA["LANG"][league]} or not all(
                isinstance(case[k], str) and case[k].strip()
                for k in ("question", "topic", "ref", "expected")
            ):
                raise ValueError(f"Invalid case for club {club}")
            _, record = archive.citation(case["ref"])
            cases.append((club, case, record))
    if not cases:
        raise ValueError("No club results to replay")
    return cases, pins


def replay(client, index, club, case, record, league="SA", season=2026):
    response = client.post(
        "/api/projects/holdout/fans/chat",
        json=dict(club_id=f"{league}-{season}-{club}", message=case["question"],
                  timezone="UTC", conversation_id=f"worker-dev-{index}"),
    )
    response.raise_for_status()
    reply = response.json()
    opened_refs, matching = [], []
    for source in reply["sources"]:
        reopened = client.get(source["url"])
        reopened.raise_for_status()
        body = reopened.json()
        if body.get("ref", source["ref"]) != source["ref"] or not (
            body.get("effective") or body.get("original")
        ):
            raise ValueError(f"Citation did not reopen for club {club}")
        opened_refs.append(source["ref"])
        evidence = QA["extract_evidence"](body)
        if isinstance(evidence, dict) and all(
            evidence.get(k) == record[k] for k in ("url", "revision", "passage")
        ):
            matching.append(source["ref"])
    answer = reply["response"]
    fact_ok = normal(case["expected"]) in normal(answer)
    language_ok = reply.get("discussion", {}).get("language") == case["language"]
    return dict(case, club=club, answer=answer, opened_refs=opened_refs,
                matching_refs=matching, fact_ok=fact_ok, language_ok=language_ok,
                passed=bool(fact_ok and language_ok and matching))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--club", action="append")
    parser.add_argument("--league", choices=("SA", "DED"), default="SA")
    args = parser.parse_args()
    paths = (args.directory / c / "result.json" for c in args.club) if args.club else (
        args.directory.glob("*/result.json")
    )
    cases, pins = load_cases(paths, args.league)
    stage = Path(os.getenv("FOOTBALL_QUALIFICATION_STAGING", ROOT / "release/europe/staging"))
    edition_path = stage / args.league / "edition.json"
    edition = edition_path.read_bytes()
    metadata = json.loads(edition)
    if metadata["code"] != args.league:
        raise ValueError("Edition league does not match the worker assignment")
    runtime = QA["runtime_digests"]()
    with QA["candidate_client"](args.league, edition, set(pins)) as client:
        rows = [replay(client, i, club, case, record, args.league, metadata["season"])
                for i, (club, case, record) in enumerate(cases)]
    if runtime != QA["runtime_digests"]() or edition != edition_path.read_bytes():
        raise ValueError("Candidate changed during development replay")
    result = dict(fixture_sha256=pins, edition_sha256=hashlib.sha256(edition).hexdigest(),
                  runtime_sha256=runtime, rows=rows, passed=sum(r["passed"] for r in rows),
                  total=len(rows))
    QA["write"](args.output, result)
    print(f"{result['passed']}/{len(rows)} passed across {len(pins)} clubs")


if __name__ == "__main__":
    main()
