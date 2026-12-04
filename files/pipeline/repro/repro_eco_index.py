"""Phase-1 reproduction harness — eco-index recall through the UNIFIED engine.

Loads the real glassbox-os eco-index corpus (150 atoms + 140 declared edges) into a
`kg_toolkit` KnowledgeGraph, then measures recall@{3,5,10} over the 30 frozen gold
queries THROUGH the declared_core hybrid engine — the same retrieval stack
declared-grep / declared-context / declared-engine all ride.

This is the honest BASELINE: BM25 + implicit structural expansion (shared node_type
+ tag overlap), BEFORE the typed edges are wired in as `declared_core.Link` hops.
The edges→links graph boost is measured as a DELTA against this number.

Reference (bespoke eco-index sdk, α·dim + β·BM25 + γ·graph):
    recall@3 = 0.867   recall@5 = 0.900   recall@10 = 0.967

Run:
    PYTHONPATH=/root/projects/declared_core:/root/projects/declared-engine:\
/root/projects/kg_toolkit:/root/projects/sqlite3-sag python3 repro/repro_eco_index.py
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "eco-index"
REFERENCE = {"recall@3": 0.867, "recall@5": 0.900, "recall@10": 0.967}


def load_queries() -> list[dict]:
    """Pull the QUERIES literal out of the reference eval file without importing sdk."""
    tree = ast.parse((FIX / "eval_reference.py").read_text())
    for node in tree.body:
        # `QUERIES: list[dict] = [...]` is an AnnAssign; `QUERIES = [...]` an Assign
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == "QUERIES" and node.value is not None:
            return ast.literal_eval(node.value)
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "QUERIES" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise SystemExit("QUERIES not found in eval_reference.py")


def load_corpus() -> tuple[list[dict], list[dict]]:
    items = [json.loads(l) for l in (FIX / "items.jsonl").read_text().splitlines() if l.strip()]
    edges = [json.loads(l) for l in (FIX / "edges.jsonl").read_text().splitlines() if l.strip()]
    return items, edges


def neighbor_tags(kept_edges: list[dict]) -> dict[str, list[str]]:
    """Option A: materialize each declared edge as a SHARED token on both endpoints.

    For edge (u,v) the token ``edge~<sorted u,v>`` lands in both u's and v's tag list,
    so the two endpoints overlap on exactly that token. ``structural.expand_from_anchors``
    then surfaces v when u is a BM25 anchor (and vice versa) — one true graph hop, fed
    through the existing tag-overlap signal without touching declared_core.
    """
    per_node: dict[str, set[str]] = {}
    for e in kept_edges:
        a, b = sorted((e["source_id"], e["target_id"]))
        token = f"edge~{a}~{b}"
        per_node.setdefault(e["source_id"], set()).add(token)
        per_node.setdefault(e["target_id"], set()).add(token)
    return {nid: sorted(toks) for nid, toks in per_node.items()}


def build_kg(items: list[dict], edges: list[dict], *, small_threshold: int, wire_edges: bool):
    from kg_toolkit import Edge, EdgeType, KGSchema, KnowledgeGraph, Node, NodeType

    node_kinds = sorted({it["item_kind"] for it in items})
    relations = sorted({e["relation"] for e in edges})
    schema = KGSchema(
        name="eco-index",
        node_types=tuple(NodeType(k) for k in node_kinds),
        edge_types=tuple(EdgeType(r) for r in relations),  # permissive endpoints
        small_corpus_threshold=small_threshold,
    )
    kg = KnowledgeGraph.open(":memory:", schema)

    ids = {it["item_id"] for it in items}
    kept = [
        e for e in edges if e["source_id"] in ids and e["target_id"] in ids
    ]
    tags_for = neighbor_tags(kept) if wire_edges else {}

    nodes = []
    for it in items:
        nodes.append(
            Node(
                node_id=it["item_id"],
                node_type=it["item_kind"],
                name=it.get("display_name", ""),
                # description is the enriched prose (S1.10) — the BM25 recall driver
                docstring=it.get("description", ""),
                # tags feed ONLY structural expansion (not BM25) — the graph hop
                tags=tuple(tags_for.get(it["item_id"], ())),
                extra={
                    k: it.get(k)
                    for k in ("source_path", "marketplace", "upstream_source", "parent_atom_id")
                },
            )
        )
    kg.add_nodes(nodes)
    kg.add_edges(
        Edge(edge_type=e["relation"], source_id=e["source_id"], target_id=e["target_id"])
        for e in kept
    )
    return kg, len(nodes), len(kept)


def run_recall(kg, queries: list[dict], ks=(3, 5, 10), *, pool: int = 200) -> tuple[dict, list]:
    """Fetch a full candidate pool, then slice top-k — matching the reference sdk,
    which scored all 150 atoms and took top_k. ``limit`` is coupled to the per-signal
    candidate count *before* fusion, so a starved limit under-measures recall.
    """
    hits = {k: 0 for k in ks}
    misses = []
    n = len(queries)
    for q in queries:
        res = kg.query(q["q"], limit=pool)
        ids = [h.get("node_id") for h in res]
        expected = q["expected_ids"]
        got10 = any(e in ids[:10] for e in expected)
        for k in ks:
            if any(e in ids[:k] for e in expected):
                hits[k] += 1
        if not got10:
            misses.append({"q": q["q"], "expected": expected, "top5": ids[:5]})
    return {f"recall@{k}": hits[k] / n for k in ks}, misses


def _report(tag: str, recall: dict, misses: list, base: dict | None) -> None:
    print(f"── {tag}")
    for k in (3, 5, 10):
        r = recall[f"recall@{k}"]
        ref = REFERENCE[f"recall@{k}"]
        cols = f"   recall@{k:<2} = {r:.3f}   (ref {ref:.3f}, Δref {r - ref:+.3f}"
        if base is not None:
            cols += f", Δbase {r - base[f'recall@{k}']:+.3f}"
        print(cols + ")")
    print(f"   misses@10: {len(misses)}")
    for m in misses:
        print(f"      • {m['q'][:58]!r} → want {m['expected']}, got {m['top5'][:3]}")
    print()


def main() -> None:
    items, edges = load_corpus()
    queries = load_queries()
    print(f"corpus: {len(items)} atoms, {len(edges)} edges | queries: {len(queries)}")
    print(f"reference (bespoke sdk): {REFERENCE}\n")

    # RRF path (appropriate for a 150-atom corpus). Measure the edge-wiring DELTA.
    kg0, nn, ne = build_kg(items, edges, small_threshold=500, wire_edges=False)
    base, base_miss = run_recall(kg0, queries)
    kg0.close()
    _report("BASELINE  (BM25 + implicit structure: node_type cluster + no edges)", base, base_miss, None)

    kg1, _, ne_w = build_kg(items, edges, small_threshold=500, wire_edges=True)
    wired, wired_miss = run_recall(kg1, queries)
    kg1.close()
    _report(f"A: EDGES WIRED  ({ne_w} declared edges → shared tag tokens → structural hop)",
            wired, wired_miss, base)


if __name__ == "__main__":
    main()
