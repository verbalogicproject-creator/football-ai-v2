"""Compare three fixture lookup paths against a controlled set of dates and club identities."""
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline"))
from kg_rag_pipeline.football import graph

# The evaluation supplies resolved club labels and dates equally to each route.
# Expected match IDs come from an independent read of the archived table.
CASES = [
    ("What was the score when Man City played QPR on 2012-05-13?", "Man City", "QPR", "2012-05-13", 77484),
    ("Who won Liverpool v Man United on 2023-03-05?", "Liverpool", "Man United", "2023-03-05", 205699),
    ("How did Everton get on against Liverpool on 2024-04-24?", "Everton", "Liverpool", "2024-04-24", 220139),
    ("Did Chelsea beat Tottenham on 2016-05-02?", "Chelsea", "Tottenham", "2016-05-02", 124594),
    ("What was the Everton v Liverpool score on 2024-04-23?", "Everton", "Liverpool", "2024-04-23", None),
    ("Which league match do you mean by Liverpool versus Everton?", "Liverpool", "Everton", None, "ambiguous"),
]


def select(ids):
    return ids[0] if len(ids) == 1 else ("ambiguous" if ids else None)


def main():
    path = ROOT / "files/data/soccer_ai_architecture_kg.db"
    start = perf_counter()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db, closing(sqlite3.connect(":memory:")) as fts:
        db.row_factory = sqlite3.Row
        rows = {str(r["id"]): dict(r) for r in db.execute("select * from match_history where division='E0'")}
        adjacency = defaultdict(set)
        for edge in graph(rows)["edges"]:
            if edge["relation"] == "played_in":
                adjacency[edge["source"]].add(edge["ref"])
        fts.execute("create virtual table docs using fts5(id UNINDEXED, body)")
        fts.executemany("insert into docs values(?,?)", [(key, " ".join(r[k] for k in ("home_team","away_team","match_date"))) for key,r in rows.items()])
        results = []
        for question, a, b, day, expected in CASES:
            direct = db.execute("""select id from match_history where division='E0'
                and ((home_team=? and away_team=?) or (home_team=? and away_team=?))
                and (? is null or match_date=?)""", (a,b,b,a,day,day))
            via_graph = adjacency["club:" + a] & adjacency["club:" + b]
            query = " AND ".join('"' + field + '"' for field in (a,b,day) if field)
            lexical = fts.execute("select id from docs where docs match ? order by rank", (query,))
            predictions = dict(structured=select([r[0] for r in direct]),
                               graph=select([int(k) for k in via_graph if day is None or rows[k]["match_date"]==day]),
                               lexical=select([int(r[0]) for r in lexical]))
            results.append(dict(question=question, expected=expected, retrieved=predictions))
    report = dict(table="match_history", division="E0", rows=len(rows), archive_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  scope="Resolved team labels and optional ISO date. Four exact fixtures, one absent date, one ambiguous pair.",
                  seconds=round(perf_counter()-start,3), cases=results,
                  correct={route:sum(r["retrieved"][route]==r["expected"] for r in results) for route in predictions})
    (ROOT / "release/recovered-retrieval.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(report["rows"],report["correct"],report["seconds"])


if __name__ == "__main__":
    main()
