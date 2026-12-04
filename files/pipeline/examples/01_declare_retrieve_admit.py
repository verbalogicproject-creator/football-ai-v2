"""End-to-end on the EU AI Act fixture: declare, retrieve, receipt, then admit.

    python examples/01_declare_retrieve_admit.py

Verify your build: the last line must read `example ok`.

What this demonstrates is the question the pipeline exists to answer. Not "does retrieval
work" — plenty of things retrieve. The question is: **does the declared-edge layer earn
its place, and can you prove it to someone who was not there?**

So the example gates the pipeline's own headline mechanism. `base` is lexical retrieval
alone; `candidate` is the same retrieval with the 19 declared regulatory cross-reference
edges contributing. Whatever the gate says about that comparison is the honest state of
the claim — including, and especially, if it says the sample cannot settle it.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from kg_rag_pipeline import admit, answer, declare
from kg_rag_pipeline.retrieve import DEFAULT_WEIGHTS, rank

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "eu-ai-act"
load = lambda name: json.loads((FIX / name).read_text())  # noqa: E731


def main() -> None:
    nodes, edges = load("nodes.json"), load("edges.json")
    queries, gold = load("queries.json"), load("gold.json")

    # ── L2: declare ───────────────────────────────────────────────────────────
    corpus = declare(nodes, edges, name="eu-ai-act")
    print("DECLARED CORPUS")
    for key, value in corpus.summary().items():
        print(f"  {key:<16} {value}")

    # ── L3 + L5: retrieve and receipt one answer ──────────────────────────────
    print("\nONE ANSWER, RECEIPTED")
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "runs.db")
        a = answer(corpus, queries["q02_art53_1_a_annex_xi"], limit=3, journal_path=db)
        print(f"  task: {a.task[:66]}…")
        for hit in a.hits:
            print(f"    {hit.node_id:<12} score={hit.score:.4f} "
                  f"lex={hit.lexical:.3f} graph={hit.graph:.3f} via {'+'.join(hit.sources)}")
        print(f"  receipt: seq={a.receipt.get('seq')} verified={a.receipt.get('verified')}")
        assert a.receipt.get("verified"), "the run journal must verify"

    # ── L7: does the declared-edge layer earn its place? ──────────────────────
    # Same retrieval both sides; the only difference is whether declared edges contribute.
    def rankings(use_edges: bool) -> dict[str, list[str]]:
        w = DEFAULT_WEIGHTS if use_edges else DEFAULT_WEIGHTS.without_graph()
        return {qid: [h.node_id for h in rank(corpus, q, limit=5, weights=w)]
                for qid, q in queries.items()}

    base, candidate = rankings(False), rankings(True)

    from mud_detection.signals import recall_at_k

    print(f"\nDECLARED EDGES ON vs OFF   (gamma={DEFAULT_WEIGHTS.gamma}, n={len(queries)})")
    for k in (1, 3, 5):
        b, c = recall_at_k(base, gold, k=k), recall_at_k(candidate, gold, k=k)
        print(f"  recall@{k}  lexical-only {b:.4f}   +declared-edges {c:.4f}   delta {c - b:+.4f}")

    # Gate at every cutoff, then correct across them. k is not a free parameter to choose
    # after seeing which one flatters the result — gating at three k's is three hypotheses
    # on one sample, so the family gets a Benjamini-Hochberg decision. Reporting only the
    # best k would be the precise error this layer exists to prevent.
    from mud_detection.stats import benjamini_hochberg

    degree = {k: float(v) for k, v in corpus.degree.items()}
    with tempfile.TemporaryDirectory() as tmp:
        db = str(Path(tmp) / "admissions.db")
        decisions = [
            admit(candidate, base, gold, nuisance={"degree": degree},
                  k=k, seed=0, iterations=2000,
                  journal_path=db, label=f"declared-edge-layer-k{k}")
            for k in (1, 3, 5)
        ]
        survives = benjamini_hochberg(
            [float(d.delta["p_value"]) for d in decisions], alpha=0.05
        )
        for k, d, bh in zip((1, 3, 5), decisions, survives):
            corrected = d.verdict if (d.admitted and bh) else "NOT_ESTABLISHED"
            print(f"\n  k={k}  screen={d.screen_verdict}  verdict={d.verdict}"
                  f"  BH {'survives' if bh else 'FAILS'}  ==> {corrected}")
            print(f"       delta={d.delta['delta']} CI[{d.delta['lo']},{d.delta['hi']}] "
                  f"p={d.delta['p_value']}  receipt seq={d.receipt.get('seq')}")
            assert d.receipt.get("verified"), "the admission journal must verify"

    # The gate's answer is data, not a target. An example that only passed when the
    # verdict was flattering would be a demo, not a test.
    print("\nexample ok")


if __name__ == "__main__":
    main()
