"""Offline pack installation and project event journals."""

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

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
                print(install(args.name, args.workspace))
            except (ValueError, OSError, sqlite3.DatabaseError) as exc:
                from .cli import BadInput

                raise BadInput(str(exc)) from exc
        else:
            from .pack_server import serve

            serve(Path(args.workspace), args.port)
        return 0

    pack = sub.add_parser("pack").add_subparsers(dest="action", required=True)
    parser = pack.add_parser("install")
    parser.add_argument("name", choices=["football"])
    server = sub.add_parser("serve")
    server.add_argument("--port", type=int, default=8000)
    for command in (parser, server):
        command.add_argument("--workspace", required=True)
        command.set_defaults(func=run)
