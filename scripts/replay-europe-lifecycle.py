"""Bind lifecycle and Premier League replay receipts to the tested staged editions."""

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline"))
from kg_rag_pipeline import bilingual_supporters

PACKS = bilingual_supporters.PACKS
TEST = ROOT / "files/pipeline/tests/test_bilingual_supporters.py"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("league", nargs="+", choices=["SA", "PD", "DED"])
    parser.add_argument("--staging", type=Path, default=ROOT / "release/europe/staging")
    parser.add_argument("--pl-batch", type=Path, nargs="+", default=[
        ROOT / "release/enrichment/sol.json", ROOT / "release/enrichment/terra.json"
    ], help="Reviewed Premier League replay batches")
    args = parser.parse_args()
    codes = args.league
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as ctx:
        root = Path(tmp)
        for code in bilingual_supporters.LANGUAGES:
            source = (
                (args.staging / code / "edition.json")
                if code in codes
                else PACKS / f"bilingual-{code}.json"
            )
            shutil.copyfile(source, root / f"bilingual-{code}.json")
        shutil.copyfile(
            PACKS / "matchday-europe.json.gz", root / "matchday-europe.json.gz"
        )
        shutil.copyfile(PACKS / "club-bulletins.json", root / "club-bulletins.json")
        shutil.copyfile(
            PACKS / "identities-europe.json", root / "identities-europe.json"
        )
        archive_path = PACKS / "history-europe.json.gz"
        if archive_path.exists():
            shutil.copyfile(archive_path, root / archive_path.name)
        results_path = PACKS / "results-europe.json.gz"
        if results_path.exists():
            shutil.copyfile(results_path, root / results_path.name)
        original = bilingual_supporters.Editions
        ctx.enter_context(
            patch.object(
                bilingual_supporters,
                "Editions",
                lambda directory=root: original(directory),
            )
        )
        ctx.enter_context(patch.object(bilingual_supporters, "PACKS", root))
        ctx.enter_context(
            patch.dict(os.environ, {"FOOTBALL_DATA_ENV_FILE": os.devnull})
        )
        result = pytest.main(
            [
                "-q",
                str(TEST),
                "-k",
                "promoted_club_correction or injury_supersession or retained_history",
            ]
        )
        if result:
            raise SystemExit(result)
        output = root / "pl.json"
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/replay-club-stories.py"),
                "--edition",
                str(PACKS / "stories-PL.json.gz"),
                "--batch",
                *(str(batch.resolve()) for batch in args.pl_batch),
                "--output",
                str(output),
            ],
            check=True,
            cwd=ROOT,
        )
        rows = json.loads(output.read_bytes())["rows"]
        exact = sum(r["exact"] for r in rows)
        if len(rows) != 240 or exact != 240:
            raise ValueError("Premier League compatibility regression")
        for code in codes:
            stage = args.staging / code
            report = dict(
                edition_sha256=sha(root / f"bilingual-{code}.json"),
                feed_sha256=sha(root / "matchday-europe.json.gz"),
                bulletins_sha256=sha(root / "club-bulletins.json"),
                identities_sha256=sha(root / "identities-europe.json"),
                archive_sha256=(
                    sha(root / archive_path.name) if archive_path.exists() else None
                ),
                test_sha256=sha(TEST),
                historical_results_sha256=(
                    sha(root / results_path.name) if results_path.exists() else None
                ),
                pl_exact=exact,
                pl_total=len(rows),
                pl_batch_sha256={batch.name: sha(batch) for batch in args.pl_batch},
                cases={
                    k: True
                    for k in (
                        "corrected_score",
                        "canceled_fixture",
                        "superseded_injury",
                        "late_old_article",
                        "promoted_club",
                        "historical_receipt",
                    )
                },
            )
            (stage / "regressions.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf8"
            )


if __name__ == "__main__":
    main()
