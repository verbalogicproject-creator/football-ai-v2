"""Layer 6 — statistical validity. The layer every other verdict rests on.

A measured delta is not evidence until its uncertainty is quantified. This module is
deliberately built FIRST, because a gate that reports point estimates at small *n*
silently invalidates every verdict it issues downstream — an unreliable arbiter is
worse than no arbiter, since it launders noise into the appearance of proof.

Everything here is stdlib-only and **deterministic**: the bootstrap takes an explicit
``seed``, so the same inputs always produce byte-identical output. That determinism is
not a convenience — it is the audit property. A verdict a third party cannot re-execute
years later is not an audit trail.

Three tools, each answering a different question:

  - :func:`wilson_interval` — "what is the uncertainty around ONE rate?"
  - :func:`paired_bootstrap_delta` — "what is the uncertainty around a DIFFERENCE
    measured on the SAME items?" (the correct test here: two configs scored over one
    query set are paired, not independent — treating them as independent throws away
    the pairing and loses power)
  - :func:`mcnemar_exact` — "is the difference driven by real flips, or by one item?"
    This is the *flip-centered* view: only the items where the two configs DISAGREE
    carry information about which is better.

Plus :func:`benjamini_hochberg` / :func:`bonferroni`, because a winner picked from many
(combination x context) comparisons against one held-out set is probably noise unless
the multiplicity is corrected.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Sequence

# z for a two-sided normal interval, by confidence level. A tiny table keeps this
# stdlib-only (no scipy) and exact for the levels anyone actually reports.
_Z = {0.90: 1.6448536269514722, 0.95: 1.959963984540054, 0.99: 2.5758293035489004}


def _z_for(confidence: float) -> float:
    try:
        return _Z[round(confidence, 2)]
    except KeyError:  # pragma: no cover - guard
        raise ValueError(
            f"confidence must be one of {sorted(_Z)}; got {confidence!r}"
        ) from None


@dataclass(frozen=True)
class Interval:
    """A point estimate with its uncertainty band.

    ``resolution`` is 1/n — the smallest change the sample can express. Reporting a
    rate to finer precision than this is *spurious precision*: at n=19 the metric can
    only move in steps of 0.0526, so a third decimal place is decoration, not data.
    """

    point: float
    lo: float
    hi: float
    n: int
    method: str

    @property
    def resolution(self) -> float:
        return 1.0 / self.n if self.n else float("inf")

    @property
    def width(self) -> float:
        return self.hi - self.lo

    def spurious_precision(self, decimals: int) -> bool:
        """True if reporting to ``decimals`` places implies more resolution than n gives."""
        return 10.0 ** (-decimals) < self.resolution

    def as_dict(self) -> dict[str, object]:
        # floats formatted as strings: this dict is journal-bound, and the journal's
        # payload gate refuses raw floats (cross-language hash parity).
        return {
            "point": f"{self.point:.6f}",
            "lo": f"{self.lo:.6f}",
            "hi": f"{self.hi:.6f}",
            "n": self.n,
            "method": self.method,
        }


def wilson_interval(successes: int, n: int, *, confidence: float = 0.95) -> Interval:
    """Wilson score interval for a proportion — correct at small n, unlike normal-approx.

    The textbook normal interval collapses to zero width at p=0 or p=1 and can run
    outside [0,1]; Wilson does neither, which is why it is the right default for
    recall@k on a few dozen queries.
    """
    if n <= 0:
        raise ValueError("n must be positive")
    if not 0 <= successes <= n:
        raise ValueError(f"successes {successes} out of range for n={n}")
    z = _z_for(confidence)
    p = successes / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return Interval(p, max(0.0, center - half), min(1.0, center + half), n, "wilson")


def intervals_overlap(a: Interval, b: Interval) -> bool:
    """True if two intervals overlap — i.e. the ranking between them is NOT established."""
    return a.lo <= b.hi and b.lo <= a.hi


@dataclass(frozen=True)
class DeltaResult:
    """The outcome of comparing two configurations over the same items."""

    delta: float                 # b_rate - a_rate
    lo: float                    # CI on the delta
    hi: float
    n: int
    discordant: tuple[int, int]  # (a_only_hits, b_only_hits) — the informative items
    p_value: float               # exact McNemar on the discordant pairs
    established: bool            # delta CI excludes 0 AND p < alpha
    method: str = "paired-bootstrap+mcnemar"

    def as_dict(self) -> dict[str, object]:
        return {
            "delta": f"{self.delta:.6f}",
            "lo": f"{self.lo:.6f}",
            "hi": f"{self.hi:.6f}",
            "n": self.n,
            "discordant_a_only": self.discordant[0],
            "discordant_b_only": self.discordant[1],
            "p_value": f"{self.p_value:.6f}",
            "established": self.established,
            "method": self.method,
        }


def _rate(hits: Sequence[bool]) -> float:
    return sum(1 for h in hits if h) / len(hits) if hits else 0.0


def paired_bootstrap_delta(
    a_hits: Sequence[bool],
    b_hits: Sequence[bool],
    *,
    seed: int = 0,
    iterations: int = 10_000,
    confidence: float = 0.95,
    alpha: float = 0.05,
) -> DeltaResult:
    """Compare two configs scored over the SAME items. Paired, seeded, deterministic.

    ``a_hits`` / ``b_hits`` are aligned per-item outcomes (item i is the same query in
    both). Resampling *items* (not the two configs independently) preserves the pairing,
    which is what makes this test both correct and more powerful than two separate
    intervals.

    ``established`` is deliberately strict: the delta's CI must exclude zero AND the
    flip-centered exact test must clear ``alpha``. Anything less is reported honestly as
    not established, which at small n is usually the truthful answer.
    """
    if len(a_hits) != len(b_hits):
        raise ValueError("paired comparison needs equal-length outcome vectors")
    n = len(a_hits)
    if n == 0:
        raise ValueError("no items to compare")

    observed = _rate(b_hits) - _rate(a_hits)

    rng = random.Random(seed)  # explicit seed => reproducible verdict
    idx = range(n)
    deltas: list[float] = []
    for _ in range(iterations):
        pick = [rng.randrange(n) for _ in idx]
        a_r = sum(1 for i in pick if a_hits[i]) / n
        b_r = sum(1 for i in pick if b_hits[i]) / n
        deltas.append(b_r - a_r)
    deltas.sort()
    tail = (1.0 - confidence) / 2.0
    lo = deltas[max(0, int(math.floor(tail * iterations)))]
    hi = deltas[min(iterations - 1, int(math.ceil((1.0 - tail) * iterations)) - 1)]

    a_only = sum(1 for x, y in zip(a_hits, b_hits) if x and not y)
    b_only = sum(1 for x, y in zip(a_hits, b_hits) if y and not x)
    p = mcnemar_exact(a_only, b_only)

    return DeltaResult(
        delta=observed,
        lo=lo,
        hi=hi,
        n=n,
        discordant=(a_only, b_only),
        p_value=p,
        established=(lo > 0.0 or hi < 0.0) and p < alpha,
    )


def mcnemar_exact(a_only: int, b_only: int) -> float:
    """Exact two-sided McNemar (binomial) test on the discordant pairs.

    Only items where the two configs DISAGREE carry information: if both hit or both
    miss, that item cannot tell you which config is better. So the evidence is entirely
    ``a_only`` vs ``b_only``. With a single discordant pair the p-value is 1.0 — one
    flipped item can never establish a difference, no matter how confident the headline
    percentage looks. This is the flip-centered discipline in one function.
    """
    n = a_only + b_only
    if n == 0:
        return 1.0
    k = min(a_only, b_only)
    # two-sided exact binomial at p=0.5
    cum = sum(math.comb(n, i) for i in range(0, k + 1)) / (2.0**n)
    return min(1.0, 2.0 * cum)


def benjamini_hochberg(p_values: Sequence[float], *, alpha: float = 0.05) -> list[bool]:
    """BH step-up: which hypotheses survive at FDR ``alpha``. Order-preserving.

    Testing k combinations x contexts against one held-out set and keeping the best
    is how noise gets promoted to a finding. BH is the cheap corrective.
    """
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: p_values[i])
    keep = [False] * m
    cutoff = -1
    for rank, i in enumerate(order, start=1):
        if p_values[i] <= alpha * rank / m:
            cutoff = rank
    for rank, i in enumerate(order, start=1):
        if rank <= cutoff:
            keep[i] = True
    return keep


def bonferroni(p_values: Sequence[float], *, alpha: float = 0.05) -> list[bool]:
    """Bonferroni: the conservative sibling of BH. Survives iff p <= alpha/m."""
    m = len(p_values)
    return [p <= alpha / m for p in p_values] if m else []


@dataclass(frozen=True)
class PowerReport:
    """What this sample size can and cannot establish."""

    n: int
    resolution: float
    min_detectable_flips: int
    note: str
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "n": self.n,
            "resolution": f"{self.resolution:.6f}",
            "min_detectable_flips": self.min_detectable_flips,
            "note": self.note,
            "warnings": list(self.warnings),
        }


def power_report(n: int, *, alpha: float = 0.05) -> PowerReport:
    """How many flipped items would be needed before a difference COULD be established.

    Answers the question that should precede any measurement: is this sample even
    capable of settling the question being asked of it? Below the returned number of
    one-directional flips, no result on this set can clear ``alpha`` — so a "win"
    reported from fewer flips is not a finding.
    """
    warnings: list[str] = []
    flips = 1
    while flips <= n and mcnemar_exact(0, flips) >= alpha:
        flips += 1
    if flips > n:
        warnings.append(
            f"n={n} cannot establish ANY difference at alpha={alpha} "
            "(even a total flip of every item fails the exact test)"
        )
    if n < 30:
        warnings.append(
            f"n={n} is below 30; report intervals, not point estimates, and expect "
            "NOT_ESTABLISHED for small deltas"
        )
    return PowerReport(
        n=n,
        resolution=1.0 / n if n else float("inf"),
        min_detectable_flips=flips,
        note=(
            f"at n={n}, at least {flips} one-directional flip(s) are required before a "
            f"difference can clear alpha={alpha}"
        ),
        warnings=warnings,
    )
