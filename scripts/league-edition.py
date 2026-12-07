"""Create a pinned league manifest and plan missing work without making network calls."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[1]
LANG = {"SA": "it", "PD": "es", "DED": "nl"}
REQUIREMENTS = {"identity": 1, "ground": 1, "tradition": 1, "rivalry": 1, "legend": 5, "defining_victory": 5, "painful_defeat": 1, "turning_point": 1}
ROUTES = {
    "evidence_absent_from_corpus": "wiki-source",
    "evidence_absent_from_first_ten": "retrieval-evaluation",
    "evidence_ranked_too_low": "ranking-evaluation",
    "evidence_ignored_or_misused_in_answer": "answer-construction",
}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_manifest(code):
    data = ROOT / "files/research/europe"
    paths = {"roster": data / "observations" / f"{code}-teams.json", "identities": data / f"{code}-identities.json", "source_policy": data / f"{code}-sources.json", "supplement_policy": data / f"supplement-{code}-sources.json"}
    roster, identities, policy = (read(paths[k]) for k in ("roster", "identities", "source_policy"))
    body = roster["body"]
    ids = [str(c["id"]) for c in body["teams"]]
    if body["competition"]["code"] != code or len(ids) != len(set(ids)) or set(ids) != set(identities["clubs"]):
        raise ValueError("Roster and reviewed club identities must match")
    if policy["competition"] != code or int(policy["season"]) != int(body["season"]["startDate"][:4]):
        raise ValueError("Source policy competition or season mismatch")
    supplement = read(paths["supplement_policy"])
    return {"schema": 1, "competition": code, "season": body["season"]["startDate"][:4], "roster_observed": roster["observed"], "languages": ["en", LANG[code]], "inputs": {k: {"path": p.relative_to(ROOT).as_posix(), "sha256": sha(p)} for k, p in paths.items()}, "source_policy": {"wikipedia": "revision-pinned passages with attribution", "official_hosts": sorted(set(policy["approved_hosts"] + supplement["approved_hosts"])), "discovery_snippets_are_evidence": False}, "coverage": {"distinct_subjects": REQUIREMENTS, "minimum_eras": 2}, "release_order": ["SA", "PD", "DED"], "release_gates": ["bilingual", "citations", "premier_league_compatibility", "independent_holdout", "genuine_supporters"]}


def queue(manifest, stage):
    if manifest.get("schema") != 1:
        raise ValueError("Unsupported manifest")
    stale = [k for k, entry in manifest["inputs"].items() if not (ROOT / entry["path"]).is_file() or sha(ROOT / entry["path"]) != entry["sha256"]]
    if stale:
        return {"status": "stale_manifest", "refresh_inputs": stale, "work": []}
    edition_path = stage / "edition.json"
    edition = read(edition_path)
    if edition["code"] != manifest["competition"] or str(edition["season"]) != manifest["season"]:
        raise ValueError("Candidate does not match manifest")
    roster = read(ROOT / manifest["inputs"]["roster"]["path"])["body"]["teams"]
    if {c["id"] for c in edition["clubs"]} != {c["id"] for c in roster} or len(edition["clubs"]) != len(roster):
        raise ValueError("Candidate roster does not match manifest")
    work = []
    for club in edition["clubs"]:
        grouped = {}
        for story in club["stories"]:
            grouped.setdefault(story["topic"], set()).add(story.get("subject", story["id"]).strip().casefold())
        for topic, required in manifest["coverage"]["distinct_subjects"].items():
            missing = required - len(grouped.get(topic, set()))
            if missing > 0:
                work.append({"club_id": str(club["id"]), "topic": topic, "missing": missing, "route": "wiki-source", "reason": "unfilled_story_slot"})
        eras = {s.get("era") for s in club["stories"] if type(s.get("era")) is int}
        if len(eras) < manifest["coverage"]["minimum_eras"] and not club.get("era_exception_review"):
            work.append({"club_id": str(club["id"]), "topic": "eras", "missing": manifest["coverage"]["minimum_eras"] - len(eras), "route": "wiki-source", "reason": "unfilled_era_coverage"})
    qa = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
    replay_path = stage / "replay.json"
    replay = read(replay_path) if replay_path.is_file() else {}
    pack = ROOT / "files/pipeline/kg_rag_pipeline/packs/football"
    exam = ROOT / "files/research/europe" / f"exam-{manifest['competition']}.json"
    expected = {"edition_sha256": edition_path, "exam_sha256": exam, "feed_sha256": pack / "matchday-europe.json.gz", "bulletins_sha256": pack / "club-bulletins.json", "identities_sha256": pack / "identities-europe.json", "archive_sha256": pack / "history-europe.json.gz", "historical_results_sha256": pack / "results-europe.json.gz"}
    replay_current = bool(replay) and replay.get("runtime_sha256") == qa["runtime_digests"]() and all(replay.get(k) == (sha(p) if p.exists() else None) for k, p in expected.items())
    if replay_current:
        for row in replay["rows"]:
            if not row["passed"]:
                work.append({"case_id": row["id"], "club_id": row["club"], "topic": row["behavior"], "language": row["language"], "route": "triage", "reason": "failed_shared_replay_unclassified"})
    else:
        work.append({"route": "replay", "reason": "missing_or_stale_shared_replay"})
    diag_path = stage / "retrieval-diagnostics.json"
    diagnostics = "missing"
    if diag_path.exists():
        diag = read(diag_path)
        holdout = stage / "holdout.json"
        valid_receipt = diag.get("receipt_sha256") == qa["signature"]({k: v for k, v in diag.items() if k != "receipt_sha256"})
        result = read(holdout) if holdout.is_file() else {}
        data = ROOT / "files/research/europe"
        exam = data / f"holdout-{manifest['competition']}.json"
        freeze = data / "holdout-freeze.json"
        seal = data / "holdout-inputs.json"
        current_holdout = (
            result.get("receipt_sha256") == diag.get("chat_receipt_sha256")
            and result.get("receipt_sha256") == qa["signature"]({k: v for k, v in result.items() if k != "receipt_sha256"})
            and result.get("scope") == "full_league"
            and result.get("matches_current_inputs") is True
            and all(p.is_file() for p in (exam, freeze, seal))
            and result.get("holdout_sha256") == diag.get("holdout_sha256") == sha(exam)
            and result.get("freeze_sha256") == sha(freeze)
            and result.get("input_seal_sha256") == sha(seal)
            and result.get("source_sha256") == qa["source_pins"](manifest["competition"], data)
        )
        current = valid_receipt and current_holdout and result.get("runtime_sha256") == diag.get("runtime_sha256") == qa["runtime_digests"]() and result.get("edition_sha256") == diag.get("edition_sha256") == sha(edition_path)
        diagnostics = "current" if current else "stale"
        if diagnostics == "current":
            for case_id, case in diag["cases"].items():
                category = case.get("category")
                if category:
                    if category not in ROUTES:
                        raise ValueError(f"Unknown diagnosis: {category}")
                    work.append({"case_id": case_id, "topic": case["topic"], "language": case["lang"], "route": ROUTES[category], "reason": category})
    if diagnostics != "current":
        work.append({"route": "retrieval-evaluation", "reason": "missing_or_stale_holdout_and_diagnostics"})
    return {"status": "ready", "replay": "current" if replay_current else "stale_or_missing", "diagnostics": diagnostics, "counts_by_route": dict(Counter(item["route"] for item in work)), "work": work}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("manifest", "queue"))
    parser.add_argument("competition", choices=LANG)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    if args.action == "manifest":
        result = make_manifest(args.competition)
    else:
        if not args.manifest:
            parser.error("queue requires --manifest")
        manifest = read(args.manifest)
        if manifest["competition"] != args.competition:
            parser.error("manifest competition mismatch")
        result = queue(manifest, ROOT / "release/europe/staging" / args.competition)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
