"""Recheck an inventoried recovery without importing the legacy application."""
import argparse
import ast
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time


def table_diff(original, recovered, table):
    """Compare shared columns by declared primary key, including additions and removals."""
    def load(path):
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if not db.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone():
                raise ValueError(f"Unknown table {table}")
            name = '"' + table.replace('"', '""') + '"'
            info = db.execute(f"pragma table_info({name})").fetchall()
            keys = [r[0] for r in sorted(info, key=lambda r: r[5]) if r[5]]
            if not keys:
                raise ValueError(f"No primary key for {table}")
            return [r[1] for r in info], keys, {tuple(row[i] for i in keys): row for row in db.execute(f"select * from {name}")}
    cols, keys, left = load(original)
    other, other_keys, right = load(recovered)
    if (cols, keys) != (other, other_keys):
        raise ValueError("Schemas differ. Supply an explicit column and key mapping.")
    return dict(table=table, original=len(left), recovered=len(right), removed=len(left.keys()-right.keys()),
                added=len(right.keys()-left.keys()), changed=sum(left[k]!=right[k] for k in left.keys() & right.keys()))


def audit(inventory, legacy, current):
    start = time.perf_counter()
    report = {"python": [], "databases": [], "changed_since_inventory": []}
    for row in json.loads(inventory.read_bytes())["files"]:
        name = row["path"]
        if not name.endswith((".py", ".db")) or "sha256" not in row:
            continue
        path = legacy / name
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            report["changed_since_inventory"].append(name)
            continue
        if name.endswith(".py"):
            tree = ast.parse(data, filename=name)
            compile(tree, name, "exec")
            tests = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")]
            report["python"].append(dict(path=name, tests=len(tests), compiled=True, status=row["status"]))
        else:
            matches = [m for m in row.get("matches",[]) if hashlib.sha256((current/m).read_bytes()).hexdigest()==row["sha256"]]
            report["databases"].append(dict(path=name, bytes=len(data), identical=matches))
    report["elapsed_seconds"] = round(time.perf_counter()-start,3)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("legacy", type=Path)
    p.add_argument("--compare-table", nargs=3, metavar=("OLD_DB","NEW_DB","TABLE"))
    args = p.parse_args()
    project=Path(__file__).resolve().parents[1]
    report=audit(project/"files/research/soccer-ai-recovery-inventory.json", args.legacy, project)
    if args.compare_table:
        a,b,t=args.compare_table
        report["row_comparison"]=table_diff(Path(a),Path(b),t)
    print(json.dumps(report,indent=2))
