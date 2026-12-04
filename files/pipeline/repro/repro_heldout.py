"""Held-out validation — does the FROZEN mechanism generalize to fresh queries?

Protocol (integrity test):
  1. 19 NEW queries, authored as paraphrastic USER INTENT (not echoing atom
     descriptions), targeting mostly atoms the original 30 did NOT use as gold.
  2. The mechanism is FROZEN — imported verbatim from repro_alpha_beta_gamma.py
     (same α·β·γ weights, same narrow type-cue table, same gated parent-boost).
     NO re-tuning is permitted after seeing these results.
  3. Run once. Report recall@{3,5,10}. Whatever it says, it stands.

If recall holds high here, the eval-set 100% was real generalization, not fitting.
"""
from __future__ import annotations

from repro_alpha_beta_gamma import load_corpus, run

# gold = any ONE expected_id in top-k counts as a hit (same rule as the ref eval).
HELDOUT = [
    # --- claude_agent (no "agent" cue — tests base α·β·γ) ---
    {"q": "which reviewer looks at architecture and design decisions in a proposal",
     "expected_ids": ["claude_agent::the-council__council-architect"]},
    {"q": "the panel member who evaluates knowledge-graph and retrieval design",
     "expected_ids": ["claude_agent::the-council__council-knowledge-engineer"]},
    {"q": "get a quick critical review of a planning document before executing it",
     "expected_ids": ["claude_agent::cascade__cascade-plan-reviewer"]},
    {"q": "a cheap fallback worker for small throwaway jobs when nothing specialized fits",
     "expected_ids": ["claude_agent::haiku-toolkit__haiku-general-assistant"]},
    # --- claude_command (no "command" cue) ---
    {"q": "prepare changelog and doc updates from what changed in recent commits",
     "expected_ids": ["claude_command::sync-toolkit__sync-docs"]},
    {"q": "refresh the searchable doc index after files change, skipping unchanged ones",
     "expected_ids": ["claude_command::sync-toolkit__sync-rag"]},
    {"q": "map out the structure of my codebase into a browsable report",
     "expected_ids": ["claude_command::inventory__inventory"]},
    {"q": "start the multi-persona advisory review of an idea",
     "expected_ids": ["claude_command::the-council__council", "plugin::the-council"]},
    # --- claude_skill (no "skill" cue) ---
    {"q": "visualize which model ran each step and the cost per branch",
     "expected_ids": ["claude_skill::cascade__cascade-trace"]},
    {"q": "decide which model is right for a job before handing it off",
     "expected_ids": ["claude_skill::cascade__task-router"]},
    {"q": "check that the cascade scripts still behave correctly against fixtures",
     "expected_ids": ["claude_skill::cascade__cascade-smoke-test"]},
    # --- code_repo ---
    {"q": "talk to my documents with a local speech-driven retrieval system",
     "expected_ids": ["code_repo::voice-graph-rag"]},
    {"q": "the foundational self-describing node format the whole architecture builds on",
     "expected_ids": ["code_repo::ngf-kernel"]},
    {"q": "a browser-based studio for building AI knowledge graphs with a react frontend",
     "expected_ids": ["code_repo::atlas-gemini"]},
    # --- component_registry (natural "plugin" cue — a real user says this) ---
    {"q": "the plugin bundle for keeping docs and code in sync",
     "expected_ids": ["plugin::sync-toolkit"]},
    {"q": "plugin that routes coding tasks to Gemini models cheaply",
     "expected_ids": ["plugin::nlke-gemini"]},
    {"q": "plugin for building knowledge-graph RAG agents from the command line",
     "expected_ids": ["plugin::kg-rag-toolkit"]},
    # --- mcp_server (natural "MCP server" cue) ---
    {"q": "an MCP server that lets Claude see the live state of a browser preview",
     "expected_ids": ["mcp_server::preview-bridge"]},
    {"q": "the MCP server that catalogs all my plugins and tools so they can be searched",
     "expected_ids": ["mcp_server::eco-index"]},
]


def main():
    items, edges = load_corpus()
    ids = {it["item_id"] for it in items}
    # guard: every gold id must be a real atom (catch typos before trusting recall)
    bad = [g for q in HELDOUT for g in q["expected_ids"] if g not in ids]
    if bad:
        raise SystemExit(f"gold ids not in corpus (fix before trusting): {bad}")
    print(f"held-out: {len(HELDOUT)} fresh queries | corpus {len(items)} atoms\n")

    for tag, kw in (("α·β·γ base (frozen)", dict(type_match=False, parent_boost=False)),
                    ("FROZEN full mechanism (type-match + parent-boost)",
                     dict(type_match=True, parent_boost=True))):
        recall, misses, _ = run(items, edges, HELDOUT, **kw)
        print(f"── {tag}")
        for k in (3, 5, 10):
            print(f"   recall@{k:<2} = {recall[f'recall@{k}']:.3f}")
        print(f"   misses@10: {len(misses)}")
        for m in misses:
            print(f"      • {m['q'][:56]!r} → want {m['expected']}, got {m['top5'][:3]}")
        print()


if __name__ == "__main__":
    main()
