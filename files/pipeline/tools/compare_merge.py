#!/usr/bin/env python3
"""Does merging fine hits to their parent recover the tail without costing the top?

THE EXPERIMENT
--------------
Splitting 12 articles into 168 provisions lifted recall@1 from 0.5000 to 0.8000
(`SYNTHESIS`, p=0.0117) and **cost the tail**: recall@5 fell 0.9333 -> 0.9000. The cause is
arithmetic, not mysterious — top-5 of 168 provisions can be five paragraphs of the *same*
article, covering one document where article-level retrieval covered five.

Merging is the proposed fix: rank at provision level, then collapse hits sharing a parent,
keeping the best-ranked child as the citation anchor, and only then slice to k. Fine
precision, coarse coverage.

    A  article-level        12 nodes, no merge      (the original corpus)
    B  sub-article          168 nodes, no merge     (granularity alone)
    C  sub-article + merge  168 nodes, merged       (this experiment)

**The isolated variable is C vs B** — same corpus, same scorer, same queries; the only
difference is whether hits are merged before slicing. C vs A is reported too, because that
is the full intervention a client would actually receive.

All arms run lexical-only so the declared-edge layer contributes to none of them, and gold
stays at article level so every arm answers the identical question.

    python tools/compare_merge.py --journal merge.db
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
sys.path.insert(0, str(ROOT / "tools"))

from compare_granularity import order_chain  # noqa: E402
from kg_rag_pipeline import declare  # noqa: E402
from kg_rag_pipeline.retrieve import DEFAULT_WEIGHTS, merge_to_parent, rank  # noqa: E402

ART = ROOT / "fixtures" / "eu-ai-act"
SUB = ROOT / "fixtures" / "eu-ai-act-subarticle"
load = lambda p: json.loads(p.read_text())  # noqa: E731
KS = (1, 3, 5, 10)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--journal", help="receipt the verdicts into a sag.mud chain")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    queries = load(ART / "queries.json")
    gold = {k: v for k, v in load(ART / "gold.json").items() if not k.startswith("_")}
    meta = load(SUB / "node_meta.json")
    parent = {n: m["parent"] for n, m in meta.items()}
    w = DEFAULT_WEIGHTS.without_graph()

    art = declare(load(ART / "nodes.json"), load(ART / "edges.json"), name="article-level")
    sub = declare(load(SUB / "nodes.json"), order_chain(meta), name="sub-article")

    # Every arm returns ARTICLE ids, so all three answer the same question.
    depth = max(KS)
    arms = {
        "A_article": {q: [h.node_id for h in rank(art, t, limit=depth, weights=w)]
                      for q, t in queries.items()},
        "B_subarticle": {q: [parent[h.node_id] for h in rank(sub, t, limit=depth, weights=w)]
                         for q, t in queries.items()},
        "C_merged": {q: [m.parent for m in
                         merge_to_parent(rank(sub, t, weights=w), parent, limit=depth)]
                     for q, t in queries.items()},
    }

    def recall(arm: dict[str, list[str]], k: int) -> float:
        return sum(1 for q in queries if set(arm[q][:k]) & set(gold[q])) / len(queries)

    table = {name: {k: round(recall(arm, k), 4) for k in KS} for name, arm in arms.items()}

    from mud_detection import gate
    from mud_detection.stats import benjamini_hochberg

    def adjudicate(cand: str, base: str, label: str) -> list[dict]:
        gates = [gate(arms[cand], arms[base], gold, k=k, seed=0, iterations=10_000,
                      journal_path=args.journal, label=f"{label}-k{k}") for k in (1, 3, 5)]
        keep = benjamini_hochberg([g.measurement.overall.delta.p_value for g in gates],
                                  alpha=0.05)
        rows = []
        for k, mv, bh in zip((1, 3, 5), gates, keep):
            d = mv.measurement.overall.delta
            rows.append({
                "k": k, "delta": d.delta, "lo": d.lo, "hi": d.hi, "p": d.p_value,
                "discordant": d.discordant, "bh": bh,
                "verdict": mv.verdict if (d.established and bh) else "NOT_ESTABLISHED",
            })
        return rows

    isolated = adjudicate("C_merged", "B_subarticle", "merge-isolated")
    full = adjudicate("C_merged", "A_article", "merge-full-intervention")

    if args.json:
        print(json.dumps({"recall": table, "merge_alone": isolated, "vs_article": full},
                         indent=2, default=str))
        return 0

    print("PHASE E — retrieve fine, return coarse (lexical only, gold at article level)\n")
    print(f"  {'':<10}{'A article':>12}{'B sub-art':>12}{'C merged':>12}")
    for k in KS:
        print(f"  recall@{k:<3}"
              f"{table['A_article'][k]:>12.4f}{table['B_subarticle'][k]:>12.4f}"
              f"{table['C_merged'][k]:>12.4f}")

    for title, rows in (("MERGE ALONE  (C vs B — the isolated variable)", isolated),
                        ("FULL INTERVENTION  (C vs A — what a client receives)", full)):
        print(f"\n  {title}, BH-corrected across the three k's:")
        for r in rows:
            print(f"    k={r['k']}  delta={r['delta']:+.4f} CI[{r['lo']:+.4f},{r['hi']:+.4f}] "
                  f"p={r['p']:.4f} discordant={r['discordant']}")
            print(f"          BH {'survives' if r['bh'] else 'FAILS'}  ==> {r['verdict']}")

    print("\n  green bar: @1 holds >= 0.7333 and @5 recovers >= 0.9333")
    at1, at5 = table["C_merged"][1], table["C_merged"][5]
    print(f"    @1 {at1:.4f} {'PASS' if at1 >= 0.7333 else 'FAIL'}   "
          f"@5 {at5:.4f} {'PASS' if at5 >= 0.9333 else 'FAIL'}")

    if args.journal:
        from mud_detection.receipt import verify
        v = verify(args.journal)
        print(f"\n  receipted: ok={v['ok']} rows={v['checked']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
