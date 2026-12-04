#!/usr/bin/env python3
"""Does sub-article granularity beat article granularity? Measured, gated, receipted.

THE EXPERIMENT
--------------
One variable: how finely the same regulation is declared as retrievable nodes.

    A  12 nodes   one per article (the Sprint-0 corpus)
    B  148 nodes  one per provision — Article 53(1)(a), Article 3(63), Annex XI §1

Everything else is held constant: identical source text, identical 30 queries, identical
gold, identical scorer. **Both arms run lexical-only (gamma = 0)** so declared edges cannot
contribute to either side — granularity is isolated. Edge re-declaration at sub-article
level is a separate experiment; mixing it in here would repeat exactly the confound that
made Sprint 0's headline unattributable (it changed fusion mode AND edge count at once).

THE MEASURED QUESTION IS IDENTICAL IN BOTH ARMS
-----------------------------------------------
Gold stays at **article** level, and a hit means "a node belonging to the correct article
appears in the top k". Arm B is therefore not being asked an easier question — it is being
asked the same one, and it is being asked it under a **harder** constraint: top-3 covers
25% of a 12-node corpus but only 2% of a 148-node corpus. If B wins anyway, that is a
result and not an artefact of counting.

    python tools/compare_granularity.py --journal granularity.db
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "declared-engine-ship"))
sys.path.insert(0, str(ROOT.parent / "NLKE-mud-detection"))

from kg_rag_pipeline import declare  # noqa: E402
from kg_rag_pipeline.retrieve import DEFAULT_WEIGHTS, rank  # noqa: E402

ART = ROOT / "fixtures" / "eu-ai-act"
SUB = ROOT / "fixtures" / "eu-ai-act-subarticle"
load = lambda p: json.loads(p.read_text())  # noqa: E731


def order_chain(meta: dict) -> list[dict]:
    """Declare document order: each provision links to the next within its article.

    A real declaration (adjacency in the lawmaker's own sequence), and enough structure for
    the corpus to be admissible. It contributes nothing here because both arms run with
    gamma = 0 — it exists so the edges-mandatory guarantee is satisfied honestly rather
    than bypassed.
    """
    by_parent: dict[str, list[str]] = {}
    for nid, m in meta.items():
        by_parent.setdefault(m["parent"], []).append(nid)
    edges = []
    for parent, ids in by_parent.items():
        for a, b in zip(ids, ids[1:]):
            edges.append({"source": a, "target": b, "relation": "precedes",
                          "confidence": 1.0, "declared_by": "document order (EUR-Lex)"})
    return edges


def evaluate(corpus, queries, gold, resolve, ks=(1, 3, 5, 10), *, weights=None) -> dict:
    """resolve(node_id) -> the article that node belongs to."""
    out = {}
    rankings = {}
    for qid, q in queries.items():
        ranked = [h.node_id for h in rank(corpus, q, limit=max(ks), weights=weights)]
        rankings[qid] = ranked
        out[qid] = [resolve(n) for n in ranked]
    recalls = {}
    for k in ks:
        hits = sum(1 for qid in queries if set(out[qid][:k]) & set(gold[qid]))
        recalls[k] = hits / len(queries)
    return {"recall": recalls, "articles": out, "rankings": rankings}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--journal", help="receipt the verdict into a sag.mud chain")
    args = ap.parse_args()

    queries = load(ART / "queries.json")
    gold = {k: v for k, v in load(ART / "gold.json").items() if not k.startswith("_")}

    arm_a = declare(load(ART / "nodes.json"), load(ART / "edges.json"), name="article-level")
    sub_nodes, sub_meta = load(SUB / "nodes.json"), load(SUB / "node_meta.json")
    arm_b = declare(sub_nodes, order_chain(sub_meta), name="sub-article-level")

    # lexical only, BOTH arms — granularity is the only variable. Declared at the call
    # site rather than by mutating a module, so the ablation is visible in the code and
    # recoverable from the receipt.
    lexical_only = DEFAULT_WEIGHTS.without_graph()
    a = evaluate(arm_a, queries, gold, resolve=lambda n: n, weights=lexical_only)
    b = evaluate(arm_b, queries, gold, resolve=lambda n: sub_meta[n]["parent"],
                 weights=lexical_only)

    print("GRANULARITY EXPERIMENT — lexical only (gamma=0) in both arms\n")
    print(f"  A  article-level      {len(arm_a.nodes):>4} nodes")
    print(f"  B  sub-article-level  {len(arm_b.nodes):>4} nodes")
    print(f"  n={len(queries)} queries, gold at article level in both arms\n")
    print(f"  {'':<10}{'A (12)':>10}{'B (148)':>10}{'delta':>10}   note")
    for k in (1, 3, 5, 10):
        d = b["recall"][k] - a["recall"][k]
        frac = f"top-{k} = {k/len(arm_b.nodes)*100:.1f}% of B vs {k/len(arm_a.nodes)*100:.0f}% of A"
        print(f"  recall@{k:<3}{a['recall'][k]:>10.4f}{b['recall'][k]:>10.4f}{d:>+10.4f}   {frac}")

    # Gate the change: same instrument as every other decision in this pipeline.
    from mud_detection import gate
    from mud_detection.stats import benjamini_hochberg

    print("\n  gated at each cutoff, BH-corrected across the three k's:")
    gates = []
    for k in (1, 3, 5):
        mv = gate(b["articles"], a["articles"], gold, k=k, seed=0, iterations=10_000,
                  journal_path=args.journal, label=f"subarticle-granularity-k{k}")
        gates.append(mv)
    keep = benjamini_hochberg([g.measurement.overall.delta.p_value for g in gates], alpha=0.05)
    for k, mv, bh in zip((1, 3, 5), gates, keep):
        d = mv.measurement.overall.delta
        verdict = mv.verdict if (d.established and bh) else "NOT_ESTABLISHED"
        print(f"    k={k}  delta={d.delta:+.4f} CI[{d.lo:+.4f},{d.hi:+.4f}] "
              f"p={d.p_value:.4f} discordant={d.discordant}")
        print(f"          BH {'survives' if bh else 'FAILS'}  ==> {verdict}")

    fixed = [q for q in queries
             if b["articles"][q][0] in gold[q] and a["articles"][q][0] not in gold[q]]
    broke = [q for q in queries
             if b["articles"][q][0] not in gold[q] and a["articles"][q][0] in gold[q]]
    print(f"\n  rank-1 FIXED by finer granularity ({len(fixed)}): {fixed}")
    print(f"  rank-1 BROKEN by finer granularity ({len(broke)}): {broke}")

    if args.journal:
        from mud_detection.receipt import verify
        v = verify(args.journal)
        print(f"\n  receipted: ok={v['ok']} rows={v['checked']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
