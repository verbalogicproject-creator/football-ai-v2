"""Per-context measurement harness (the L7 empirical layer).

Tags each eval + held-out query with a context (C1-C5) so the measured fold-in can
report recall PER CONTEXT — the unit of decision for the combination x context map.
Law #2: a combination is is_mud(combination | context), never context-free.

This file has two jobs:
  1. `suggest`  — rule-based SEED tag per query (to review, not to trust).
  2. once CONTEXT_MAP is locked (below), `recall_by_context(config)` measures recall@k
     per context for any signal configuration, frozen against repro_alpha_beta_gamma.run.

Contexts (from the SOT):
  C1 exact-entity lookup     — names a specific atom; BM25 + type-match dominate
  C2 capability / paraphrase — describes a need in own words; declared-alpha is the lever (HARDEST)
  C3 aggregator / bundle     — wants a plugin/suite; the answer is an aggregator
  C4 relational / multi-hop  — asks about connections/composition/dependencies
  C5 type-disambiguation     — query implies a kind ("MCP server for...")
"""
from __future__ import annotations

import re

from repro_eco_index import load_corpus, load_queries
from repro_heldout import HELDOUT

RELATIONAL = ["compose", "depend", "connect", "part of", "bundl", "aggregat",
              "what uses", "what calls", "downstream", "upstream", "suite", "collection"]
TYPE_WORDS = ["mcp", "plugin", "agent", "subagent", "skill", "command", "repo", "repository"]


def toks(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def gold_tokens(gold_ids, by_id) -> set[str]:
    t: set[str] = set()
    for g in gold_ids:
        it = by_id.get(g)
        if it:
            t |= toks(it.get("display_name", ""))
            t |= toks(it.get("description", "")[:120])
        t |= toks(g.split("::")[-1].replace("__", " ").replace("-", " "))
    return t


def suggest(q: str, gold_ids, by_id) -> tuple[list[str], int]:
    ql = q.lower()
    tags: set[str] = set()
    if any(w in ql for w in RELATIONAL):
        tags.add("C4")
    if any(w in ql for w in ("plugin", "bundl", "suite", "aggregat", "collection")):
        tags.add("C3")
    if any(re.search(r"\b" + re.escape(w) + r"\b", ql) for w in TYPE_WORDS):
        tags.add("C5")
    overlap = len(toks(q) & gold_tokens(gold_ids, by_id))
    if overlap >= 3:
        tags.add("C1")
    if overlap <= 1:
        tags.add("C2")
    if not tags:
        tags.add("C2")
    return sorted(tags), overlap


def all_queries():
    """Unified [(source, q, expected_ids)] over eval + held-out."""
    out = []
    for x in load_queries():
        out.append(("eval", x["q"], x["expected_ids"]))
    for x in HELDOUT:
        out.append(("held", x["q"], x["expected_ids"]))
    return out


def main():
    items, _ = load_corpus()
    by_id = {it["item_id"]: it for it in items}
    rows = all_queries()
    print(f"{len(rows)} queries (30 eval + 19 held-out) — auto-suggested contexts:\n")
    from collections import Counter
    tally = Counter()
    for src, q, gold in rows:
        tags, ov = suggest(q, gold, by_id)
        for t in tags:
            tally[t] += 1
        gk = ",".join(sorted({g.split("::")[0] for g in gold}))
        print(f"[{src}] ov={ov} {'/'.join(tags):9} | {q[:60]!r}")
        print(f"          gold={gold[0]}  ({gk})")
    print("\ntag tally (queries may be multi-context):", dict(tally))

    for label, kw in (("base α·β·γ", {}), ("base + type-match", {"type_match": True})):
        res = recall_by_context(**kw)
        print(f"\n── per-context recall — {label}")
        for c in ("ALL", "C1", "C2", "C3", "C4", "C5"):
            rk, n = res[c]
            if rk is None:
                print(f"   {c}      : (no queries)")
            else:
                print(f"   {c} (n={n:2d}): r@3={rk[0]:.3f}  r@5={rk[1]:.3f}  r@10={rk[2]:.3f}")


def recall_by_context(*, type_match=False, parent_boost=False):
    """Per-context recall@3/5/10 using the FROZEN scorer (rank_all). A query buckets
    into every context tag it carries; 'ALL' is the full set. This is the L7 empirical
    layer — the measured fold-in reports Δ PER CONTEXT (law #2)."""
    from collections import defaultdict

    from repro_alpha_beta_gamma import rank_all

    items, edges = load_corpus()
    by_id = {it["item_id"]: it for it in items}
    rows = all_queries()
    queries = [{"q": q, "expected_ids": gold} for _, q, gold in rows]
    tags_per = [suggest(q, gold, by_id)[0] for _, q, gold in rows]
    ranked = rank_all(items, edges, queries, type_match=type_match, parent_boost=parent_boost)

    buckets: dict[str, list] = defaultdict(list)
    for tags, r in zip(tags_per, ranked):
        for c in tags:
            buckets[c].append(r)
    buckets["ALL"] = ranked

    def rk(rs):
        n = len(rs)
        return tuple(sum(1 for r in rs if any(e in r["ranked"][:k] for e in r["expected"])) / n
                     for k in (3, 5, 10))

    out = {}
    for c in ("ALL", "C1", "C2", "C3", "C4", "C5"):
        rs = buckets.get(c, [])
        out[c] = (rk(rs) if rs else None, len(rs))
    return out


if __name__ == "__main__":
    main()
