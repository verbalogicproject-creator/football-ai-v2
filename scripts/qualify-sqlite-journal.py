"""Compare journal modes on disposable online backups of a real project."""

from contextlib import closing
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import statistics
import tempfile
import threading
import time


def connect(*args, **kwargs):
    return closing(sqlite3.connect(*args, **kwargs))


def snapshot(source, target):
    with connect(source.resolve().as_uri() + "?mode=ro", uri=True) as reader, connect(
        target
    ) as dest:
        reader.backup(dest)
        assert dest.execute("pragma integrity_check").fetchone() == ("ok",)


def trial(source, root, mode):
    dbfile = root / "trial.sqlite"
    snapshot(source, dbfile)
    with connect(dbfile) as db:
        assert db.execute("pragma journal_mode=" + mode).fetchone()[0] == mode
        initial = db.execute("select count(*) from events").fetchone()[0]
    started = threading.Barrier(5)

    def run(writer):
        latencies, busy = [], 0
        with connect(dbfile, timeout=1) as con:
            started.wait()
            for i in range(36):
                t = time.perf_counter()
                try:
                    if writer:
                        con.execute("begin immediate")
                        con.execute(
                            "insert into events(kind,payload) values(?,?)",
                            ("bench", json.dumps({"i": i})),
                        )
                    else:
                        con.execute("begin")
                        con.execute(
                            "select seq,kind from events order by seq desc limit 20"
                        ).fetchall()
                        time.sleep(0.006)
                    con.commit()
                except sqlite3.OperationalError as e:
                    con.rollback()
                    if "locked" not in str(e) and "busy" not in str(e):
                        raise
                    busy += 1
                latencies.append((time.perf_counter() - t) * 1000)
        return busy, latencies

    with connect(dbfile) as monitor, ThreadPoolExecutor(4) as pool:
        workers = [pool.submit(run, i < 2) for i in range(4)]
        monitor.execute("begin")
        monitor.execute("select max(seq) from events").fetchone()
        started.wait()
        time.sleep(0.08)
        wal = Path(str(dbfile) + "-wal")
        held_bytes = wal.stat().st_size if wal.exists() else 0
        monitor.rollback()
        snapshot(dbfile, root / "live.sqlite")
        results = [f.result() for f in workers]
        final = monitor.execute("select count(*) from events").fetchone()[0]
        assert final == initial + 72 - sum(r[0] for r in results[:2])
        monitor.execute("pragma wal_checkpoint(truncate)")
        end_bytes = wal.stat().st_size if wal.exists() else 0
    snapshot(dbfile, root / "restored.sqlite")
    with connect(root / "restored.sqlite") as restored, connect(
        root / "live.sqlite"
    ) as live:
        with connect(source.resolve().as_uri() + "?mode=ro", uri=True) as original:
            for table in ("fan_threads", "fan_turns", "feed_state", "feed_versions"):
                query = f"select * from {table} order by rowid"
                before = original.execute(query).fetchall()
                assert (
                    live.execute(query).fetchall()
                    == restored.execute(query).fetchall()
                    == before
                )
                if table == "fan_turns":
                    retained_turns = len(before)
        assert restored.execute("select count(*) from events").fetchone()[0] == final
        n = live.execute("select count(*) from events").fetchone()[0]
        assert initial <= n <= final
        assert (
            live.execute("select * from events order by seq").fetchall()
            == restored.execute(
                "select * from events order by seq limit ?", (n,)
            ).fetchall()
        )

    def p95(rows):
        return round(
            statistics.quantiles([x for _, xs in rows for x in xs], n=100)[94], 3
        )

    return dict(
        mode=mode,
        read_p95_ms=p95(results[2:]),
        write_p95_ms=p95(results[:2]),
        busy=sum(r[0] for r in results),
        events_after=final,
        restored=True,
        restored_turns_and_receipts=retained_turns,
        held_reader_wal_bytes=held_bytes,
        after_checkpoint_bytes=end_bytes,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    runs = []
    for mode in ("delete", "wal", "wal", "delete", "delete", "wal"):
        with tempfile.TemporaryDirectory() as tmp:
            runs.append(trial(args.source, Path(tmp), mode))
    report = dict(
        sqlite=sqlite3.sqlite_version,
        workload="2 readers + 2 writers, 36 operations each, 80 ms held read transaction and online backup per round",
        runs=runs,
    )
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report))
