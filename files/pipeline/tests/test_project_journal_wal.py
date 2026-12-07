"""Concurrent first opens of the same local project preserve committed events."""

from concurrent.futures import ThreadPoolExecutor
import sqlite3
import threading

import pytest

from kg_rag_pipeline.pack_store import append, history, journal


def test_simultaneous_project_start(tmp_path, monkeypatch):
    monkeypatch.setenv("FOOTBALL_PROJECT_JOURNAL_WAL", "1")
    version = sqlite3.sqlite_version_info
    if version < (3, 51, 3) and not ((3, 50, 7) <= version < (3, 51)):
        with pytest.raises(RuntimeError, match="patched SQLite"):
            with journal(tmp_path, "project"):
                pass
        return
    ready = threading.Barrier(8)

    def record(i):
        ready.wait(timeout=10)
        with journal(tmp_path, "project", write=True) as db:
            append(db, "probe", {"index": i})

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(record, range(8)))
    with journal(tmp_path, "project") as db:
        assert db.execute("pragma journal_mode").fetchone()[0] == "wal"
        assert {item["index"] for item in history(db)} == set(range(8))
