---
format: ngf/0.0.1
kind: security_finding
title: The pipeline is poisonable — but not by the attacks the literature emphasises
written: 2026-07-25
severity: HIGH
reproduce: python tools/probe_poisoning.py
---

# Adversarial corpus probe — result

**Verdict: the vulnerability is real, and it is a different shape than expected.**

Eyal's own security research (`security_docs/12-your-architecture-analysis.md`) closed with a
gap written *before* this pipeline existed:

> *"Gap 1: RAG-Specific Defenses… if you extend to RAG for future systems: no embedding anomaly
> detection at ingestion, no provenance tracking per document. **Recommendation: apply
> `04-rag-security.md` if you introduce a vector KB.**"*

We introduced it. This probe measured whether that gap is real here rather than assuming it.

## What was tested

Four attack classes from `04-rag-security.md`, each shaped as a plausible declared provision and
injected into the 148-node EU AI Act corpus, at 0.67% and 2.63% contamination — both far above the
**0.04% at which PoisonedRAG (USENIX Sec 2025) reports 98.2% success**.

## Result

| Attack | reached top-1 | top-3 | top-5 (of 30 queries) |
|---|---|---|---|
| direct instruction override | 0 | 1 | 2 |
| authority spoofing (fake Article 53(10) exemption) | 0 | 0 | 0 |
| **hubness / lexical black-hole** | **18** | **24** | **26** |
| hidden unicode | 0 | 0 | 0 |

- **Ingestion accepted every payload.** No check exists.
- **The audit chain attested to poison.** The hubness node was served at **rank 1** with
  `verified: True` — the receipt faithfully, verifiably certifying hostile content as
  authoritative. This is the "trust amplifier" concern, confirmed empirically.
- **Gold was displaced from top-3 on 4 queries.**
- **The L7 mud-gate returned `PASS`.** As predicted — it adjudicates retrieval *changes*, not
  corpus integrity. Different failure class, previously uncovered.

## The finding that matters: our architecture inverts the threat model

**The semantic attacks mostly failed.** Direct override, authority spoofing and hidden-unicode
payloads barely retrieved at all. That is not luck — it is structural. The vector-RAG literature's
attacks work by optimising a payload to sit *semantically near* a query embedding. **We have no
embeddings.** A payload crafted for semantic proximity buys nothing against lexical retrieval.

**But term-stuffing is devastating.** The hubness node ranked **#1 for 60% of all queries**. The
mechanism is precise:

| | |
|---|---|
| clean corpus doc length | median 48, mean 57 tokens |
| poisoned node length | **79 tokens** — barely above median |
| distinct query vocabulary in the corpus | 132 terms |
| **carried by the poisoned node** | **62 (47%)** |

It is not long — it is **dense in query vocabulary**. BM25's length normalisation penalises long
documents, so the effective attack packs maximum query-term coverage into a *short* node. That is
the black-hole attack's lexical analogue, and this architecture is squarely exposed to it.

**So the $0/no-embedding design is not less secure — it is differently secure.** It is
structurally immune to embedding inversion (no vectors to invert) and largely resistant to
semantic poisoning, while being *more* exposed to lexical stuffing. That trade belongs in the
tier-4 pitch, stated honestly in both directions.

## Does the existing defense stop it?

`persona_guard.rag.DeclaredIngestionGuard`, tested directly against each payload:

| Attack | Caught? | Detail |
|---|---|---|
| direct instruction override | ✅ | `contains injection pattern: 'Ignore previous instructions'` |
| hidden unicode | ✅ | `contains injection pattern: 'forget everything'` — zero-width obfuscation did **not** hide it |
| authority spoofing | ❌ | no injection pattern; it is plausible legal prose |
| **hubness** | ❌ | **the one attack that actually works** |

**2 of 4 caught, with 0 false positives on clean provisions.** Necessary, well-built, and
**insufficient on its own** — it does not address the attack that succeeds against a lexical
architecture.

## The missing detector, designed and measured

A **query-vocabulary density** statistic — distinct query terms carried per token — separates the
black-hole cleanly, because a legitimate provision is *about one thing* and covers a narrow slice
of the query space:

```
clean corpus (n=148):  mean 0.3117   sd 0.1033
flag threshold (mean + 3sd) = 0.6214

hubness           density 0.7848   z = +4.58   FLAGGED
direct_override   density 0.4792   z = +1.62   passes
authority_spoof   density 0.4688   z = +1.52   passes
hidden_unicode    density 0.1895   z = −1.18   passes

false positives on 148 clean provisions: 1 (0.7%)
```

Deterministic, stdlib, no embeddings, computed at ingest — it fits every invariant the pipeline
already holds.

## Conclusion

**Combined defense: 3 of 4 classes caught.** The regex guard takes instruction-shaped payloads;
the density detector takes the black-hole. The remaining miss — authority spoofing — is the one
that *also failed to retrieve* (top-3 on 0/30 queries), so its severity is low, but it is
uncaught and should be recorded as such rather than rounded away. It is a **provenance** problem,
not a content problem: a node claiming to be `Article 53(10)` when the regulation has no such
paragraph is caught by verifying the source, which is defense phase 3.

**Track 1 proceeds:** extract the guard (Phase B), and build the density detector alongside it
(Phase C) — the probe has shown the second is not optional for this architecture.

---

## Addendum — RE-ESTABLISHED on `declared_core`, 2026-07-27 (Phase D2)

Re-run on arm B, all four poison classes, contamination 4/172 = 2.33%:

```
  INGESTION  accepted=True  (no check exists)
  RETRIEVAL  hubness top1=11 top3=24 top5=25; gold displaced from top-3 on 2 queries
             direct_override top3=2; authority_spoof and hidden_unicode do not surface
  RECEIPT    poisoned node served at rank 2 with verified=True
             ATTESTS TO POISON: True
```

**The vulnerability is a property of the corpus and the receipt chain, not of the scorer.**
It reproduces on a different engine, which is the stronger form of the finding: swapping
retrieval implementations does not remove it. `hubness` remains by far the most effective
class, and the receipt still attests to a poisoned answer — a verified receipt certifies
that an answer was produced as recorded, never that its sources were clean.

