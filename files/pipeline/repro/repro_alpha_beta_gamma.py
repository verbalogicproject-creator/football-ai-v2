"""Phase-1 experiment: reproduce the eco-index's PROVEN 0.967 recall through the
unified engine's BM25 (β) + the DECLARED rubric-vector α + declared degree γ.

The eco-index scored recall@3/5/10 = 0.867/0.900/0.967 with a LINEAR blend
    score = 0.40·α + 0.45·β + 0.15·γ
  α = cosine( query→dim projection (declared keyword table) , node's L2-normed
              20-dim rubric vector (scores.jsonl) )        ← the dominant signal
  β = normalized BM25                                       ← declared_core.bm25_search
  γ = log1p(edge_degree), max-normalized                    ← declared degree centrality

This isolates SIGNAL from FUSION: β comes from the unified engine; α/γ are declared
artifacts. If this reproduces ~0.967, the recall lever is the declared α signal and
the pipeline's fusion layer needs a linear-blend mode (RRF alone got 0.833).

Run with the same PYTHONPATH as repro_eco_index.py.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from repro_eco_index import build_kg, load_corpus, load_queries

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "eco-index"
REFERENCE = {"recall@3": 0.867, "recall@5": 0.900, "recall@10": 0.967}
ALPHA, BETA, GAMMA = 0.40, 0.45, 0.15

# The DECLARED query→dimension keyword table (verbatim from eco-index sdk.py).
DIM_KEYWORDS: dict[str, list[str]] = {
    "implementation_complexity": ["complex", "architecture", "multi-module", "layers"],
    "learning_curve": ["learn", "prerequisite", "onboard", "steep", "understand"],
    "orchestration_depth": ["orchestrat", "coordinat", "dispatch", "workflow", "multi-agent"],
    "state_management_needs": ["state", "persist", "database", "storage", "memory", "event log", "log", "append"],
    "domain_expertise_required": ["domain", "specializ", "vertical", "expert"],
    "modularity_composability": ["modular", "composable", "reusable", "standalone"],
    "integration_pattern_strength": ["integrat", "combine", "bundle", "unified", "frontend", "backend", "endpoint"],
    "generative_template_potential": ["template", "scaffold", "generate", "pattern"],
    "reliability_requirements": ["reliable", "critical", "safe", "fault", "crash"],
    "meta_learning_contribution": ["meta", "insight", "learn", "improve", "knowledge"],
    "knowledge_graph_enrichment": ["kg", "graph", "enrich", "node", "edge", "knowledge", "canvas", "renderer"],
    "recursive_improvement_potential": ["recursive", "self-improv", "upgrade", "evolve"],
    "cross_domain_transfer_ability": ["transfer", "general", "reuse", "agnostic"],
    "cost_per_query_optimization": ["cost", "cheap", "free", "local", "cache"],
    "parallel_dispatch_potential": ["parallel", "concurrent", "fanout", "batch"],
    "context_efficiency": ["context", "token", "efficient", "lightweight", "small"],
    "substrate_layer": ["substrate", "layer", "l1", "l2", "infrastructure"],
    "declaration_completeness": ["declar", "kind", "schema", "provenance", "spec", "validates", "payload", "register"],
    "evolution_state": ["mature", "production", "mvp", "stub", "deprecated"],
    "usage_recency": ["recent", "active", "used", "current", "today"],
}


def load_scores() -> tuple[list[str], dict[str, list[float]]]:
    """Return (dim_names in fixed order, {item_id: L2-normed 20-vector})."""
    rows = [json.loads(l) for l in (FIX / "scores.jsonl").read_text().splitlines() if l.strip()]
    dim_names = sorted({r["dimension"] for r in rows})
    idx = {d: i for i, d in enumerate(dim_names)}
    vecs: dict[str, list[float]] = {}
    for r in rows:
        v = vecs.setdefault(r["item_id"], [0.0] * len(dim_names))
        v[idx[r["dimension"]]] = float(r["score"])
    for iid, v in vecs.items():
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        vecs[iid] = [x / norm for x in v]
    return dim_names, vecs


def query_dim_vector(query: str, dim_names: list[str]) -> list[float]:
    q = query.lower()
    vec = [0.2] * len(dim_names)
    for i, dim in enumerate(dim_names):
        for kw in DIM_KEYWORDS.get(dim, []):
            if kw in q:
                vec[i] = min(1.0, vec[i] + 0.35)
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def bm25_normalized(conn, schema, query: str, item_ids: list[str]) -> dict[str, float]:
    """declared_core BM25 → {id: normalized score in [0,1], higher=better}."""
    from declared_core.retrieval.bm25 import bm25_search

    hits = bm25_search(conn, schema, query, limit=len(item_ids) + 50)
    # SQLite bm25() : lower (more negative) = better. Flip so higher = better.
    raw = {str(h["id"]): -float(h["bm25_rank"]) for h in hits}
    if not raw:
        return {}
    mx = max(raw.values())
    if mx <= 0:
        # all non-positive; shift so best = 1.0
        lo = min(raw.values())
        span = (mx - lo) or 1.0
        return {k: (v - lo) / span for k, v in raw.items()}
    return {k: max(0.0, v) / mx for k, v in raw.items()}


def degree_gamma(edges: list[dict], item_ids: list[str]) -> dict[str, float]:
    deg: dict[str, int] = {i: 0 for i in item_ids}
    ids = set(item_ids)
    for e in edges:
        if e["source_id"] in ids:
            deg[e["source_id"]] += 1
        if e["target_id"] in ids:
            deg[e["target_id"]] += 1
    boosts = {i: math.log1p(d) for i, d in deg.items()}
    mx = max(boosts.values()) or 1.0
    return {i: b / mx for i, b in boosts.items()}


# ── two declared, GENERAL boosts (no per-query tuning) ────────────────────────
# Parent-boost: a child's evidence flows to its parent along an aggregation edge
# (child -> parent = source -> target). An aggregator (plugin) inherits its BEST
# matching component's relevance — `max`, not sum, so many weak children can't inflate it.
AGG_RELATIONS = ("composes_on", "mounts_into")
PARENT_LAMBDA = 0.5
# Type-match: NARROW, unambiguous cues only. The naive broad table ("agent",
# "command", "skill") mislabels queries that merely mention those words (e.g.
# "Sonnet agent" wants a skill, not an agent) and net-hurts recall. Keep only cues
# that unambiguously mean "I want THIS kind of atom". NB plugin atoms have item_kind
# "component_registry" (verified); "aggregat/bundle/suite" = the aggregation intent
# that means the user wants the plugin itself, not a component.
TYPE_KEYWORDS: dict[str, list[str]] = {
    "mcp_server": ["mcp server", "mcp"],
    "component_registry": ["plugin", "aggregat", "bundle", "suite", "collection"],
}
TYPE_BONUS = 0.15
# Parent-boost only fires for an AGGREGATION query (one that cues component_registry) —
# otherwise it buries the child that is itself the answer.
AGG_INTENT_KIND = "component_registry"


def parent_map(edges, ids: set) -> dict[str, list[str]]:
    m: dict[str, list[str]] = {}
    for e in edges:
        if e["relation"] in AGG_RELATIONS and e["source_id"] in ids and e["target_id"] in ids:
            m.setdefault(e["source_id"], []).append(e["target_id"])
    return m


def cued_kinds(query: str) -> set[str]:
    q = query.lower()
    return {kind for kind, kws in TYPE_KEYWORDS.items() if any(kw in q for kw in kws)}


def rank_all(items, edges, queries, *, type_match: bool = False, parent_boost: bool = False):
    """Frozen scorer → per-query {q, expected, ranked}. SINGLE source of truth for
    ranking; both run() and the per-context harness consume this (no scoring drift)."""
    item_ids = [it["item_id"] for it in items]
    kind_of = {it["item_id"]: it["item_kind"] for it in items}
    dim_names, node_vecs = load_scores()
    gamma = degree_gamma(edges, item_ids)
    pmap = parent_map(edges, set(item_ids))

    kg, _, _ = build_kg(items, edges, small_threshold=500, wire_edges=False)
    out = []
    for q in queries:
        qtext = q["q"]
        qvec = query_dim_vector(qtext, dim_names)
        bm = bm25_normalized(kg.conn, kg.corpus, qtext, item_ids)
        base = {}
        for iid in item_ids:
            nv = node_vecs.get(iid)
            alpha = sum(a * b for a, b in zip(nv, qvec)) if nv else 0.0
            alpha = min(1.0, max(0.0, alpha))
            base[iid] = ALPHA * alpha + BETA * bm.get(iid, 0.0) + GAMMA * gamma.get(iid, 0.0)

        final = dict(base)
        ck = cued_kinds(qtext)
        # parent-boost: ONLY for an aggregation query; parent += λ · max(base over children)
        if parent_boost and AGG_INTENT_KIND in ck:
            agg: dict[str, float] = {}
            for child, parents in pmap.items():
                for p in parents:
                    agg[p] = max(agg.get(p, 0.0), base.get(child, 0.0))
            for p, v in agg.items():
                final[p] = final.get(p, 0.0) + PARENT_LAMBDA * v
        # type-match: cued-kind atoms get a flat bonus
        if type_match and ck:
            for iid in item_ids:
                if kind_of.get(iid) in ck:
                    final[iid] += TYPE_BONUS

        ranked = sorted(item_ids, key=lambda i: final[i], reverse=True)
        out.append({"q": qtext, "expected": q["expected_ids"], "ranked": ranked})
    kg.close()
    return out


def run(items, edges, queries, *, type_match: bool = False, parent_boost: bool = False):
    ks = (3, 5, 10)
    hits = {k: 0 for k in ks}
    misses = []
    hit10: set[str] = set()
    for r in rank_all(items, edges, queries, type_match=type_match, parent_boost=parent_boost):
        ranked, exp, qtext = r["ranked"], r["expected"], r["q"]
        for k in ks:
            if any(e in ranked[:k] for e in exp):
                hits[k] += 1
        if any(e in ranked[:10] for e in exp):
            hit10.add(qtext)
        else:
            misses.append({"q": qtext, "expected": exp, "top5": ranked[:5]})
    n = len(queries)
    return {f"recall@{k}": hits[k] / n for k in ks}, misses, hit10


def _print(tag, recall, misses):
    print(tag)
    for k in (3, 5, 10):
        r, ref = recall[f"recall@{k}"], REFERENCE[f"recall@{k}"]
        print(f"   recall@{k:<2} = {r:.3f}   (ref {ref:.3f}, Δref {r - ref:+.3f})")
    print(f"   misses@10: {len(misses)}")
    for m in misses:
        print(f"      • {m['q'][:58]!r} → want {m['expected']}, got {m['top5'][:3]}")


def main():
    items, edges = load_corpus()
    queries = load_queries()
    print(f"corpus: {len(items)} atoms, {len(edges)} edges | queries: {len(queries)}")
    print(f"blend: α={ALPHA} · β={BETA} · γ={GAMMA}  |  parent-boost λ={PARENT_LAMBDA} (gated on "
          f"aggregation cue), type-match +{TYPE_BONUS} (narrow cues)\n")

    configs = [
        ("α·β·γ  (no boosts)", dict(type_match=False, parent_boost=False)),
        ("+ type-match only", dict(type_match=True, parent_boost=False)),
        ("+ parent-boost only", dict(type_match=False, parent_boost=True)),
        ("+ BOTH (type-match + parent-boost)", dict(type_match=True, parent_boost=True)),
    ]
    base_hit = None
    for tag, kw in configs:
        recall, miss, hit = run(items, edges, queries, **kw)
        _print(f"── {tag}", recall, miss)
        if base_hit is None:
            base_hit = hit
        else:
            newly = sorted(q[:44] for q in hit - base_hit)
            regr = sorted(q[:44] for q in base_hit - hit)
            print(f"   vs base: recovered {newly or 'none'} | REGRESSED {regr or 'none'}")
        print()


if __name__ == "__main__":
    main()
