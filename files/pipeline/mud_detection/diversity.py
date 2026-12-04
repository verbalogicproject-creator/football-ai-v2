"""Layer 4 — diversity and pruning. Which SUBSET of candidate signals should survive?

"Two clean signals beat seven muddy ones" is, in the literature, the ensemble
diversity-accuracy tradeoff, and the remedy is *ensemble pruning*: a pruned subset
routinely beats the full ensemble at lower cost, because redundant members add variance
without adding information.

That turns a slogan into a search problem, which is the point of this layer. Rather than
arguing about which signals to keep, greedily select the subset that maximises measured
coverage — each addition must rescue queries the current selection still gets wrong, or
it does not get in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence

from .signals import Gold, Rankings


def _hit_set(rankings: Rankings, gold: Gold, *, k: int) -> set[str]:
    """Queries this ranking answers correctly at k."""
    out: set[str] = set()
    for qid, row in rankings.items():
        want = set(gold.get(qid, ()))
        if any(i in want for i in list(row)[:k]):
            out.add(qid)
    return out


def pairwise_disagreement(a: Rankings, b: Rankings, gold: Gold, *, k: int = 10) -> float:
    """Fraction of queries where exactly one of the two succeeds (the Q-statistic idea).

    Members that always agree are interchangeable; disagreement is where an ensemble's
    value comes from. Zero disagreement means one of them is free to drop.
    """
    ha, hb = _hit_set(a, gold, k=k), _hit_set(b, gold, k=k)
    qids = set(a) & set(b) & set(gold)
    if not qids:
        return 0.0
    return len((ha ^ hb) & qids) / len(qids)


@dataclass(frozen=True)
class PruneResult:
    """The surviving subset, in the order they earned their place."""

    selected: list[str]
    dropped: list[str]
    coverage: float
    marginal_gain: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "selected": list(self.selected),
            "dropped": list(self.dropped),
            "coverage": f"{self.coverage:.6f}",
            "marginal_gain": {k: f"{v:.6f}" for k, v in self.marginal_gain.items()},
        }


def greedy_prune(
    candidates: Mapping[str, Rankings],
    gold: Gold,
    *,
    k: int = 10,
    min_gain: float = 0.0,
) -> PruneResult:
    """Greedily keep only signals that rescue queries the current selection still misses.

    ``min_gain`` is the admission fee, expressed as a fraction of all queries. With the
    default 0.0 a signal must still rescue at least one query nobody else covers; raise
    it to demand a larger marginal contribution before paying a signal's runtime cost.
    """
    qids = set(gold)
    for rk in candidates.values():
        qids &= set(rk)
    total = len(qids) or 1

    hits = {
        name: _hit_set(rk, gold, k=k) & qids for name, rk in candidates.items()
    }

    selected: list[str] = []
    dropped: list[str] = []
    gains: dict[str, float] = {}
    covered: set[str] = set()

    remaining = dict(hits)
    while remaining:
        best, best_gain = None, -1.0
        for name, h in sorted(remaining.items()):  # sorted => deterministic ties
            gain = len(h - covered) / total
            if gain > best_gain:
                best, best_gain = name, gain
        if best is None or best_gain <= min_gain:
            dropped.extend(sorted(remaining))
            break
        selected.append(best)
        gains[best] = best_gain
        covered |= remaining.pop(best)

    return PruneResult(
        selected=selected,
        dropped=dropped,
        coverage=len(covered) / total,
        marginal_gain=gains,
    )


def diversity_matrix(
    candidates: Mapping[str, Rankings], gold: Gold, *, k: int = 10
) -> dict[str, dict[str, float]]:
    """Pairwise disagreement between every pair — the map ensemble pruning reads."""
    names = sorted(candidates)
    return {
        a: {
            b: (0.0 if a == b else pairwise_disagreement(candidates[a], candidates[b], gold, k=k))
            for b in names
        }
        for a in names
    }
