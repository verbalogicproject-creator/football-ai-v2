---
format: ngf/0.0.1
kind: design_law
title: The declaration law — what actually improves retrieval, and what never does
written: 2026-07-25
status: one established instance; two more interventions queued to test it
---

# The design law

> **Retrieval improves when you give the system information it did not have.
> It does not improve when you rearrange information it already had.**

Everything measured in this program obeys it.

| Intervention | Adds information? | Result |
|---|---|---|
| sub-article granularity | **yes** — where provisions begin and end | **+0.3000 recall@1, `SYNTHESIS`** |
| annex lettered criteria | **yes** — 20 units that did not exist as units | contributed to the above |
| citation tokens | **yes** — that `53(1)(a)` ≠ `53(1)(b)` | +0.0333 recall@1 |
| RRF vs weighted-average | no — same signals, new arithmetic | flat |
| PageRank | no — derived from edges already present | flat |
| bidirectional edges | no — the reverse of edges already declared | flat |
| broaden-k | no | flat |
| global α/β/γ retune ×2 | no | flat |
| query expansion | no — restates the query in existing vocabulary | flat |
| wider synthesis | no | flat |

**Eight "no"s, zero detectable effects. Three "yes"es, the program's only established win.**

That is not a coincidence, it is a mechanism: **a re-weighting can only reorder evidence the
declaration already made available. It cannot conjure a distinction the corpus never encoded.**
When 10 of 13 rank-1 errors are *declared neighbours* — documents about the same subject, sharing
vocabulary by construction and explicitly linked by the graph term — no weighting of lexical
against structural can separate them. The information required to tell them apart was never
present.

## The law also explains the apparent exception

Intent-adaptive weighting took the same three signals from **88.5% → 100% Recall@10**
(`INTENT-ADAPTIVE-WEIGHTING.md`). That looks like a scoring change beating the law.

It is not. Those profiles condition on a **declared property of the query**. That is not
re-weighting — it is *declaring the query's type and then using it*. Same move, applied on the
query side instead of the corpus side.

So every large win in this program is one move in four places:

| Declaration | What it adds |
|---|---|
| **granularity** | where the units are |
| **edges** | how units relate |
| **dimensions (α)** | what each unit is *about* |
| **intent / query_type** | what kind of question is being asked |

**The fusion machinery is the beneficiary, never the source.**

## What the law does *not* say

**It does not say "declare more."** Granularity won because this corpus was structurally
under-declared — 12 nodes for a regulation containing 168 provisions. That is a large information
deficit. A corpus already declared at the right granularity gains nothing from re-splitting, and
Annex XIII gained nothing from the section-plus-item rule because its structure is lettered.

The operative rule is narrower and harder:

> **Find where the declaration is missing information the task actually needs.**

That is a diagnosis, not a reflex. It is why the failure analysis mattered more than any tuning
run: *"10 of 13 rank-1 errors are declared neighbours"* named precisely which information was
absent, and pointed at granularity before a single line was written.

**It does not say scoring is worthless.** The ceiling analysis showed 11 of 13 rank-1 errors were
reachable by better ranking — that headroom is real. What is established is that *fusion
re-weighting* cannot reach it. A discriminator that carries new information (declared dimensions)
can, which is exactly why α is the next lever and not a ninth weight experiment.

## Honest status

**One established instance.** The pattern is mechanically explained and strongly suggested, but
*"declaration changes always clear the bar"* is itself a claim that is **not established**, and
asserting it would violate the discipline this program runs on. Two more declaration interventions
are queued — the α leg and multi-granularity. If they clear, this is a law. If one does not, the
boundary it reveals is worth more than the confirmation would have been.

## Why this is the commercial argument

Declaration changes produce effects **large enough to prove at a sample size a client engagement
can afford**. Scoring tweaks produce effects so small that establishing them needs query sets in
the hundreds — which no discovery phase will fund.

That is why the deliverable is **declaration-engineering hours**, not tuning hours: not as
positioning, but because it is the only intervention class whose value can be *demonstrated* to
the client with a receipt they can re-execute.
