#!/usr/bin/env python3
"""Which retrieval engine should this pipeline use? Measured, gated, receipted.

WHY THIS EXISTS
---------------
Plan #5 named its own #1 trap: *"do NOT write a 5th retrieval engine."* I wrote one anyway
— `kg_rag_pipeline/retrieve.py` hand-rolls BM25 plus a one-hop graph boost while
`declared_core.hybrid_query` was sitting vendored in the tree, already fusing four ranked
lists with intent-adaptive weights. This experiment ends that, but on evidence rather than
on contrition: the hand-written scorer *measured* recall@3 = 0.9333 on this corpus where
the NLKE substrate scored 0.500, and discarding something that measures well because its
existence is embarrassing would be the same error as keeping it because it is mine.

    A  kg_rag_pipeline.rank        BM25 + one-hop declared-graph boost
    B  declared_core.hybrid_query  BM25 + structural + rules + dense, RRF-fused

Both arms run **`use_intent=False`**, so this measures *scoring* alone. Intent routing is
the ratio question (Phase H) and folding it in here would confound the two — exactly the
mistake that made Sprint 0's headline unattributable.

Same corpus, same 30 queries, same gold, same k's, BH-corrected across cutoffs.

WHAT EACH OUTCOME MEANS
-----------------------
* **B wins or ties** → adopt it, delete the hand-written scorer, guardrail restored, and
  Phase F becomes "declare dimensions and register scorers" against machinery that already
  exists (`declared_core`'s ``rules`` list *is* the α leg).
* **A wins** → register A as a declared scorer *inside* `declared_core` rather than keeping
  a parallel engine. The fleet still ends with one engine, and the measured scoring is
  kept.

Either way there is exactly one engine afterwards.

    python tools/compare_engines.py --journal engines.db
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "declared-engine-ship"))
sys.path.insert(0, str(ROOT.parent / "NLKE-mud-detection"))
sys.path.insert(0, str(ROOT / "tools"))

from compare_granularity import order_chain  # noqa: E402
from declared_core.retrieval.fusion import hybrid_query  # noqa: E402
from declared_core.schema import CorpusSchema, SourceTable  # noqa: E402
from declared_core.store import connect, install_fts  # noqa: E402
from kg_rag_pipeline import declare  # noqa: E402
from kg_rag_pipeline.retrieve import rank  # noqa: E402

ART = ROOT / "fixtures" / "eu-ai-act"
SUB = ROOT / "fixtures" / "eu-ai-act-subarticle"
load = lambda p: json.loads(p.read_text())  # noqa: E731
KS = (1, 3, 5)

# The declared corpus, expressed as declared_core expects it. `neighbours` carries the
# declared graph as a tag array so the structural hop sees the same edges arm A propagates
# through — otherwise the two arms would be given different information, and the comparison
# would measure the corpus rather than the scorer.
SCHEMA = CorpusSchema(
    sources=(
        SourceTable(
            name="provisions",
            id_column="id",
            text_columns=("text",),
            carry_columns=("parent",),
            cluster_columns=("parent",),
            tag_columns=("neighbours",),
        ),
    ),
)


def build_store(corpus) -> sqlite3.Connection:
    """Materialise the declared corpus into SQLite + FTS5 for `hybrid_query`."""
    conn = connect(":memory:")
    conn.execute(
        "CREATE TABLE provisions (id TEXT PRIMARY KEY, text TEXT NOT NULL, "
        "parent TEXT, neighbours TEXT DEFAULT '[]')"
    )
    conn.executemany(
        "INSERT INTO provisions (id, text, parent, neighbours) VALUES (?,?,?,?)",
        [
            (nid, text, nid.rsplit("-", 1)[0], json.dumps(sorted(corpus.neighbours(nid))))
            for nid, text in corpus.nodes.items()
        ],
    )
    conn.commit()
    install_fts(conn, SCHEMA)
    return conn


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--journal")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--corpus", choices=("article", "subarticle"), default="subarticle")
    args = ap.parse_args()

    queries = load(ART / "queries.json")
    if args.corpus == "article":
        corpus = declare(load(ART / "nodes.json"), load(ART / "edges.json"), name="article")
        resolve = lambda n: n  # noqa: E731
        gold = {k: v for k, v in load(ART / "gold.json").items() if not k.startswith("_")}
    else:
        meta = load(SUB / "node_meta.json")
        corpus = declare(load(SUB / "nodes.json"), order_chain(meta), name="sub-article")
        resolve = lambda n: meta[n]["parent"]  # noqa: E731
        gold = {k: v for k, v in load(ART / "gold.json").items() if not k.startswith("_")}

    depth = max(KS)
    # engine="hand_written" IS REQUIRED HERE, and its absence was a live defect.
    # Phase D2 changed rank()'s DEFAULT engine to declared_core. This call had no engine=
    # kwarg, so arm A silently became declared_core — and this script went on printing
    # "A hand-written" over numbers the hand-written scorer never produced (0.8333 at
    # recall@1, against its real 0.7667). It compared declared_core-with-declared-weights
    # against declared_core-with-uniform-weights while labelling the result an engine A/B.
    #
    # A tool that keeps its labels after changing what it measures is worse than one that
    # breaks: it yields plausible numbers that a reader has no reason to doubt. Any caller
    # of rank() that means a SPECIFIC engine must name it, never inherit the default.
    arm_a = {q: [resolve(h.node_id) for h in rank(corpus, t, limit=depth,
                                                  engine="hand_written")]
             for q, t in queries.items()}

    conn = build_store(corpus)
    arm_b: dict[str, list[str]] = {}
    for q, t in queries.items():
        result = hybrid_query(t, SCHEMA, conn, limit=depth, use_intent=False)
        arm_b[q] = [resolve(h["id"]) for h in result.hits]

    def recall(arm, k):
        return sum(1 for q in queries if set(arm[q][:k]) & set(gold[q])) / len(queries)

    table = {
        "A_hand_written": {k: round(recall(arm_a, k), 4) for k in KS},
        "B_declared_core": {k: round(recall(arm_b, k), 4) for k in KS},
    }

    from mud_detection import gate
    from mud_detection.stats import benjamini_hochberg

    gates = [gate(arm_b, arm_a, gold, k=k, seed=0, iterations=10_000,
                  journal_path=args.journal, label=f"declared_core-vs-handwritten-k{k}")
             for k in KS]
    keep = benjamini_hochberg([g.measurement.overall.delta.p_value for g in gates], alpha=0.05)
    rows = []
    for k, mv, bh in zip(KS, gates, keep):
        d = mv.measurement.overall.delta
        rows.append({"k": k, "delta": d.delta, "lo": d.lo, "hi": d.hi, "p": d.p_value,
                     "discordant": d.discordant, "bh": bh,
                     "verdict": mv.verdict if (d.established and bh) else "NOT_ESTABLISHED"})

    if args.json:
        print(json.dumps({"corpus": args.corpus, "recall": table, "gates": rows},
                         indent=2, default=str))
        return 0

    print(f"ENGINE A/B — {args.corpus} corpus, {len(corpus.nodes)} nodes, "
          f"n={len(queries)}, use_intent=False in both arms\n")
    print(f"  {'':<10}{'A hand-written':>16}{'B declared_core':>18}{'delta':>10}")
    for k in KS:
        a, b = table["A_hand_written"][k], table["B_declared_core"][k]
        print(f"  recall@{k:<3}{a:>16.4f}{b:>18.4f}{b - a:>+10.4f}")

    print("\n  B vs A, BH-corrected across the three k's:")
    for r in rows:
        print(f"    k={r['k']}  delta={r['delta']:+.4f} CI[{r['lo']:+.4f},{r['hi']:+.4f}] "
              f"p={r['p']:.4f} discordant={r['discordant']}")
        print(f"          BH {'survives' if r['bh'] else 'FAILS'}  ==> {r['verdict']}")

    established = [r for r in rows if r["verdict"] != "NOT_ESTABLISHED"]
    print("\n  READING:")
    if not established:
        print("    Neither engine is established as better on this corpus at this n.")
        print("    With no measured reason to prefer the hand-written one, the guardrail")
        print("    decides: adopt declared_core, which also carries intent routing and the")
        print("    rules (alpha) signal the hand-written scorer would have to grow.")
    else:
        winner = "declared_core" if established[0]["delta"] > 0 else "hand-written"
        print(f"    {winner} is established as better at k={established[0]['k']}.")

    if args.journal:
        from mud_detection.receipt import verify
        v = verify(args.journal)
        print(f"\n  receipted: ok={v['ok']} rows={v['checked']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
