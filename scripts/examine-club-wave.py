"""Run shared and independent exams with the same frozen edition and retrieval settings."""
import argparse
import os
from pathlib import Path
import runpy
import sys
import time

from club_workers import read, write

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("league", choices=("SA", "DED"))
    p.add_argument("staging", type=Path, help="Parent of the league-specific staged directory")
    p.add_argument("--index", type=Path, help="Dense retrieval index for the staged Serie A edition")
    p.add_argument("--club", action="append", type=int, help="Run only an independent diagnostic sample")
    p.add_argument("--grade-baseline", type=Path,
                   help="Reuse a frozen predecessor judgment only for identical grading inputs")
    args = p.parse_args()
    if (args.league == "SA") != bool(args.index):
        p.error("Supply the staged dense index for SA. DED uses its baseline retrieval route.")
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
    qa["use_project_temp"]()
    path = stage / "edition.json"
    edition_sha = qa["sha"](path.read_bytes())
    staged = read(path)
    previous = ROOT / "release/europe/staging" / args.league
    if args.league == "SA":
        previous = previous / "gemini-qualification/SA"
    errors = runpy.run_path(str(ROOT / "scripts/verify-club-wave.py"))["damaged_renderings"](staged, read(previous / "edition.json"))
    for club in staged["clubs"]:
        for story in club["stories"]:
            if set(story["refs"]) - staged["passages"].keys():
                errors.append(f"Missing passage in {club['id']}/{story['id']}")
    if errors:
        raise ValueError("\n".join(errors))
    if args.index:
        from kg_rag_pipeline import bilingual_hybrid
        archive = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"
        index = bilingual_hybrid.Index(args.index, bilingual_hybrid.LocalModel(int(os.getenv("FOOTBALL_EMBED_PORT", "18051"))))
        if (index.pins["edition"] != edition_sha or index.pins["league"] != args.league
                or index.pins["archive"] != qa["sha"](archive.read_bytes())):
            raise ValueError("Index does not match the staged edition, league or original archive")
    run_digest = qa["runtime_digests"]()
    def ensure_frozen():
        if edition_sha != qa["sha"]((stage / "edition.json").read_bytes()) or qa["runtime_digests"]() != run_digest:
            raise ValueError("Edition or runtime changed between exams")
    before = {f.stem for f in (qa["CACHE"] / "grades").glob("*.json")}
    grade_baseline = read(args.grade_baseline) if args.grade_baseline else None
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
    write(stage / "exam-timing.json", dict(started=start, shared_finished=shared_finished, finished=finished,
          shared_seconds=shared_finished-start, independent_seconds=finished-shared_finished,
          frozen_grade_hits=len(frozen), preexisting_grade_hits=len(hits), newly_graded=len(new),
          newly_graded_attempts=sum(g["attempts"] for g in new),
          holdout_receipt=independent["receipt_sha256"], edition_sha256=edition_sha))

if __name__ == "__main__":
    main()
