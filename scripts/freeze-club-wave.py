"""Capture a minimal local exam worktree while club developers continue editing the original."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import time

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ("examine-club-wave.py", "verify-club-wave.py", "qualify-europe-holdout.py", "examine-europe.py",
           "club_workers.py", "benchmark/run.py", "benchmark/transports.py")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(staging, destination):
    files = {Path("scripts") / name for name in SCRIPTS}
    for folder in ("files/pipeline/kg_rag_pipeline", "files/pipeline/tests", "files/research/europe"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                files.add(path.relative_to(ROOT))
    for path in (ROOT / ".runtime/europe-holdout/grades").glob("*.json"):
        files.add(path.relative_to(ROOT))
    for code in ("SA", "DED"):
        previous = Path("release/europe/staging") / code
        if code == "SA":
            previous = previous / "gemini-qualification/SA"
        files.add(previous / "edition.json")
    sources = {name:ROOT / name for name in files}
    for code in ("SA", "DED"):
        sources[Path("stage") / code / "edition.json"] = staging / code / "edition.json"
    # A new directory keeps different snapshots and provisional results distinguishable.
    destination.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    captured = {}
    for name, source in sorted(sources.items()):
        data = source.read_bytes()
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        captured[str(name)] = hashlib.sha256(data).hexdigest()
    if any(digest(source) != captured[str(name)] for name, source in sources.items()):
        raise ValueError("Source changed while creating snapshot. Capture a fresh directory.")
    elapsed = round(time.monotonic() - started, 3)
    (destination / "capture.json").write_text(json.dumps(dict(elapsed_s=elapsed, files=captured), indent=2), encoding="utf8")
    print(f"Captured {len(sources)} files in {elapsed} s at {destination}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("staging", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    freeze(args.staging.resolve(), args.destination.resolve())
