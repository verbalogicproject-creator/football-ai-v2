"""Write current, stale and invalid receipts in a disposable browser workspace."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys


workspace = Path(sys.argv[1])
directory = workspace / "verification"
directory.mkdir(exist_ok=True)
edition = sha256((workspace / "football" / "manifest.json").read_bytes()).hexdigest()
now = datetime.now(timezone.utc)

for project, days in (("default", 0), ("archived-check", 8)):
    revision = "reference-current" if days == 0 else "reference-previous"
    receipt = {
        "schema_version": "pack-verification-receipt/v1",
        "project": project,
        "domain": "football",
        "generated_at": (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "edition_sha256": edition,
        "source_revisions": [{"id": "fixture-capture", "revision": revision}],
        "before": {"passed": 0, "total": 2},
        "after": {"passed": 1, "total": 2},
        "checks": [
            {"id": "confirmed-result", "before": "fail", "after": "pass"},
            {"id": "match-prerequisite-edge", "before": "skip", "after": "skip"},
        ],
        "missing_evidence": [{"check_id": "match-prerequisite-edge", "source_id": "league-source"}],
        "latency": {
            "cold": {"before_ms": 1510, "after_ms": 1381},
            "warm": {"before_ms": 1010, "after_ms": 804, "limit_ms": 1000},
        },
    }
    digest = json.dumps(
        receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    receipt["digest"] = sha256(digest).hexdigest()
    (directory / (project + ".json")).write_text(json.dumps(receipt), encoding="utf-8")

(directory / "invalid-check.json").write_text("{}", encoding="utf-8")
