#!/usr/bin/env python3
"""Phase 7 — the second corpus, and the question `kg-rag fit` has to answer.

Every measurement this repository holds was taken on one corpus (EU AI Act, n=30). A
pipeline whose thesis is *fitted per corpus* cannot demonstrate that on a single corpus:
two corpora fitted DIFFERENTLY is the whole claim, and one corpus fitted once is an
anecdote.

This runs the second corpus — eco-index, 150 items, 49 queries with a held-out split — and
asks three things:

**1. Does the D2 engine choice hold here?** The engine decision was measured on EU AI Act
and reasoned from a guardrail, not from a preference. If `declared_core` is clearly worse on
a second corpus, that decision needs revisiting rather than inheriting.

**2. Where is this corpus weak?** Per-context recall (C1-C5), so the weakness is located
rather than averaged away.

**3. Does the scoping lever TRANSFER?** This is the falsifiable form of `kg-rag fit`.
Paraphrase is independently the weakest class on both corpora — gemini 0.643 of 28,
eco-index C2 0.727 of 11. On gemini it was closed by routing queries to a scoped index
(0.643 -> 0.929), which worked by removing a sub-corpus whose vocabulary collided.

A null here is a RESULT, not a failure. If the same intervention helps one corpus and does
nothing on another, that is per-corpus fitting demonstrated — it is the difference between
"these are the settings" and "these are the settings *for this corpus*."

    python tools/corpus2_fit.py
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "repro"))

EXIT_OK, EXIT_BAD_INPUT = 0, 2
KS = (1, 3, 5, 10)


def load_everything():
    import repro_eco_index as R
    import context_harness as CH
    from kg_rag_pipeline import declare

    items, edges = R.load_corpus()
    queries = list(R.load_queries())
    try:
        from repro_heldout import HELDOUT
        queries += list(HELDOUT)
    except Exception:
        pass

    by_id = {it["item_id"]: it for it in items}
    nodes = {
        it["item_id"]: f"{it.get('display_name','')}\n{it.get('description','')}"
        for it in items
    }
    # Edges whose endpoints are not declared nodes are dropped DELIBERATELY and counted.
    # `declare(strict=True)` would raise; silently dropping them would hide how much of the
    # declared graph actually reaches retrieval, which is a number worth printing.
    wanted = [{"source": e["source_id"], "target": e["target_id"], "relation": e["relation"]}
              for e in edges]
    live = [e for e in wanted if e["source"] in nodes and e["target"] in nodes]
    corpus = declare(nodes, live, name="eco-index")
    return corpus, queries, by_id, CH, len(wanted), len(live)


class BgeIndex:
    """A `declared_core.DenseIndex` backed by a locally-served bge-large.

    THE FOURTH LEG, POPULATED. `declared_core` has fused four ranked lists since it was
    written and this one has been empty in every measurement this program holds — which is
    why `intent.reallocate_absent` had to exist. This is the first time the engine runs with
    the signal it was designed around.

    Embeddings are cached on disk: 150 documents at batch 4 is ~38 round trips, and a
    measurement that re-embeds the corpus on every arm would spend its time in HTTP rather
    than in retrieval.
    """

    ENDPOINT = "http://127.0.0.1:8140/v1/embeddings"

    def __init__(self, nodes: dict, cache: Path):
        self._ids = list(nodes)
        self._cache = cache
        self._vecs = self._load_or_embed([nodes[i] for i in self._ids])

    def _embed(self, texts: list[str], batch: int = 4) -> list[list[float]]:
        import urllib.request
        out = []
        for i in range(0, len(texts), batch):
            chunk = [t[:1200] for t in texts[i:i + batch]]
            req = urllib.request.Request(
                self.ENDPOINT, data=json.dumps({"input": chunk, "model": "bge"}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                payload = json.loads(r.read())
            for d in payload["data"]:
                e = d["embedding"]
                out.append(e[0] if e and isinstance(e[0], list) else e)
        return out

    def _load_or_embed(self, texts):
        if self._cache.exists():
            cached = json.loads(self._cache.read_text())
            if len(cached) == len(texts):
                return cached
        vecs = self._embed(texts)
        self._cache.parent.mkdir(parents=True, exist_ok=True)
        self._cache.write_text(json.dumps(vecs))
        return vecs

    @staticmethod
    def _cos(a, b):
        import math
        num = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a)) or 1.0
        nb = math.sqrt(sum(x * x for x in b)) or 1.0
        return num / (na * nb)

    def search(self, query: str, limit: int = 25):
        qv = self._embed([query])[0]
        scored = sorted(((self._cos(qv, v), i) for i, v in zip(self._ids, self._vecs)),
                        reverse=True)[:limit]
        return [{"table": "provisions", "id": i, "dense_score": s} for s, i in scored]


def gold_ids(q):
    raw = q.get("expected_ids")
    if isinstance(raw, str):
        import ast
        try:
            return list(ast.literal_eval(raw))
        except Exception:
            return [raw]
    return list(raw or [])


def p_two_sided(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def rankings(corpus, queries, engine, *, restrict=None, by_id=None, dense=None):
    """id -> ranked node ids. `restrict` keeps only nodes of the given declared kinds."""
    from kg_rag_pipeline.retrieve import rank
    out = {}
    for i, q in enumerate(queries):
        hits = [h.node_id for h in rank(corpus, q["q"], limit=None, engine=engine,
                                        dense=dense)]
        if restrict:
            hits = [h for h in hits if by_id.get(h, {}).get("item_kind") in restrict]
        out[i] = hits
    return out


def recall(ranked, queries, k):
    hit = sum(1 for i, q in enumerate(queries) if set(ranked[i][:k]) & set(gold_ids(q)))
    return hit / len(queries)


def per_query(ranked, queries, k):
    return {i: bool(set(ranked[i][:k]) & set(gold_ids(q))) for i, q in enumerate(queries)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="corpus2_fit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-k", type=int, default=3, help="cutoff for the scoping test")
    ap.parse_args(argv)

    try:
        corpus, queries, by_id, CH, n_edges, n_live = load_everything()
    except Exception as exc:
        print(f"corpus2_fit: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT

    print(f"corpus:  eco-index — {len(corpus.nodes)} nodes, {n_live}/{n_edges} declared "
          f"edges live (rest dangle), {len(queries)} queries\n")

    # ── 1. does the D2 engine choice hold on a second corpus? ────────────────────
    arms = {e: rankings(corpus, queries, e) for e in ("hand_written", "declared_core")}
    print("=== 1. ENGINE — does the D2 choice hold here? ===")
    print("   k    A hand_written   B declared_core    discordant(B-better, A-better)      p")
    for k in KS:
        a, b = per_query(arms["hand_written"], queries, k), per_query(arms["declared_core"], queries, k)
        bb = sum(1 for i in a if not a[i] and b[i])
        cc = sum(1 for i in a if a[i] and not b[i])
        print(f"  {k:2d}       {recall(arms['hand_written'], queries, k):.4f}"
              f"          {recall(arms['declared_core'], queries, k):.4f}"
              f"            ({bb},{cc})            {p_two_sided(bb, cc):.4f}")

    # ── 1b. BGE ENRICHMENT — the fourth leg, populated for the first time ───────
    cache = Path("/tmp/claude-0/-root-projects/89cde0bf-cfc3-4a9c-aa98-1a566c1e9f29/"
                 "scratchpad/eco_bge.json")
    try:
        bge = BgeIndex(dict(corpus.nodes), cache)
        arms["declared_core+bge"] = rankings(corpus, queries, "declared_core", dense=bge)
        print("\n=== 1b. BGE ENRICHMENT — declared_core's dense leg, populated ===")
        print("   k    lexical only   + BGE dense    discordant(BGE-better, lex-better)      p")
        for k in KS:
            a = per_query(arms["declared_core"], queries, k)
            b = per_query(arms["declared_core+bge"], queries, k)
            bb = sum(1 for i in a if not a[i] and b[i])
            cc = sum(1 for i in a if a[i] and not b[i])
            print(f"  {k:2d}       {recall(arms['declared_core'], queries, k):.4f}"
                  f"         {recall(arms['declared_core+bge'], queries, k):.4f}"
                  f"          ({bb},{cc})            {p_two_sided(bb, cc):.4f}")
    except Exception as exc:
        print(f"\n=== 1b. BGE ENRICHMENT — SKIPPED: {type(exc).__name__}: {exc}")

    # ── 2. where is this corpus weak? ───────────────────────────────────────────
    tags = {}
    for i, q in enumerate(queries):
        try:
            tags[i] = set(CH.suggest(q["q"], gold_ids(q), by_id)[0])
        except Exception:
            tags[i] = set()
    have_bge = "declared_core+bge" in arms
    print("\n=== 2. PER-CONTEXT — where is it weak, and does BGE reach it? ===")
    hdr = "   context      n     r@1     r@3     r@5    r@10"
    print(hdr + ("        | +BGE r@1   r@3   r@5" if have_bge else ""))
    for c in ("C1", "C2", "C3", "C4", "C5"):
        idx = [i for i, t in tags.items() if c in t]
        if not idx:
            continue
        def row_for(arm, ks):
            return [f"{sum(1 for i in idx if set(arms[arm][i][:k]) & set(gold_ids(queries[i])))/len(idx):.3f}"
                    for k in ks]
        base_row = row_for("declared_core", KS)
        line = f"   {c:10s} {len(idx):3d}   " + "   ".join(base_row)
        if have_bge:
            line += "        | " + "  ".join(row_for("declared_core+bge", (1, 3, 5)))
        print(line)

    # ── 3. does the scoping lever transfer? ─────────────────────────────────────
    print("\n=== 3. DOES SCOPING TRANSFER? (the kg-rag fit question) ===")
    kinds = sorted({it.get("item_kind") for it in by_id.values() if it.get("item_kind")})
    print(f"  declared kinds available to scope on: {kinds}")
    gold_kinds = {}
    for i, q in enumerate(queries):
        ks = {by_id.get(g, {}).get("item_kind") for g in gold_ids(q)}
        gold_kinds[i] = {x for x in ks if x}
    # An ORACLE scope: restrict to the gold's own kind. This is the CEILING the lever could
    # reach if a perfect router existed — if the ceiling is low there is nothing to route to.
    k = 3
    base = per_query(arms["declared_core"], queries, k)
    oracle = {}
    for i, q in enumerate(queries):
        if not gold_kinds[i]:
            oracle[i] = base[i]
            continue
        hits = [h for h in arms["declared_core"][i]
                if by_id.get(h, {}).get("item_kind") in gold_kinds[i]]
        oracle[i] = bool(set(hits[:k]) & set(gold_ids(q)))
    bb = sum(1 for i in base if not base[i] and oracle[i])
    cc = sum(1 for i in base if base[i] and not oracle[i])
    print(f"\n  ORACLE kind-scoping at k={k} (the CEILING, not a shippable router):")
    print(f"    unscoped {sum(base.values())}/{len(queries)}"
          f"  ->  oracle-scoped {sum(oracle.values())}/{len(queries)}"
          f"   discordant ({bb},{cc})  p={p_two_sided(bb, cc):.4f}")
    c2 = [i for i, t in tags.items() if "C2" in t]
    if c2:
        b2 = sum(1 for i in c2 if base[i])
        o2 = sum(1 for i in c2 if oracle[i])
        print(f"    on C2 (paraphrase, n={len(c2)}): {b2}/{len(c2)} -> {o2}/{len(c2)}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
