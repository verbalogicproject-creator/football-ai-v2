"""Replay concurrent offline HTTP chats, CSV imports and reads on copied pilot journals."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import json
import os
import sqlite3
import statistics
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline/tests"))
from kg_rag_pipeline.pack_store import install
from kg_rag_pipeline.pack_server import create_app
from test_league_import import ASGIClient


def replay(mode, work, source):
    install("football", work)
    directory = work / "projects"
    directory.mkdir(exist_ok=True)
    destination = directory / "trial.sqlite"
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    ) as src, closing(sqlite3.connect(destination)) as dst:
        src.backup(dst)
        initial = dst.execute("select count(*) from fan_turns").fetchone()[0]
        events = dst.execute("select count(*) from events").fetchone()[0]
        assert dst.execute("pragma journal_mode=" + mode).fetchone()[0] == mode

    def offline(*args, **kwargs):
        raise OSError("Offline replay")

    api = ASGIClient(create_app(work, fetch_resource=offline))
    path = "/api/projects/trial"
    ready = threading.Barrier(4)

    def run(role):
        ready.wait(timeout=20)
        times = []
        for i in range(8):
            start = time.perf_counter()
            if role.startswith("chat"):
                result = api.post(
                    path + "/fans/chat",
                    json={
                        "club_id": "SA-2026-98",
                        "message": "What is our league position?",
                    },
                )
            elif role == "import":
                body = f"match_date,home_team,away_team,ft_home,ft_away,source\n2010-03-{i+1:02d},Bench A,Bench B,2,1,local trial"
                result = api.post(path + "/imports", json={"csv": body, "commit": True})
            else:
                result = api.get(path)
            assert result.status_code == 200, (role, result.text[:150])
            times.append((time.perf_counter() - start) * 1000)
        return times

    roles = ["chat1", "chat2", "import", "read"]
    with ThreadPoolExecutor(4) as pool:
        samples = dict(zip(roles, pool.map(run, roles)))
    with closing(sqlite3.connect(destination)) as dst:
        assert (
            dst.execute("select count(*) from fan_turns").fetchone()[0] == initial + 16
        )
        assert dst.execute("select count(*) from events").fetchone()[0] == events + 8
    return {
        "mode": mode,
        "p95_ms": {
            k: round(statistics.quantiles(v, n=100, method="inclusive")[94], 2)
            for k, v in {
                "chat": samples["chat1"] + samples["chat2"],
                "import": samples["import"],
                "read": samples["read"],
            }.items()
        },
        "http_ok": 32,
    }


if __name__ == "__main__":
    os.environ["FOOTBALL_DATA_ENV_FILE"] = os.devnull
    source = ROOT / ".runtime/phone-pilot/projects/supporter-pilot.sqlite"
    results = []
    for mode in ("delete", "wal", "wal", "delete", "delete", "wal"):
        os.environ["FOOTBALL_PROJECT_JOURNAL_WAL"] = "1" if mode == "wal" else "0"
        with tempfile.TemporaryDirectory(dir=ROOT / ".runtime/qa-temp") as directory:
            results.append(replay(mode, Path(directory), source))
    report = {"sqlite": sqlite3.sqlite_version, "runs": results}
    (ROOT / "release/europe/sqlite-http-trial.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print(json.dumps(report))
