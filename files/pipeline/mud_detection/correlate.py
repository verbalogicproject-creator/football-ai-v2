"""Layer 2 — redundancy. Rank correlation: is this signal already in the blend?

The industry name for the failure this layer prevents is *fusion pathology*: combining
rankers that agree adds cost and dilutes the ones that were carrying the result. Rank
fusion degrades specifically when component rankers are correlated — which makes
correlation a cheap, quantitative pre-check that no model call can improve on.

The key asymmetry this module encodes: agreement is only evidence of redundancy where
the base was ALREADY RIGHT. A candidate that agrees with the base on its wins and
disagrees on its losses is complementary, not redundant — that is the shape of a real
upgrade, and :func:`complementarity` is what separates the two.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Sequence

from .signals import Gold, Rankings


def _ranks(order: Sequence[str], universe: Sequence[str]) -> list[float]:
    """Position of each universe item in ``order`` (unlisted items tie at the tail)."""
    pos = {item: i for i, item in enumerate(order)}
    tail = len(order)
    return [float(pos.get(item, tail)) for item in universe]


def spearman(a: Sequence[float], b: Sequence[float]) -> float:
    """Spearman rho over two aligned rank vectors. Stdlib-only, tie-tolerant.

    Computed as Pearson over ranks; returns 0.0 when either vector is constant (no
    variance means no information, not perfect agreement).
    """
    n = len(a)
    if n != len(b) or n < 2:
        return 0.0
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va == 0 or vb == 0:
        return 0.0
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    return cov / math.sqrt(va * vb)


def kendall_tau(a: Sequence[float], b: Sequence[float]) -> float:
    """Kendall tau-b. O(n^2) but n here is a corpus of items, computed rarely."""
    n = len(a)
    if n != len(b) or n < 2:
        return 0.0
    con = dis = ta = tb = 0
    for i in range(n):
        for j in range(i + 1, n):
            da, db = a[i] - a[j], b[i] - b[j]
            if da == 0 and db == 0:
                continue  # tau-b excludes pairs tied in both vectors
            if da == 0:
                ta += 1
                continue
            if db == 0:
                tb += 1
                continue
            if (da > 0) == (db > 0):
                con += 1
            else:
                dis += 1
    denom = math.sqrt((con + dis + ta) * (con + dis + tb))
    return (con - dis) / denom if denom else 0.0


@dataclass(frozen=True)
class RedundancyReport:
    """Layer 2 outcome. High rho + low complementarity = redundant = probable mud."""

    rho_mean: float
    rho_min: float
    rho_max: float
    complementarity: float   # agreement where the base FAILED (low => piles onto wins)
    n_queries: int
    redundant: bool
    why: str

    def as_dict(self) -> dict[str, object]:
        return {
            "rho_mean": f"{self.rho_mean:.6f}",
            "rho_min": f"{self.rho_min:.6f}",
            "rho_max": f"{self.rho_max:.6f}",
            "complementarity": f"{self.complementarity:.6f}",
            "n_queries": self.n_queries,
            "redundant": self.redundant,
            "why": self.why,
        }


def per_query_rho(
    candidate: Rankings, base: Rankings, *, top_k: int | None = None
) -> dict[str, float]:
    """Spearman rho per query between the candidate and base orderings."""
    out: dict[str, float] = {}
    for qid in sorted(set(candidate) & set(base)):
        c, b = list(candidate[qid]), list(base[qid])
        universe = sorted(set(c) | set(b))
        if top_k:  # restrict to what a user would actually see
            head = set(c[:top_k]) | set(b[:top_k])
            universe = sorted(head)
        out[qid] = spearman(_ranks(c, universe), _ranks(b, universe))
    return out


def complementarity(
    candidate: Rankings, base: Rankings, gold: Gold, *, k: int = 10
) -> float:
    """Fraction of the base's FAILURES that the candidate rescues.

    This is the number that distinguishes a genuine upgrade from a redundant one: a
    signal earns its slot by winning where the base loses, not by re-confirming wins.
    """
    failures = rescued = 0
    for qid in sorted(set(candidate) & set(base) & set(gold)):
        want = set(gold[qid])
        base_hit = any(i in want for i in list(base[qid])[:k])
        if base_hit:
            continue
        failures += 1
        if any(i in want for i in list(candidate[qid])[:k]):
            rescued += 1
    return (rescued / failures) if failures else 0.0


def assess(
    candidate: Rankings,
    base: Rankings,
    gold: Gold | None = None,
    *,
    k: int = 10,
    rho_threshold: float = 0.7,
    top_k: int | None = 25,
) -> RedundancyReport:
    """Run layer 2. ``rho_threshold`` follows the IR convention that rankers correlated
    above ~0.7 are effectively the same signal wearing two names."""
    rhos = per_query_rho(candidate, base, top_k=top_k)
    values = list(rhos.values()) or [0.0]
    mean = sum(values) / len(values)
    comp = complementarity(candidate, base, gold, k=k) if gold else 0.0

    redundant = mean >= rho_threshold and comp <= 0.0
    if redundant:
        why = (
            f"rho_mean={mean:.3f} >= {rho_threshold} and it rescues none of the base's "
            "failures — it re-ranks what the base already got right"
        )
    elif mean >= rho_threshold:
        why = (
            f"rho_mean={mean:.3f} is high, but it rescues {comp:.0%} of base failures — "
            "correlated yet complementary; not redundant on this evidence"
        )
    else:
        why = f"rho_mean={mean:.3f} < {rho_threshold}; the candidate ranks differently"

    return RedundancyReport(
        rho_mean=mean,
        rho_min=min(values),
        rho_max=max(values),
        complementarity=comp,
        n_queries=len(rhos),
        redundant=redundant,
        why=why,
    )
