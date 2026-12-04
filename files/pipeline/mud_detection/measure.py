"""Layer 5 — measurement. The ablation fold-in, reported PER CONTEXT.

Mud is context-relative: the same combination can help exact-entity lookups and hurt
paraphrase queries. An aggregate delta averages those together and can report "no
change" while a whole class of queries silently degrades — so every delta here is
computed per context, and a regression in ANY context is surfaced rather than netted out.

This module is a pure function of rankings + gold + context tags. It never runs the
retrieval pipeline itself, which is what keeps the gate engine-agnostic: anything that
can emit rankings can be gated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from .signals import Contexts, Gold, Rankings, hits
from .stats import DeltaResult, paired_bootstrap_delta, benjamini_hochberg


@dataclass(frozen=True)
class ContextDelta:
    """The measured change for one context slice."""

    context: str
    n: int
    base_rate: float
    candidate_rate: float
    delta: DeltaResult

    @property
    def regressed(self) -> bool:
        """A drop the evidence actually supports (established, negative)."""
        return self.delta.delta < 0 and self.delta.established

    @property
    def improved(self) -> bool:
        """A gain the evidence actually supports (established, positive).

        The exact mirror of ``regressed``. Both must exist, or the gate becomes asymmetric:
        able to convict on evidence it refuses to acquit on.
        """
        return self.delta.delta > 0 and self.delta.established

    def as_dict(self) -> dict[str, object]:
        return {
            "context": self.context,
            "n": self.n,
            "base_rate": f"{self.base_rate:.6f}",
            "candidate_rate": f"{self.candidate_rate:.6f}",
            "delta": self.delta.as_dict(),
            "regressed": self.regressed,
        }


@dataclass(frozen=True)
class MeasureReport:
    """Layer 5 outcome across every context plus the pooled ALL slice."""

    overall: ContextDelta
    per_context: list[ContextDelta] = field(default_factory=list)
    survived_correction: dict[str, bool] = field(default_factory=dict)

    @property
    def any_regression(self) -> bool:
        return any(c.regressed for c in self.per_context) or self.overall.regressed

    @property
    def improved_contexts(self) -> list[str]:
        return [c.context for c in self.per_context if c.delta.delta > 0 and c.delta.established]

    def as_dict(self) -> dict[str, object]:
        return {
            "overall": self.overall.as_dict(),
            "per_context": [c.as_dict() for c in self.per_context],
            "survived_correction": dict(self.survived_correction),
            "any_regression": self.any_regression,
            "improved_contexts": list(self.improved_contexts),
        }


def _slice(qids: Sequence[str], h: dict[str, bool]) -> list[bool]:
    return [h[q] for q in qids]


def measure(
    candidate: Rankings,
    base: Rankings,
    gold: Gold,
    *,
    contexts: Contexts | None = None,
    k: int = 10,
    seed: int = 0,
    iterations: int = 10_000,
    alpha: float = 0.05,
) -> MeasureReport:
    """Compare candidate vs base per context, paired and corrected for multiplicity.

    Testing several contexts against one query set is exactly the multiple-comparison
    trap, so per-context p-values are additionally passed through Benjamini-Hochberg;
    ``survived_correction`` records which contexts still stand after that correction.
    """
    shared = sorted(set(candidate) & set(base) & set(gold))
    if not shared:
        raise ValueError("candidate, base and gold share no query ids")

    hb = hits({q: base[q] for q in shared}, gold, k=k)
    hc = hits({q: candidate[q] for q in shared}, gold, k=k)

    def build(label: str, qids: Sequence[str]) -> ContextDelta:
        b, c = _slice(qids, hb), _slice(qids, hc)
        d = paired_bootstrap_delta(b, c, seed=seed, iterations=iterations, alpha=alpha)
        rate = lambda v: (sum(1 for x in v if x) / len(v)) if v else 0.0  # noqa: E731
        return ContextDelta(label, len(qids), rate(b), rate(c), d)

    overall = build("ALL", shared)

    per: list[ContextDelta] = []
    if contexts:
        tags = sorted({t for q in shared for t in contexts.get(q, ())})
        for tag in tags:
            qids = [q for q in shared if tag in contexts.get(q, ())]
            if len(qids) >= 2:  # a 1-query "context" cannot support any inference
                per.append(build(tag, qids))

    survived: dict[str, bool] = {}
    if per:
        keep = benjamini_hochberg([c.delta.p_value for c in per], alpha=alpha)
        survived = {c.context: k_ for c, k_ in zip(per, keep)}

    return MeasureReport(overall=overall, per_context=per, survived_correction=survived)
