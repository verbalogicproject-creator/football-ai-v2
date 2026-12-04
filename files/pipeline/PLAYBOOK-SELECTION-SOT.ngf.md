---
id: playbook-selection-sot
kind: council_brief / combination_context_map / upgrade_gate_proof_run
format: ngf/0.0.1
audience:
  - scientifix-council:council-steelman
  - scientifix-council:council-adversarial
  - scientifix-council:council-red-team
  - Eyal Nof
owner_area: sag-nlke-hybrid-rag-framework / kg-rag-pipeline / L7-mud-gate
title: "Playbook Selection SOT — which playbook COMBINATIONS, in which CONTEXTS, are synthesis (upgrade) vs mud (downgrade) for the kg-rag pipeline"
written: 2026-07-25
written_by:
  - Claude (Opus 4.8), coordinator, on Eyal Nof's direction
status: council-input — ONE pass per lens (steelman · adversarial · red-team); 3 runs total
last_verified: 2026-07-25
---

# Playbook Selection SOT — the council brief

**You are one of three lenses** (steelman · adversarial · red-team) evaluating **9 knowledge
playbooks** for admission into a *proven, measured* retrieval pipeline. Read this whole brief,
read the playbook files it points to (and web-search where a claim is checkable), then return
your rulings in the **§6 output contract**. You get **one pass** — be exhaustive.

This is not an include/exclude list. It is a **combination × context map**. Your unit of
analysis is *"which COMBINATION of playbooks, for which query CONTEXT, synthesizes (upgrades)
vs muds (downgrades)."* A playbook can live in several good combinations; some help only
standalone; some only downgrade; sometimes MORE playbooks is correct, sometimes fewer.

---

## §0 — The two laws (why this brief is shaped as it is)

This whole exercise is also the **first proof-run of an upgrade-admission gate** (the pipeline's
prospective L7). The gate exists because a naive "does this look compatible?" check is not enough.
Two laws govern every ruling you make:

1. **MEASURE, don't assert.** A combination is *synthesis* only if it **measurably** raises
   held-out recall with no regression. Semantic plausibility ("these ideas are compatible") is a
   cheap pre-filter, NOT a verdict. The coordinator will fold every surviving candidate into the
   real engine and measure it. Your job is to propose and reason; measurement decides.
2. **Mud is context-relative, not context-free.** Never rule `is_mud(combination)`. Rule
   `is_mud(combination | context)`. The SAME combination can be green for context X and brown for
   context Y. The SAME playbook can be clean in one combination and mud in another. "Less is more"
   is the **null hypothesis**, not the conclusion — if a 4-playbook combo beats a 2-playbook combo
   for some context, more wins there.

---

## §1 — The color / mud model + the mixing-profile taxonomy

**Color model (the arbiter's language):** Blue + Yellow = **Green** (real synthesis → upgrade).
Blue + not-Yellow = **Brown mud** (averaging → downgrade). Two clean signals beat seven muddy ones.

**Classify each playbook by its mixing profile** (discovered, not assumed):
- **PURE-MUD** — downgrades in every config/context → exclude entirely.
- **STANDALONE-ONLY** — lifts alone, muds in *any* combination → include solo, flag "do not mix."
- **COMBINATORIAL** — lifts only in specific combinations, and the right combination is
  context-dependent: `{A,B}` wins for X, `{A,C}` wins for Y. May appear in multiple good combos.
- **UNIVERSAL** — lifts across most configs/contexts → safe core.

---

## §2 — The proven substrate (what any playbook must BEAT)

The pipeline already exists, measured, through a single unified engine (`declared_core` BM25 +
`kg_toolkit` graph, no dense/neural embeddings). On a real 150-atom / 140-edge knowledge-graph
corpus (the glassbox-os "eco-index") with gold-labeled queries:

- **Retrieval blend (proven):** `score = α·(declared named-dimension cosine) + β·(BM25) + γ·(graph degree)`,
  α/β/γ = 0.40/0.45/0.15. This IS playbook #8's formula, already reproduced through the engine.
- **α = declared "semantic dimensions"** (Claude-analyzed, named, $0 — NOT neural embeddings).
  β = `declared_core.bm25_search`. γ = edge-degree centrality. Dense/neural = **DEFERRED** (structure
  carried recall; the hybrid playbook's own law says weak embeddings force α→0.20, i.e. dense earns
  little here).
- **Eval-set recall@3/5/10 = 0.867 / 0.967 / 1.000.**
- **HELD-OUT recall@10 = 0.895** (19 fresh paraphrastic queries; the *trustworthy* number).
- Two structural signals proven already: **type-match** (declared type-cue → kind bonus) and
  **parent-boost** (child→parent aggregation propagation).

**The bar:** a playbook (or combination) is an upgrade only if it raises **held-out ~0.895** for
some context with **no regression** on others. Beating the eval-set 1.000 is meaningless (ceiling);
held-out is the target.

---

## §3 — Measured ground truth (the calibration of "synthesis vs mud")

This is not theory — we already have two measured outcomes that DEFINE the two colors:

| signal added to base | eval-set r@10 | HELD-OUT r@10 | verdict |
|---|---|---|---|
| **type-match** | 1.000 | 0.895 (＋r@3, no regression) | **SYNTHESIS (green) — generalizes** |
| **parent-boost** | 0.967 | **0.842** (regressed) | **MUD (brown) — overfit, degrades held-out** |

`parent-boost` looked perfectly compatible semantically (the live `detect_mud` called it "clean")
yet **measured worse** on held-out. That is the whole reason law #1 exists. Any playbook whose
value is only "semantically plausible" is guilty until measured. And note `parent-boost` may still
be green for a *specific* context (aggregator/parent queries) even though it's brown overall — that
is law #2. Hold both.

---

## §4 — The contexts (combinations are evaluated PER context)

Grounded in the eco-index query behavior we measured + `declared_core`'s intent-routing (which
already assigns different fusion weights per query intent — the *home* where a per-context
combination lands). Evaluate each combination against each context:

- **C1 — exact-entity lookup:** user names a specific atom ("the eco-index MCP server"). BM25 +
  type-match dominate.
- **C2 — capability / paraphrase:** user describes a need in their own words ("a cheap fallback
  worker for throwaway jobs"). BM25 fails (low overlap); the declared α semantic-dimension signal
  is the lever. **This is where held-out misses concentrate — the hardest, highest-value context.**
- **C3 — aggregator / bundle:** user wants a plugin/suite ("plugin that does X"). Aggregation-aware
  retrieval (parent-boost's target — green here even if brown elsewhere?).
- **C4 — multi-hop / relational:** "what composes on X", "what depends on Y". Graph traversal /
  reasoning / path indexing live here.
- **C5 — type-disambiguation:** query implies a kind ("MCP server for…"). type-match's home.

---

## §5 — The 9 playbooks (distilled · colored · code-grounded · the question)

Full files: `/storage/emulated/0/Download/playbooks/KNOWLEDGE-*.pb`. Read them. My distillations
and code-ground notes are a starting point to challenge, not gospel.

**P8 · `rag-retrieval-query-hybrid-methodology.pb`** (210 ln) — the α·β·γ hybrid formula
(48%→95.6%). Law: *embedding quality determines optimal weights*.
- Color: the base blend itself. Code-ground: **already reproduced** in the substrate (§2).
- Q: this is the UNIVERSAL core (already IN). Does its *adaptive-weights* variant (0.20/0.65/0.15
  for weak embeddings) define a per-context weight policy we should adopt? For which contexts?

**P9 · `semantic-embeddings.pb`** (1264 ln) — *"Claude analyzes → 56D semantic dimensions → $0"*,
88% recall. **NOT neural embeddings — this is the declared-dimension α signal.**
- Color: the α signal's methodology. Code-ground: our α uses 20 declared dims; this describes 56D.
- Q: does expanding/curating the declared dimension set (20→more, or better-chosen) raise **C2**
  (paraphrase) recall — the context where α is the lever? Or is more dims mud (dilution)?

**P1 · `advanced-graph-reasoning.pb`** (759 ln) — *structure-based reasoning outperforms
embedding-only*; multi-hop patterns; VALIDATED Phase 2-3.
- Color: multi-hop graph reasoning. Code-ground: we have one-hop structural expansion + kg_toolkit
  traversal; multi-hop reasoning is NOT wired into retrieval.
- Q: does multi-hop help **C4** (relational)? Is it mud for C1/C2 (adds noise to simple lookups)?
  → prime COMBINATORIAL / context-specific candidate.

**P2 · `advanced-rag-fusion.pb`** (1587 ln, biggest) — *Advanced RAG with Graph Fusion*; context
recall 45%→78%, 3× error reduction; carries eval metrics.
- Color: fusion methodology. Code-ground: overlaps `declared_core` RRF/weighted fusion. We MEASURED
  RRF underperforming linear α·β·γ here (0.833 vs 0.933).
- Q: does its fusion approach beat our linear blend, or does pushing RRF-style fusion RE-INTRODUCE
  the mud we already measured? Contested — could be synthesis (better fusion) or mud (worse fusion).

**P3 · `bidirectional-path-indexing.pb`** (1108 ln) — forward+reverse path indexing for **impact
analysis & dependency tracking**.
- Color: dependency/impact traversal. Code-ground: kg_toolkit has ancestors/descendants/shortest_path.
- Q: is this even a RECALL play, or a different use-case (impact analysis)? Possible STANDALONE-ONLY
  (useful for C4-relational, mud/irrelevant for C1/C2). Or PURE-MUD for the recall objective.

**P5 · `graph-engineering.pb`** (1423 ln) — KG construction: doc→entity extraction→relationship
mapping→schema validation.
- Color: the on-ramp / KG-construction layer (L2), NOT the fusion/retrieval layer. Code-ground:
  partly covered by `kg_toolkit.extract` + declared schema.
- Q: does better edge/entity declaration raise recall via the γ/structural signal — OR is it
  out-of-scope for THIS layer (a Phase-2 on-ramp concern, not a retrieval-fusion playbook)?

**P6 · `graph-traversal.pb`** (458 ln) — *traversal through nodes IS how AI perceives*; navigation.
- Color: traversal-as-perception. Code-ground: overlaps kg_toolkit traversal + P7 below.
- Q: distinct from P1 (reasoning) and P7 (perception)? Or redundant (compound mud if all three in)?

**P7 · `perception-enhancement.pb`** (301 ln) — *AI perceives knowledge through movement, not
static access*.
- Color: perception-as-ingest. Code-ground: perception-as-ingest was explicitly OUT-OF-SCOPE (v0.2).
- Q: DEFER/Track-B, or does a "movement" retrieval mode help C4? Watch for compound mud with P1/P6.

**P4 · `embedding-systems.pb`** (746 ln) — build/train/deploy **custom NEURAL embeddings** (InfoNCE
contrastive). *"KG structure IS the training curriculum."*
- Color: dense/neural embeddings. Code-ground: dense is DEFERRED; the hybrid playbook's own weak-
  embedding law argues dense earns little on this structural corpus.
- Q: PURE-MUD for v1 (contradicts the dense-deferred, $0 thesis) — or a real C2 lever that would
  earn its α weight? The burden is high: it must beat the $0 declared-dimension α it would replace.

---

## §6 — Output contract (what your lens returns — ONE pass, all 9)

Return a structured ruling. For **each** of P1–P9:
- `mixing_profile`: PURE-MUD | STANDALONE-ONLY | COMBINATORIAL | UNIVERSAL (+ confidence).
- `per_context`: for each of C1–C5, does this playbook (alone) help / hurt / neutral, and *why*.
- `proposed_combinations`: concrete combos you'd TEST, each tagged with the context it targets and
  the mechanism you expect (e.g. `{P8,P9} for C2 — richer declared dims lift paraphrase recall`).
- `mud_warnings`: cross-playbook COMPOUND mud (combos that individually look fine but average out —
  e.g. P4+P9 both claiming the α slot; P1+P6+P7 all "perception" redundancy).
- `verdict + reasoning`: your lens's honest call, grounded in the .pb evidence + any web-check.

**Lens focus:**
- **STEELMAN:** the strongest, most coherent case FOR each playbook and its best combinations — the
  upgrade that takes kg-rag to the next level. Improve on how the playbook states itself.
- **ADVERSARIAL:** the strongest case AGAINST — where each is redundant with the proven substrate,
  where a combination is mud, which claims fail under scrutiny.
- **RED-TEAM:** failure modes if included — where it degrades held-out recall, compound mud, context
  collisions (a combo good for X that silently poisons C2), the `parent-boost` failure repeated.

**Discipline:** ground every claim in the .pb file or a web source. Distinguish
*measured/validated* claims from *asserted* ones. Flag anything you cannot verify. Do not assume
"less is more" — argue combinations honestly and let the coordinator's measurement decide.

---

## §7 — How the coordinator uses your output (so you know the stakes)

1. Merge the 3 lenses → candidate `(combination, context)` set.
2. Semantic pre-filter via live `detect_mud` (cheap; catches obvious incompatibility).
3. **Measured fold-in:** each survivor is wired into `declared_engine` and run against the held-out
   harness; recall Δ per context = the decision. Green = measured lift, no regression. Brown =
   measured degrade. Receipted via `sqlite3-sag` (auditable, tamper-evident).
4. Output = the combination×context map + each playbook's earned mixing-profile + the L7 gate's
   own hit-rate (did your predictions match measurement?).

Your reasoning is the hypothesis. Measurement is the judge. Be bold in proposing, ruthless in
warning — the coordinator will not ship an unmeasured "green."
