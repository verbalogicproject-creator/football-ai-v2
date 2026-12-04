"""Diagnose the 4 surviving misses: do the gold atoms have edges, and where do they
rank (full list) with edges wired vs not? Grounds the 'weak re-ranker' claim."""
from __future__ import annotations

import json
from pathlib import Path

from repro_eco_index import build_kg, load_corpus, load_queries

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "eco-index"

GOLD = [
    "mcp_server::nlke-full",
    "mcp_server::gemini-kg-rag",
    "claude_command::atlas-kb__atlas-ingest-kb",
    "plugin::cascade",
]


def edges_incident(edges, node_id):
    return [e for e in edges if e["source_id"] == node_id or e["target_id"] == node_id]


def rank_of(kg, query, node_id, limit=150):
    res = kg.query(query, limit=limit)
    ids = [h.get("node_id") for h in res]
    return (ids.index(node_id) + 1) if node_id in ids else None


def main():
    items, edges = load_corpus()
    queries = {q["expected_ids"][0]: q["q"] for q in load_queries() if q["expected_ids"]}
    ids = {it["item_id"] for it in items}

    kg_off, *_ = build_kg(items, edges, small_threshold=500, wire_edges=False)
    kg_on, *_ = build_kg(items, edges, small_threshold=500, wire_edges=True)

    for g in GOLD:
        present = g in ids
        inc = edges_incident(edges, g)
        # find the query whose gold includes g
        q = next((qq["q"] for qq in load_queries() if g in qq["expected_ids"]), None)
        print(f"\n=== {g}   (in corpus: {present}, incident edges: {len(inc)})")
        for e in inc[:8]:
            other = e["target_id"] if e["source_id"] == g else e["source_id"]
            in_corpus = "✓" if other in ids else "✗DANGLING"
            print(f"     {e['relation']:<16} ↔ {other}  [{in_corpus}]")
        if q:
            r_off = rank_of(kg_off, q, g)
            r_on = rank_of(kg_on, q, g)
            print(f"     query: {q[:70]!r}")
            print(f"     rank  edges OFF: {r_off}   edges ON: {r_on}")

    kg_off.close()
    kg_on.close()


if __name__ == "__main__":
    main()
