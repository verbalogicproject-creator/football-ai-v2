"""Rebuild a six-club queue in an empty directory, then exercise a real interrupted assignment."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

from club_workers import read, write

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/research-gemini-club-development.py"


def invoke(args, *, stale=False):
    result = subprocess.run([sys.executable, str(RUNNER), *map(str, args)], cwd=ROOT,
                            capture_output=True, text=True, encoding="utf8", errors="replace")
    if stale:
        if result.returncode == 0 or "stale" not in result.stderr:
            raise RuntimeError("Expected a stale-input error: " + result.stderr[-400:])
    elif result.returncode:
        raise RuntimeError(result.stderr[-1800:])


def rehearse(staging, output):
    checks = {}
    manifest_rows = []
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as workspace:
        fresh = Path(workspace)
        for code in ("SA", "DED"):
            league = fresh / code
            league.mkdir()
            for name in ("edition.json", "holdout.json"):
                shutil.copy2(staging / code / name, league / name)
            cli = ["--league", code, "--edition", league / "edition.json", "--receipt", league / "holdout.json",
                   "--holdout", ROOT / "files/research/europe" / f"holdout-{code}.json"]
            manifest = league / "preview.json"
            invoke(cli + ["--output", manifest, "--preview", "--limit", "3"])
            report = league / "checked.json"
            invoke(cli + ["--manifest", manifest, "--check-manifest", "--output", report])
            saved = read(manifest)
            if len(saved["assignments"]) != 3:
                raise ValueError("Expected three clubs per league")
            invalid = dict(saved, archive_sha256="0" * 64)
            write(league / "stale.json", invalid)
            invoke(cli + ["--manifest", league / "stale.json", "--check-manifest", "--output", report], stale=True)
            invalid = read(manifest)
            invalid["assignments"][-1]["input_sha256"] = "0" * 64
            write(league / "stale.json", invalid)
            invoke(cli + ["--manifest", league / "stale.json", "--limit", "1", "--resume", "--output", league / "never"], stale=True)
            if (league / "never").exists():
                raise ValueError("Stale queue was dispatched")
            checks[code] = dict(read(report), stale_archive_rejected=True, stale_outside_prefix_rejected=True)
            write(output / (code.lower() + "-preview.json"), saved)
            manifest_rows.extend(dict(league=code, **row) for row in saved["assignments"])
            if code != "SA":
                continue
            jobs = league / "work"
            cmd = cli + ["--manifest", manifest, "--limit", "1", "--resume", "--parallel", "1", "--output", jobs]
            # Interrupt exactly at the review boundary after the real streamed Builder's checkpoint.
            with patch("club_workers.audit_claims", side_effect=InterruptedError("rehearsal")), patch.object(
                sys, "argv", [str(RUNNER), *map(str, cmd)]
            ):
                try:
                    runpy.run_path(str(RUNNER), run_name="__main__")
                except InterruptedError as err:
                    if str(err) != "rehearsal":
                        raise
                else:
                    raise ValueError("Expected interruption after Builder checkpoint")
            job = jobs / str(saved["assignments"][0]["club_id"])
            stamp = (job / "checkpoint.json").read_bytes()
            if (job / "review/checkpoint.json").exists():
                raise ValueError("Unexpected completed review before resume")
            invoke(cmd)
            status = read(job / "review-status.json")
            if not status["accepted"] or status["cached"]:
                raise ValueError("Expected a new independent acceptance after resume")
            audited = (job / "review/checkpoint.json").read_bytes()
            invoke(cmd)
            events = [json.loads(line) for line in (job / "handoff-events.jsonl").read_text(encoding="utf8").splitlines()]
            if (not all(e["kind"] == "cache_hit" for e in events) or not events[-1]["review_cached"]
                    or stamp != (job / "checkpoint.json").read_bytes()
                    or audited != (job / "review/checkpoint.json").read_bytes()):
                raise ValueError("A completed worker repeated on resume")
            checks[code]["interruption"] = dict(club_id=saved["assignments"][0]["club_id"],
                builder=read(job / "checkpoint.json"), review=read(job / "review/checkpoint.json"),
                accepted=status["accepted"], total=status["total"], events=events, model_calls_on_second_resume=0)
            for name in ("checkpoint.json","result.json","accepted.json","handoff-events.jsonl","review-status.json","review"):
                source = job / name
                target = output / "rehearsed-assignment" / job.name / name
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    shutil.copytree(source, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(source, target)
    locations = {}
    for code in checks:
        def location(path):
            return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)
        locations[code] = dict(edition=location(staging / code / "edition.json"),
            signed_result=location(staging / code / "holdout.json"),
            frozen_exam=location(ROOT / "files/research/europe" / f"holdout-{code}.json"),
            manifest=location(output / (code.lower() + "-preview.json")))
    write(output / "six-assignment-preview.json", dict(inputs=locations, assignments=manifest_rows,
                                                      total=len(manifest_rows)))
    write(output / "rehearsal.json", dict(clean_staging=True, leagues=checks, assignments=len(manifest_rows)))
    print("Verified all six assignments, stale-input rejection, interrupted review and zero-call resume.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rehearse(args.staging.resolve(), args.output.resolve())
