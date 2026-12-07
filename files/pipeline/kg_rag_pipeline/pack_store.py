"""Offline pack installation and project event journals."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time

PACKS = Path(__file__).parent / "packs"


def install(name, workspace):
    from .football import fixtures, graph

    source = PACKS / name
    target = Path(workspace) / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=target.parent) as staging:
            candidate = Path(staging) / name
            shutil.copytree(source, candidate)
            graph(fixtures(candidate))
            try:
                candidate.rename(target)
            except OSError:
                if not target.is_dir():
                    raise
    if (target / "manifest.json").read_bytes() != (
        source / "manifest.json"
    ).read_bytes():
        raise ValueError("Installed pack version differs")
    if (
        hashlib.sha256((target / "v1.sqlite").read_bytes()).digest()
        != hashlib.sha256((source / "v1.sqlite").read_bytes()).digest()
    ):
        raise ValueError("Installed snapshot differs from the packaged version")
    graph(fixtures(target))
    return target


@contextmanager
def journal(workspace, project, write=False):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", project):
        raise ValueError(
            "Use a project name containing letters, digits, hyphens or underscores."
        )
    directory = Path(workspace) / "projects"
    directory.mkdir(exist_ok=True)
    db = sqlite3.connect(directory / (project + ".sqlite"))
    try:
        if os.getenv("FOOTBALL_PROJECT_JOURNAL_WAL") == "1":
            version = sqlite3.sqlite_version_info
            if not (version >= (3, 51, 3) or version[:2] == (3, 50) and version >= (3, 50, 7)):
                raise RuntimeError("Project WAL requires a patched SQLite runtime")
            # Simultaneous first opens can race to upgrade a rollback journal.
            deadline = time.monotonic() + 5
            while True:
                try:
                    if db.execute("pragma journal_mode").fetchone()[0] != "wal":
                        if db.execute("pragma journal_mode=wal").fetchone()[0] != "wal":
                            raise RuntimeError("Could not enable WAL for the project journal")
                    break
                except sqlite3.OperationalError as exc:
                    if (exc.sqlite_errorcode & 255) != sqlite3.SQLITE_BUSY or time.monotonic() >= deadline:
                        raise
                    time.sleep(.025)
        db.execute(
            "create table if not exists events (seq integer primary key, kind text, payload text)"
        )
        db.execute("begin immediate" if write else "begin")
        yield db
        db.commit()
    finally:
        db.close()


def history(db):
    return [
        dict(seq=n, kind=k, **json.loads(p))
        for n, k, p in db.execute("select seq,kind,payload from events order by seq")
    ]


def append(db, kind, payload):
    return db.execute(
        "insert into events(kind,payload) values (?,?)", (kind, json.dumps(payload))
    ).lastrowid


def configure_commands(sub):
    def run(args):
        if args.command == "pack":
            try:
                if args.action == "bulletin":
                    from .club_bulletins import import_bulletins
                    records = import_bulletins(args.workspace, args.project, args.input, args.cache, args.edition)
                    if args.snapshot:
                        args.snapshot.write_bytes((json.dumps(records, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf8"))
                    for record in records:
                        print(record["club"], record["event"]["id"], record["event"]["refs"][0])
                else:
                    print(install(args.name, args.workspace))
            except (ValueError, KeyError, TypeError, OSError, sqlite3.DatabaseError) as exc:
                from .cli import BadInput

                raise BadInput(str(exc)) from exc
        else:
            from .pack_server import serve

            serve(Path(args.workspace), args.port)
        return 0

    pack = sub.add_parser("pack").add_subparsers(dest="action", required=True)
    parser = pack.add_parser("install")
    parser.add_argument("name", choices=["football"])
    bulletin = pack.add_parser("bulletin", help="Import reviewed official club bulletins")
    bulletin.add_argument("--snapshot", type=Path, help="Write the verified passages and events as a portable JSON capture")
    bulletin.add_argument("--project", required=True)
    bulletin.add_argument("--input", required=True, type=Path)
    bulletin.add_argument("--cache", required=True, type=Path)
    bulletin.add_argument("--edition", required=True, help="Stable capture name for this review")
    server = sub.add_parser("serve")
    server.add_argument("--port", type=int, default=8000)
    for command in (parser, bulletin, server):
        command.add_argument("--workspace", required=True)
        command.set_defaults(func=run)
