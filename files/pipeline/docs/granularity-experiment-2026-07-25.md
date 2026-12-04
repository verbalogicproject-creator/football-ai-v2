---
format: ngf/0.0.1
kind: retrieval_experiment
title: Granularity beats fusion — the first large effect measured in this program
written: 2026-07-25
reproduce: python tools/split_eurlex.py --corpus <eurlex-dir> --out fixtures/eu-ai-act-subarticle && python tools/compare_granularity.py --journal granularity.db
---

# Granularity beats fusion

## The question this answers

Six single-variable interventions on the fusion layer — query expansion, wider synthesis,
broader k, bidirectional edges, PageRank, alternative α/β/γ weights — produced **zero
detectable effects** on a 30-query EU AI Act holdout. The tempting reading is "these
techniques don't work." The correct reading is narrower and more useful: at n=30, with
measured judge drift of ±0.05, that experiment could not detect anything below roughly
±0.15 — *and* the failure analysis showed why the fusion layer was the wrong place to look.

**10 of 13 rank-1 errors were a declared *neighbour* of the correct node.** `article-56`
returned when `article-53` was wanted; `annex-xi` for `annex-xii`; `article-73` for
`article-55`. Those documents are about the same subject by construction — BM25 shares
their vocabulary and the graph term explicitly connects them. Neither signal separates
them, so no re-weighting of the two can. The system was finding the right *region* and
losing the right *node*.

That is a granularity problem, not a ranking problem.

## The ceiling, measured first

Before building anything, we measured how much was actually available:

| | |
|---|---|
| current recall@1 | 0.5667 |
| perfect reranking over top-3 | **0.9333** |
| headroom | **+0.3667 — eleven queries** |
| unreachable by any reranker over top-5 | 2 (`q09`, `q10`) |

So: 11 queries winnable by better discrimination, 2 needing something else entirely.

## The experiment

One variable — how finely the same regulation is declared as retrievable nodes.

| Arm | Nodes | Note |
|---|---|---|
| A | 12 | one per article (the Sprint-0 corpus) |
| B | **148** | one per provision — Article 53(1)(a), Article 3(63), Annex XI §1 |

Identical source text, queries, gold and scorer. **Both arms ran lexical-only (γ=0)** so
declared edges could not contribute to either side. Mixing edges in would have repeated
exactly the confound that made Sprint 0's headline unattributable — it changed fusion mode
*and* edge count at once.

Gold stayed at **article** level in both arms, so the measured question is identical: *did a
node belonging to the correct article appear in the top k?* Arm B answers it under a
substantially harder constraint — top-3 is 25% of a 12-node corpus but **2% of a 148-node
corpus**.

## Result

| | A (12 nodes) | B (148 nodes) | Δ |
|---|---|---|---|
| **recall@1** | 0.5000 | **0.7333** | **+0.2333** |
| recall@3 | 0.8000 | 0.8667 | +0.0667 |
| recall@5 | 0.9333 | 0.9000 | −0.0333 |
| recall@10 | 1.0000 | 0.9667 | −0.0333 |

**Rank-1 fixed: 8. Rank-1 broken: 1.** Discordant ratio 8:1 — by a wide margin the
strongest signal this program has produced.

**Gate verdict: NOT_ESTABLISHED — but only just.** p = 0.0391, which *clears* α=0.05
uncorrected; Benjamini-Hochberg across the three cutoffs requires ≤ 0.0167 and it misses.
Honest status: the strongest evidence we have, still not certified.

**And it beats the best previous configuration outright.** Article-level *with* declared
edges reached recall@1 = 0.5667. Sub-article granularity **with no edges at all** reaches
0.7333 — **+0.1666 over the previous best**, from declaration alone.

### What n would settle it

| n | discordant | p | uncorrected | BH-corrected |
|---|---|---|---|---|
| 30 | (1, 8) | 0.0391 | pass | **fail** |
| **45** | (2, 12) | 0.0129 | pass | **PASS** |
| 60 | (2, 16) | 0.0013 | pass | PASS |

**n=45 settles it** — fewer than the n≥60 the fusion effect needs, because this effect is
much stronger. That makes expanding the holdout the highest-value next task, and it now has
a specific, justified target.

## What it did *not* fix — the honest half

**The two hard queries remain unreachable.** `q09` (Article 28 downstream deployer) and
`q10` (Article 3 definition of GPAI) still miss at top-5. Granularity solved the
co-topical-neighbour problem; it did nothing for these, which fail differently.

`q10` is the instructive one, and it shows the **cost** of fine granularity. Splitting
Article 3 into 68 definition nodes should have made "how does Article 3 define
general-purpose AI model?" trivial. It didn't: the phrase *"general-purpose AI model"*
appears across most of the 148 nodes, so a short, correct definition node has no lexical
advantage over 147 competitors that merely mention the term. **Fine granularity trades one
discrimination problem for another** — fewer co-topical neighbours, more near-identical
short nodes competing on a common phrase.

That is precisely the gap the **α leg** exists to fill, and it is currently unused: 15
dimensions are declared for this corpus in
`domains/compliance-eu-ai-act-53/dimensions.json` (authored 2026-07-02) and **no harness
has ever wired them into retrieval**. Our own scorer defines `ALPHA = 0.40` and never
applies it. Forty percent of the declared blend is dead weight, on the exact failure mode
that remains.

**The one "break" is probably a gold-set artefact, not a regression.** `q14` ("what is the
FLOPs threshold for high-impact capabilities?") now returns `Article 3(65)` and
`Article 3(64)` — the definitions of *systemic risk* and *high-impact capabilities* — ahead
of `Article 51`. The authored gold names only `article-51` / `annex-xiii`. A regulatory
expert would plausibly accept the Article 3 definitions as responsive. Counted as a loss
here because the gold says so; flagged because the gold is a **declaration**, and this is
what it looks like when a declaration is too narrow.

**The tail gets slightly worse** (−0.033 at @5 and @10). Expected: with 148 nodes, top-5
covers 3.4% of the corpus versus 42%, so there is far less room to catch the answer by
breadth. Finer granularity is sharper at the top and blunter in the tail — the same shape
RRF showed.

## What this changes

1. **Stop tuning fusion.** Six attempts, no detectable effect, and now a mechanical
   explanation for why: fusion cannot separate documents that share vocabulary by
   construction.
2. **Granularity is a declaration.** No model, no embedding, no new signal — the splitting
   rules are written out in `tools/split_eurlex.py` so a lawyer can check them. This is the
   declaration-over-inference thesis producing the largest measured win in the program.
3. **Optimise on retrieval, gate on faithfulness.** This entire experiment ran offline, with
   no API calls, and reproduces byte-identically. Judge drift is ±0.05; retrieval recall has
   none. Every future experiment should be measured here first.
4. **The α leg is the next lever**, and the remaining failures name it specifically.

## Reproduce

```bash
python tools/split_eurlex.py --corpus ~/revenue/rag/sprint-0/corpus/en \
                             --out fixtures/eu-ai-act-subarticle
python tools/compare_granularity.py --journal granularity.db
```

Deterministic, offline, no API key. Verdicts receipted under `sag.mud`; chain verifies.

---

## Addendum — RE-ESTABLISHED on `declared_core`, 2026-07-27 (Phase D2)

Every number above was measured on the hand-written scorer (arm A). Phase D2 made
`declared_core` the default engine, and `docs/engine-decision-2026-07-25.md` requires this
result to be re-established on arm B before it may still be cited. Re-run:

| | arm A (documented) | arm B (`declared_core`) |
|---|---|---|
| recall@1, article → sub-article | 0.5000 → 0.7333 | **0.6333 → 0.8333** |
| delta @1 | +0.2333 | **+0.2000** |
| gate @1 | NOT_ESTABLISHED | NOT_ESTABLISHED, discordant (1,7), p = 0.0703 |

**Direction, magnitude and verdict all hold.** Both baselines are higher on arm B, and the
gain from finer granularity survives the engine change nearly unchanged — 7 queries fixed
at rank 1, 1 broken. The claim may continue to be cited, now on either engine.

