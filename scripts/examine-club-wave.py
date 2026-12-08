"""Run shared and independent exams with the same frozen edition and retrieval settings."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sqlite3
import sys
import time

from club_workers import read, write

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"


def preflight(league, stage, index, baseline, qa, verifier):
    version = sqlite3.sqlite_version_info
    if not (version >= (3, 51, 3) or version[:2] == (3, 50) and version >= (3, 50, 7)):
        raise ValueError("Qualification WAL requires a patched SQLite runtime")
    edition = stage / "edition.json"
    edition_sha = qa["sha"](edition.read_bytes())
    staged = read(edition)
    archive_sha = qa["sha"](ARCHIVE.read_bytes())
    if staged["code"] != league:
        raise ValueError("Staged edition belongs to another league")
    data = qa["DATA"]
    exam = data / f"holdout-{league}.json"
    exam_sha = qa["sha"](exam.read_bytes())
    freeze = data / "holdout-freeze.json"
    seal = data / "holdout-inputs.json"
    freeze_sha = qa["sha"](freeze.read_bytes())
    seal_sha = qa["sha"](seal.read_bytes())
    feeds = qa["source_pins"](league)
    if (read(freeze)["editions"].get(league) != exam_sha or read(seal)["freeze_sha256"] != freeze_sha
            or read(seal)["competitions"][league]["provider_sha256"] != feeds):
        raise ValueError("Qualification exam or source seal mismatch")
    clubs = {str(club["id"]) for club in staged["clubs"]}
    if clubs != set(read(exam)["clubs"]):
        raise ValueError("Edition roster does not match the holdout")
    if baseline:
        prior = baseline.parent / "edition.json"
        judgment = read(baseline)
        if not judgment:
            raise ValueError("Predecessor grading receipt is empty")
        qa["validate_grade_baseline"](judgment, exam_sha)
        if (judgment["edition_sha256"] != qa["sha"](prior.read_bytes())
                or judgment["freeze_sha256"] != freeze_sha
                or judgment["input_seal_sha256"] != seal_sha or judgment["source_sha256"] != feeds
                or set(judgment["clubs"]) != clubs):
            raise ValueError("Predecessor edition, roster or source pins mismatch")
    else:
        judgment = None
        prior = ROOT / "release/europe/staging" / league / "edition.json"
        if league == "SA":
            prior = prior.parent / "gemini-qualification/SA/edition.json"
    errors = verifier["damaged_renderings"](staged, read(prior))
    for club in staged["clubs"]:
        for story in club["stories"]:
            if set(story["refs"]) - staged["passages"].keys():
                errors.append(f"Missing passage in {club['id']}/{story['id']}")
    if errors:
        raise ValueError("\n".join(errors))
    result = dict(league=league, edition_sha256=edition_sha, archive_sha256=archive_sha,
                  holdout_sha256=exam_sha, exam_sha256=qa["sha"]((data / f"exam-{league}.json").read_bytes()),
                  freeze_sha256=freeze_sha, input_seal_sha256=seal_sha, source_sha256=feeds,
                  sqlite_version=sqlite3.sqlite_version, grade_baseline=judgment and judgment["receipt_sha256"])
    if index:
        from kg_rag_pipeline import bilingual_hybrid
        model = bilingual_hybrid.LocalModel(int(os.getenv("FOOTBALL_EMBED_PORT", "18051")))
        dense = bilingual_hybrid.Index(index, model)
        if (dense.pins["edition"] != edition_sha or dense.pins["league"] != league
                or dense.pins["archive"] != archive_sha):
            raise ValueError("Index does not match the staged edition, league or original archive")
        reranker = bilingual_hybrid.local_reranker(18049)
        index_sha = qa["sha"](index.read_bytes())
        prior_binding = judgment and judgment["runtime_sha256"].get("SA-retrieval")
        if prior_binding:
            previous_indexes = [index, *baseline.parent.glob("*.zip"),
                                *(baseline.parent / "index").glob("*.zip")]
            bindings = (qa["signature"]({
                "route": "dense", "index": qa["sha"](path.read_bytes()),
                "historical_evidence_model": reranker.sha,
            }) for path in dict.fromkeys(previous_indexes))
            if prior_binding not in bindings:
                raise ValueError("Reranker or predecessor dense index does not match the graded baseline")
        result["dense_index"] = {"sha256": index_sha,
                                 "embedding_sha256": model.sha, "reranker_sha256": reranker.sha}
    return result, judgment


def wave_summary(timing, verification, manifest):
    if (verification["receipt"] != timing["holdout_receipt"]
            or verification["edition_sha256"] != timing["edition_sha256"]
            or timing["frozen_grade_hits"] != verification["identical_grading_inputs"]):
        raise ValueError("Wave verification and timing receipts disagree")
    return dict(competition=verification["competition"], targets=verification["targets"],
                newly_qualified=sorted(set(verification["qualified"]) - set(verification["previously_qualified"])),
                lost_qualifications=verification["lost_qualifications"],
                lost_critical_cases=verification["lost_critical_cases"],
                wave_passed=verification["wave_passed"],
                independent=verification["independent"], prior_independent=verification["prior_independent"],
                shared=verification["shared"], diagnostics=manifest.get("diagnostics", []),
                development=manifest.get("development", {}),
                verified_fixes=manifest.get("verified_fixes", []),
                phases_seconds={**manifest.get("phases_seconds", {}),
                                **{key: timing[key] for key in ("shared_seconds", "independent_seconds")}},
                grading={key: timing[key] for key in (
                    "frozen_grade_hits", "preexisting_grade_hits", "newly_graded", "newly_graded_attempts"
                )},
                retries=manifest.get("retries", []),
                human_interventions=manifest.get("human_interventions", []),
                holdout_receipt=timing["holdout_receipt"], edition_sha256=timing["edition_sha256"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("league", choices=("SA", "DED"))
    p.add_argument("staging", type=Path, help="Parent of the league-specific staged directory")
    p.add_argument("--index", type=Path, help="Dense retrieval index for the staged Serie A edition")
    p.add_argument("--club", action="append", type=int, help="Run only an independent diagnostic sample")
    p.add_argument("--grade-baseline", type=Path,
                   help="Reuse a frozen predecessor judgment only for identical grading inputs")
    p.add_argument("--preflight", action="store_true", help="Validate pins and print a receipt without replaying exams")
    p.add_argument("--wave-plan", type=Path, help="Summarize a measured pilot and verify its target clubs")
    args = p.parse_args()
    if (args.league == "SA") != bool(args.index):
        p.error("Supply the staged dense index for SA. DED uses its baseline retrieval route.")
    if (args.preflight or args.wave_plan) and not args.grade_baseline:
        p.error("Supply the signed predecessor receipt for preflight and measured waves.")
    if args.wave_plan and args.club:
        p.error("A measured wave requires the full shared and independent exams.")
    root = args.staging.resolve()
    stage = root / args.league
    for league in ("DED", "SA", "PD"):
        for setting in ("INDEX", "EVIDENCE_PORT", "RETRIEVAL"):
            os.environ.pop(f"FOOTBALL_{league}_{setting}", None)
    os.environ.update(FOOTBALL_QUALIFICATION_STAGING=str(root), FOOTBALL_PROJECT_JOURNAL_WAL="1",
                      FOOTBALL_DATA_ENV_FILE=os.devnull, FOOTBALL_DATA_API="", OPENAI_API_KEY="")
    if args.index:
        os.environ.update(FOOTBALL_SA_INDEX=str(args.index.resolve()), FOOTBALL_SA_RETRIEVAL="dense",
                          FOOTBALL_SA_EVIDENCE_PORT="18049")
    sys.path.insert(0, str(ROOT / "files/pipeline"))
    qa = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
    verifier = runpy.run_path(str(ROOT / "scripts/verify-club-wave.py"))
    checks, grade_baseline = preflight(args.league, stage, args.index, args.grade_baseline, qa, verifier)
    run_digest = qa["runtime_digests"]()
    checks["runtime_sha256"] = run_digest
    manifest = read(args.wave_plan) if args.wave_plan else None
    if manifest is not None:
        targets = set(map(str, manifest.get("targets", [])))
        eligible = {cid for cid, club in grade_baseline["clubs"].items() if not club["qualified"]}
        if manifest.get("league") != args.league or not targets or not targets <= eligible:
            p.error("The wave plan must identify eligible target clubs from the pinned league.")
        if (manifest.get("edition_sha256") != checks["edition_sha256"]
                or manifest.get("predecessor_receipt") != checks["grade_baseline"]):
            p.error("The candidate edition or predecessor receipt differs from the frozen wave plan.")
    if args.preflight:
        print(json.dumps(checks, indent=2))
        return
    qa["use_project_temp"]()
    write(stage / "preflight.json", checks)
    path = stage / "edition.json"
    edition_sha = checks["edition_sha256"]
    frozen_paths = {
        path: edition_sha,
        qa["DATA"] / f"holdout-{args.league}.json": checks["holdout_sha256"],
        qa["DATA"] / f"exam-{args.league}.json": checks["exam_sha256"],
        qa["DATA"] / "holdout-freeze.json": checks["freeze_sha256"],
        qa["DATA"] / "holdout-inputs.json": checks["input_seal_sha256"],
    }
    def ensure_frozen():
        if (any(digest != qa["sha"](file.read_bytes()) for file, digest in frozen_paths.items())
                or qa["source_pins"](args.league) != checks["source_sha256"]
                or qa["runtime_digests"]() != run_digest):
            raise ValueError("Edition, exam, source or runtime changed between exams")
    before = {f.stem for f in (qa["CACHE"] / "grades").glob("*.json")}
    start = time.time()
    if args.club:
        qa["replay"](args.league, 180, args.club, grade_baseline)
        ensure_frozen()
        return
    examine = runpy.run_path(str(ROOT / "scripts/examine-europe.py"))["examine"]
    examine(args.league, stage)
    shared_finished = time.time()
    ensure_frozen()
    qa["replay"](args.league, 180, grade_baseline=grade_baseline)
    ensure_frozen()
    finished = time.time()
    independent = read(stage / "holdout.json")
    shared = read(stage / "replay.json")
    if shared["runtime_sha256"] != independent["runtime_sha256"] or shared["edition_sha256"] != edition_sha:
        raise ValueError("Receipt mismatch between exams")
    grades = [c["grader"] for c in independent["clubs"].values()]
    frozen = [g for g in grades if "reused_from" in g]
    hits = [g for g in grades if "reused_from" not in g and g["input_sha256"] in before]
    new = [g for g in grades if "reused_from" not in g and g["input_sha256"] not in before]
    timing = dict(started=start, shared_finished=shared_finished, finished=finished,
          shared_seconds=shared_finished-start, independent_seconds=finished-shared_finished,
          frozen_grade_hits=len(frozen), preexisting_grade_hits=len(hits), newly_graded=len(new),
          newly_graded_attempts=sum(g["attempts"] for g in new),
          holdout_receipt=independent["receipt_sha256"], edition_sha256=edition_sha)
    write(stage / "exam-timing.json", timing)
    if manifest is not None:
        verified = verifier["verify"](args.league, stage, args.grade_baseline.parent, sorted(targets))
        write(stage / "wave-verification.json", verified)
        write(stage / "wave-summary.json", wave_summary(timing, verified, manifest))
        if not verified["wave_passed"]:
            raise SystemExit("Candidate did not pass the club-wave gate")

if __name__ == "__main__":
    main()
