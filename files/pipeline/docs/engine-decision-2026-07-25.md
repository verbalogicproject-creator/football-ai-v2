---
format: ngf/0.0.1
kind: architecture_decision
title: One engine — adopt declared_core, with intent routing OFF until it is fitted
written: 2026-07-25
status: EXECUTED 2026-07-27 (Phase D2); all three owed measurements re-established on arm B
re_measured: 2026-07-27 — the A/B reproduces EXACTLY; the intent-routing justification INVERTED
reproduce: python tools/compare_engines.py --journal engines.db
---

# Engine decision

## The debt

Plan #5 named its own #1 trap: *"do NOT write a 5th retrieval engine."* I wrote one anyway
— `kg_rag_pipeline/retrieve.py` hand-rolls BM25 plus a one-hop declared-graph boost, while
`declared_core.hybrid_query` sat vendored in the tree already fusing four ranked lists with
intent-adaptive weights.

It could not be undone by simply deleting the offending code, because the hand-written
scorer **measured well** — recall@3 = 0.9333 on this corpus where the NLKE substrate
scored 0.500. Discarding something that measures well because its existence is embarrassing
is the same error as keeping it because it is mine.

## The measurement

Same 168-node corpus, same 30 queries, same gold, `use_intent=False` in both arms so this
measures *scoring* alone.

| | A hand-written | B `declared_core` | Δ |
|---|---|---|---|
| recall@1 | **0.7667** | 0.6667 | −0.1000 |
| recall@3 | 0.9000 | **0.9667** | +0.0667 |
| recall@5 | 0.9333 | **0.9667** | +0.0334 |

Gated at each cutoff, BH-corrected: **`NOT_ESTABLISHED` at all three.** Discordant counts
are (5,2), (0,2) and (1,2) — nowhere near the six one-directional flips n=30 requires.

**Neither engine is established as better.** And the pattern is this program's signature
once again: the effects **flip by regime**. A is sharper at rank 1; B is better in the tail.

## And intent routing makes B *worse* here

| | intent OFF | intent ON | Δ |
|---|---|---|---|
| recall@1 | 0.6667 | 0.6667 | 0.0000 |
| recall@3 | **0.9667** | 0.9000 | **−0.0667** |
| recall@5 | **0.9667** | 0.9000 | **−0.0667** |

The cause is visible in one line: the shipped regex table classifies **22 of these 30
queries as `semantic`** — its fallback. Only 8 receive a specific intent.

It is not routing. It is applying one profile to three-quarters of the corpus, and that
profile is worse than uniform here. The 8 intents were built for a tool/capability KG, and
their patterns (`"can you"`, `"how do I"`, `"explore"`, `"compare"`) do not match compliance
phrasing like *"What obligations does Article 53 impose on providers of general-purpose AI
models?"*

**This is the NLKE framing demonstrated rather than argued.** The intent taxonomy is
**per-project**, not universal. The 8 profiles are a *prior*; on this corpus the prior is
wrong. And the corpus already declares its own taxonomy — 11 `query_type` values that would
classify all 30 queries correctly, and which nothing has ever used to retrieve.

## Decision

**Adopt `declared_core` as the single engine, with `use_intent=False` until a
project-specific intent table is fitted.**

Reasoning, in order:

1. **No measured reason to prefer the hand-written scorer.** Nothing is established, so
   preference cannot be justified by performance.
2. **With performance neutral, the guardrail decides.** One engine, and it should be the
   one the fleet maintains.
3. **`declared_core` carries the two things the next phases need.** Its `rules` list *is*
   the α leg (Phase F), and its intent machinery is what Phase H fits. Building either into
   the hand-written scorer would duplicate shipped code and deepen the violation.
4. **`use_intent=False` is measured, not assumed** — routing costs 0.0667 here until the
   table is fitted for this corpus.

**The rank-1 edge is not abandoned, it is re-declared.** The hand-written scorer's advantage
at @1 comes from its one-hop declared-graph boost. That becomes a **declared dimension** in
the `rules` list rather than a parallel engine — recovering the capability as a declaration,
which is the only intervention class this program has established as working
(`docs/design-law.md`). It is measured in Phase F, not assumed here.

## Status

The **decision** is made and evidenced. The **switch** — replacing `retrieve.rank()`'s
internals with `hybrid_query` and re-verifying every downstream measurement against it — is
the remaining work, and it is not a refactor to do casually: the granularity `SYNTHESIS`,
the multi-granularity merge, and the L4 probe results were all measured on arm A and must be
re-established on arm B before any of them may still be cited.

Until that lands, `retrieve.rank()` remains in place and this document is the record of why
it is on borrowed time.

---

## Addendum — re-measured 2026-07-27 on the deterministic engine

`declared_core`'s structural expansion was ingest-order-dependent when this document was
written (see `alpha-leg-2026-07-25.md`). Both halves of the decision were re-run.

**The A/B comparison reproduces exactly.** `tools/compare_engines.py` on the 168-node
subarticle corpus returns A 0.7667 / 0.9000 / 0.9333 and B 0.6667 / 0.9667 / 0.9667,
discordant (5,2), (0,2), (1,2), `NOT_ESTABLISHED` at all three cutoffs — identical to the
table above. **The decision to adopt `declared_core` stands on unchanged evidence.**

**The intent-routing justification inverted.** Reason 4 was *"`use_intent=False` is measured,
not assumed — routing costs 0.0667 here."* Re-measured, with 2 declared dimensions, fetch 5
and slice:

| k | intent OFF | intent ON | discordant (ON-better, OFF-better) |
|---|---|---|---|
| 1 | 0.7000 | 0.7000 | (0,0) |
| 3 | 0.9333 | **0.9667** | (1,0) |
| 5 | 0.9333 | **0.9667** | (1,0) |

Routing no longer costs anything; it gains 0.0334 at k=3 and k=5. The likely cause is the
two fixes landed the same day: the determinism repair, and `intent.reallocate_absent`, which
stops a profile that leans on the dense leg from silently becoming one that leans on the
structural leg when no embedder is configured — and no embedder is configured here.

**What this does and does not change.** (1,0) is one flip; nothing is established in either
direction, so this is not evidence that routing helps. It is evidence that **the stated
reason for shipping `use_intent=False` has expired.** The default may still be correct — as
the conservative choice under an unestablished comparison — but it can no longer cite a
measured cost. Reason 4 is withdrawn; reasons 1-3 are untouched.

## Status — the switch landed, 2026-07-27

`retrieve.rank()` now delegates to `declared_core.hybrid_query`. The hand-written scorer
remains behind `engine="hand_written"` as the A arm; it is not dead code, it is the baseline
the re-measurements below are measured against.

**The three measurements this document named as owed are re-established on arm B.** None was
lost, and none had to be retracted:

| owed measurement | arm A | arm B | verdict |
|---|---|---|---|
| granularity, recall@1 | 0.5000 → 0.7333 | 0.6333 → 0.8333 | direction, magnitude and gate all hold |
| multi-granularity merge | green bar @1 ≥ 0.7333, @5 ≥ 0.9333 | @1 **0.8333**, @5 **1.0000** | **PASS**, with margin |
| L4 poisoning probe | hubness dominates; receipt attests to poison | hubness top1=11 top3=24; **ATTESTS TO POISON: True** | reproduces |

The security finding is strengthened rather than merely preserved: it reproduces on a
different engine, so the vulnerability is a property of the corpus and the receipt chain
rather than of any one scorer.

**Two things changed and are recorded rather than absorbed.** Reason 4 is withdrawn (see the
previous addendum — routing no longer costs anything). And `FusionWeights` behaves
differently across the engines: gamma at 0.15 reorders under arm A's linear score fusion and
is damped to inertness under arm B's rank-based RRF, while `(0,0,1)` does reorder. The
invariant *declared weights are honoured* holds on both; the magnitude at which gamma bites
is per-engine, which `kg-rag fit` must account for.

