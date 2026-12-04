"""eval.py — 30-Q faithfulness harness for the eco-index hybrid retrieval.

P07 of the mcp-eco-index Sprint 0 build. Measures recall@k (k=3,5,10)
across 30 natural-language queries with ground-truth item_ids drawn from
the 149-atom corpus.

Per RAG SoT §7 faithfulness methodology:
  - Query set covers all 6 item_kinds and all 20 dims' signal domains
  - Ground truth = at least one expected_id in top-k results
  - Judge: deterministic recall (no LLM judge in P07 — pure recall@k)
  - Expected band: 0.85-0.96 per PB-14 empirical + prior KG work

Output:
  .glassbox/eco/faithfulness_<ISO>.md  — full results doc
  stdout — summary table
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Allow running from any cwd
sys.path.insert(0, str(Path(__file__).parent))
from sdk import EcoIndex

OUT_DIR = Path.home() / "glassbox-os" / ".glassbox" / "eco"

# ---------------------------------------------------------------------------
# 30 ground-truth Q&A pairs.
# expected_ids: any ONE must appear in the result set to count as a hit.
# method: "search" | "find_fit" | "both"
# ---------------------------------------------------------------------------
QUERIES: list[dict] = [
    # ---- MCP servers (6 unique servers) ----
    {
        "q": "typed event log that validates payloads before emitting",
        "expected_ids": ["mcp_server::declarum"],
        "method": "search",
        "notes": "Core declarum identity — declare-before-emit",
    },
    {
        "q": "hybrid retrieval MCP with 33 tools spanning topology and spatial navigation",
        "expected_ids": ["mcp_server::nlke-full"],
        "method": "search",
        "notes": "nlke-full is the 33-tool retrieval substrate",
    },
    {
        "q": "Gemini knowledge graph semantic search MCP",
        "expected_ids": ["mcp_server::gemini-kg-rag"],
        "method": "search",
        "notes": "gemini-kg-rag identity",
    },
    {
        "q": "planning gate MCP that persists Dots and Points as retrievable facts",
        "expected_ids": ["mcp_server::points-dots"],
        "method": "search",
        "notes": "points-dots MCP identity",
    },
    {
        "q": "read the MCP protocol specification in stdio mode local fallback",
        "expected_ids": ["mcp_server::mcp-spec-local", "mcp_server::mcp-spec"],
        "method": "search",
        "notes": "mcp-spec-local — the stdio fallback for HTTP transport bug",
    },
    {
        "q": "Gemini web search for current documentation stack updates",
        "expected_ids": ["mcp_server::gemini-stack", "mcp_server::gemini-expert"],
        "method": "search",
        "notes": "gemini-stack web search MCP",
    },
    # ---- claude_skills (8 queries) ----
    {
        "q": "6-stage cascade planning with parallel Haiku Sonnet Opus executor dispatch",
        "expected_ids": ["claude_skill::cascade__cascade-plan"],
        "method": "search",
        "notes": "cascade-plan is the flagship 6-stage orchestrator",
    },
    {
        "q": "5-agent parallel scientific analysis with adversarial steelman and red-team roles",
        "expected_ids": [
            "claude_skill::scientifix-council__scientifix",
            "claude_command::scientifix-council__scientifix",
        ],
        "method": "both",
        "notes": "scientifix — the 5-agent parallel analysis skill",
    },
    {
        "q": "convene a multi-persona council review with stage 1 parallel and stage 2 reactive",
        "expected_ids": ["claude_skill::the-council__convene"],
        "method": "both",
        "notes": "the-council:convene identity",
    },
    {
        "q": "cost telemetry report per project for cascade planning sessions",
        "expected_ids": ["claude_skill::cascade__cascade-cost-report"],
        "method": "search",
        "notes": "cascade-cost-report generates cost telemetry",
    },
    {
        "q": "resume a previously checkpointed cascade plan from its last state",
        "expected_ids": ["claude_skill::cascade__cascade-resume"],
        "method": "find_fit",
        "notes": "cascade-resume restores plan state",
    },
    {
        "q": "delegate implementation work to a Sonnet agent with full tool access",
        "expected_ids": ["claude_skill::cascade__sonnet-delegate"],
        "method": "find_fit",
        "notes": "sonnet-delegate is the Sonnet delegation primitive",
    },
    {
        "q": "epistemic gate for planning confirming Dots before formulating Points",
        "expected_ids": [
            "claude_skill::points-dots__points-dots",
            "claude_command::points-dots__points-dots",
        ],
        "method": "both",
        "notes": "points-dots D/P methodology",
    },
    {
        "q": "scaffold a KG-RAG agent for a new domain via interview and plan",
        "expected_ids": ["claude_skill::kg-rag-toolkit__scaffold-kg-rag-agent"],
        "method": "find_fit",
        "notes": "scaffold-kg-rag-agent is the template generator",
    },
    # ---- claude_commands (6 queries) ----
    {
        "q": "emit a SAG event to the declarum substrate with declare-before-emit gate",
        "expected_ids": ["claude_command::atlas-substrate__atlas-emit-sag"],
        "method": "both",
        "notes": "atlas-emit-sag is the emit command",
    },
    {
        "q": "replay a session SAG event journey chronologically from the substrate",
        "expected_ids": ["claude_command::atlas-substrate__atlas-replay-journey"],
        "method": "search",
        "notes": "atlas-replay-journey replays event stream",
    },
    {
        "q": "declare a new KIND in the ngf-kernel schema with payload spec",
        "expected_ids": ["claude_command::atlas-substrate__atlas-declare-kind"],
        "method": "both",
        "notes": "atlas-declare-kind registers new KINDs",
    },
    {
        "q": "validate a SAG event KIND against the ngf-kernel spec before acting",
        "expected_ids": ["claude_command::atlas-substrate__atlas-validate-kind"],
        "method": "search",
        "notes": "atlas-validate-kind — the validate gate",
    },
    {
        "q": "ingest a corpus into the knowledge base HybridFusion pipeline",
        "expected_ids": [
            "claude_command::atlas-kb__atlas-ingest-kb",
            "claude_agent::atlas-kb__atlas-kb-ingester",
        ],
        "method": "find_fit",
        "notes": "atlas-ingest-kb / atlas-kb-ingester — ingest pipeline",
    },
    {
        "q": "scaffold a new Aria-integrated Next.js vertical from a template",
        "expected_ids": [
            "claude_command::atlas-scaffold__atlas-scaffold-vertical",
            "claude_agent::atlas-scaffold__atlas-scaffold-executor",
        ],
        "method": "find_fit",
        "notes": "atlas-scaffold-vertical / executor",
    },
    # ---- claude_agents (6 queries) ----
    {
        "q": "auditor agent that scans projects for SAG-event-emission declare-before-emit violations",
        "expected_ids": ["claude_agent::atlas-substrate__atlas-substrate-auditor"],
        "method": "search",
        "notes": "atlas-substrate-auditor is the invariant checker",
    },
    {
        "q": "Sonnet agent that reviews code for bugs logic errors security vulnerabilities",
        "expected_ids": ["claude_agent::sonnet-toolkit__sonnet-reviewer"],
        "method": "find_fit",
        "notes": "sonnet-reviewer is the code review agent",
    },
    {
        "q": "Gemini reasoning agent for complex architectural multi-step tasks",
        "expected_ids": [
            "claude_agent::nlke-gemini__gemini-architect",
            "claude_agent::nlke-gemini__gemini-assistant",
        ],
        "method": "find_fit",
        "notes": "gemini-architect / gemini-assistant for complex reasoning",
    },
    {
        "q": "run Haiku-labeled batch implementation tasks from a Cascade plan file",
        "expected_ids": ["claude_agent::haiku-toolkit__haiku-coder"],
        "method": "find_fit",
        "notes": "haiku-coder executes Haiku-labeled plan tasks",
    },
    {
        "q": "NLKE knowledge graph adversarial peer review hostile critique agent",
        "expected_ids": ["claude_agent::nlke-council__adversarial"],
        "method": "search",
        "notes": "nlke-council adversarial peer review",
    },
    {
        "q": "diagnose non-obvious failures root cause when same fix tried multiple times",
        "expected_ids": ["claude_agent::sonnet-toolkit__sonnet-debugger"],
        "method": "find_fit",
        "notes": "sonnet-debugger for non-obvious failures",
    },
    # ---- component_registry + code_repo (4 queries) ----
    {
        "q": "plugin aggregating cascade planning delegation cost tracking and resume skills",
        "expected_ids": ["plugin::cascade"],
        "method": "search",
        "notes": "plugin::cascade is the cascade component registry",
    },
    {
        "q": "canvas OS frontend with KIND-typed node renderers and voice command handlers",
        "expected_ids": ["code_repo::kg-factory"],
        "method": "search",
        "notes": "kg-factory is the canvas OS frontend + backend repo",
    },
    {
        "q": "named-attribute KG-RAG implementation for Gemini SDK coding documentation",
        "expected_ids": ["code_repo::gemini-kg-rag-coding-expert"],
        "method": "search",
        "notes": "gemini-KG-RAG-coding-expert repo",
    },
    {
        "q": "Sonnet-tier coding review debugging and general assistant agents plugin",
        "expected_ids": ["plugin::sonnet-toolkit"],
        "method": "search",
        "notes": "sonnet-toolkit component registry",
    },
]

assert len(QUERIES) == 30, f"Expected 30 queries, got {len(QUERIES)}"


def _hit(result_ids: list[str], expected: list[str]) -> bool:
    return any(e in result_ids for e in expected)


def run_eval(eco: EcoIndex) -> dict:
    """Run all 30 queries; return full result dict."""
    results = []
    for qi, q in enumerate(QUERIES):
        query_text = q["q"]
        expected = q["expected_ids"]
        method = q["method"]
        notes = q.get("notes", "")

        search_ids_10: list[str] = []
        fit_ids_5: list[str] = []

        if method in ("search", "both"):
            sr = eco.search(query_text, top_k=10)
            search_ids_10 = [r["item_id"] for r in sr if isinstance(r, dict) and "item_id" in r]

        if method in ("find_fit", "both"):
            fr = eco.find_fit(query_text, top_k=5)
            fit_ids_5 = [r["item_id"] for r in fr if isinstance(r, dict) and "item_id" in r]

        # Merge: use whichever method was active, take best signal
        all_ids_10 = search_ids_10 if search_ids_10 else fit_ids_5
        all_ids_5 = search_ids_10[:5] if search_ids_10 else fit_ids_5
        all_ids_3 = search_ids_10[:3] if search_ids_10 else fit_ids_5[:3]
        # For find_fit-only queries, use fit_ids_5 for recall@5
        if method == "find_fit":
            all_ids_10 = fit_ids_5
            all_ids_5 = fit_ids_5
            all_ids_3 = fit_ids_5[:3]

        hit3 = _hit(all_ids_3, expected)
        hit5 = _hit(all_ids_5, expected)
        hit10 = _hit(all_ids_10, expected)

        results.append({
            "qi": qi + 1,
            "query": query_text,
            "method": method,
            "expected_ids": expected,
            "top3_ids": all_ids_3,
            "top5_ids": all_ids_5,
            "top10_ids": all_ids_10,
            "hit@3": hit3,
            "hit@5": hit5,
            "hit@10": hit10,
            "notes": notes,
        })

    n = len(results)
    recall3 = sum(r["hit@3"] for r in results) / n
    recall5 = sum(r["hit@5"] for r in results) / n
    recall10 = sum(r["hit@10"] for r in results) / n

    misses10 = [r for r in results if not r["hit@10"]]

    return {
        "n_queries": n,
        "recall@3": recall3,
        "recall@5": recall5,
        "recall@10": recall10,
        "results": results,
        "misses@10": misses10,
    }


def _write_report(eval_result: dict, out_dir: Path) -> Path:
    iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    out_path = out_dir / f"faithfulness_{iso}.md"

    r3 = eval_result["recall@3"]
    r5 = eval_result["recall@5"]
    r10 = eval_result["recall@10"]
    n = eval_result["n_queries"]
    misses = eval_result["misses@10"]

    lines = [
        "---",
        "kind: faithfulness_report",
        "slot: eval-harness-output",
        "project: mcp-eco-index",
        f"generated_at: {datetime.now(timezone.utc).isoformat()}",
        f"n_queries: {n}",
        f"recall@3: {r3:.4f}",
        f"recall@5: {r5:.4f}",
        f"recall@10: {r10:.4f}",
        f"misses@10: {len(misses)}",
        "judge: deterministic-recall (no LLM judge — pure recall@k)",
        "retrieval: hybrid alpha=0.40 beta=0.45 gamma=0.15",
        "corpus: 149 atoms × 20 dims (glassbox-os corpus only; cascade-ai pending P03b)",
        "expected_band: 0.85-0.96 (PB-14 empirical + prior KG work)",
        "---",
        "",
        "# eco-index Faithfulness Report",
        "",
        "## Summary",
        "",
        f"| Metric | Score | Target band |",
        f"|--------|-------|-------------|",
        f"| recall@3  | **{r3:.4f}** ({int(r3*n)}/{n}) | 0.85-0.96 |",
        f"| recall@5  | **{r5:.4f}** ({int(r5*n)}/{n}) | 0.85-0.96 |",
        f"| recall@10 | **{r10:.4f}** ({int(r10*n)}/{n}) | 0.85-0.96 |",
        "",
        f"{'✅ IN BAND' if r10 >= 0.85 else '⚠️ BELOW BAND'} at recall@10 = {r10:.4f}",
        "",
        "## Misses at @10",
        "",
    ]

    if not misses:
        lines.append("None — perfect recall@10.")
    else:
        for m in misses:
            lines += [
                f"**Q{m['qi']}:** {m['query']}",
                f"- Expected: {m['expected_ids']}",
                f"- Got top-10: {m['top10_ids'][:5]}...",
                f"- Notes: {m['notes']}",
                "",
            ]

    lines += [
        "## Per-question results",
        "",
        "| # | Query (truncated) | Method | @3 | @5 | @10 | Expected |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in eval_result["results"]:
        q_short = r["query"][:55] + "…" if len(r["query"]) > 55 else r["query"]
        h3 = "✅" if r["hit@3"] else "❌"
        h5 = "✅" if r["hit@5"] else "❌"
        h10 = "✅" if r["hit@10"] else "❌"
        exp = r["expected_ids"][0].split("::")[-1][:30]
        lines.append(f"| {r['qi']} | {q_short} | {r['method']} | {h3} | {h5} | {h10} | `{exp}` |")

    lines += [
        "",
        "## Retrieval design",
        "",
        "```",
        "score = 0.40·vector + 0.45·BM25 + 0.15·graph",
        "vector: cosine over L2-normalized named-attribute dim scores (149×20 NPZ)",
        "BM25:   rank_bm25 over display_name + description + source_path + item_id",
        "graph:  log-degree centrality from 137 declared edges, min-max normalized",
        "query→dim-vector: heuristic keyword scoring (mirrors cascade-ai heuristic_embedder.py)",
        "```",
        "",
        "## What this harness does NOT cover",
        "",
        "- LLM judge for semantic quality (deferred to post-P03b)",
        "- cascade-ai corpus (11 more MCP servers, P03b pending)",
        "- find_fit quality beyond recall (no relevance grading)",
        "- Latency measurements",
        "",
        "## Next steps on misses",
        "",
        "Each miss reveals a rubric gap in score.py:",
        "- Add named-atom override for the missed atom",
        "- OR strengthen text-pattern adjustment for query keywords",
        "- Re-run eval.py to confirm improvement",
        "",
    ]

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main() -> None:
    eco = EcoIndex()
    print("[eval.py] Loading corpus…")
    eco._ensure_loaded()
    print(f"[eval.py] Corpus: {len(eco._items)} atoms, {len(eco._dim_names)} dims, "
          f"{sum(len(v) for v in eco._edge_map.values())//2} edges")
    print(f"[eval.py] Running {len(QUERIES)} queries…\n")

    result = run_eval(eco)

    r3 = result["recall@3"]
    r5 = result["recall@5"]
    r10 = result["recall@10"]
    n = result["n_queries"]

    print(f"{'─'*50}")
    print(f"  recall@3  : {r3:.4f}  ({int(r3*n)}/{n})")
    print(f"  recall@5  : {r5:.4f}  ({int(r5*n)}/{n})")
    print(f"  recall@10 : {r10:.4f}  ({int(r10*n)}/{n})")
    band = "✅ IN BAND" if r10 >= 0.85 else "⚠️ BELOW BAND (target 0.85-0.96)"
    print(f"  {band}")
    print(f"{'─'*50}")

    misses = result["misses@10"]
    if misses:
        print(f"\nMisses @10 ({len(misses)}):")
        for m in misses:
            print(f"  Q{m['qi']:02d}: {m['query'][:60]}")
            print(f"       expected: {m['expected_ids']}")
            print(f"       got: {m['top10_ids'][:3]}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = _write_report(result, OUT_DIR)
    print(f"\n[eval.py] Report written → {report_path}")


if __name__ == "__main__":
    main()
