"""Layer 3 — interference. Is the candidate ranking by relevance, or by popularity?

This layer exists because of a specific, measured failure. A "parent-boost" signal was
added to a retrieval blend: it propagated a matched child's score up to its parent
aggregator. It was semantically coherent, an LLM-based compatibility check called it
"clean", and it won on the tuning set. On held-out queries it *lost* — it had learned to
promote well-connected nodes rather than relevant ones.

That shape has a name in the literature — a *nuisance-correlated* signal, the retrieval
cousin of negative transfer — and, crucially, it is detectable **without running any
evaluation at all**. If the items a candidate promotes are the items with high degree
(or popularity, or length, or recency), then the candidate is partly ranking by that
nuisance variable, and it will generalize exactly as far as the correlation between that
variable and relevance holds — which is usually not far.

The computation: for each item, how far did it MOVE between base and candidate; then
correlate movement with the nuisance value. Systematic upward movement of high-nuisance
items is the fingerprint — but a fingerprint is not a conviction, so a second step asks
whether those promotions are *earned* (see :func:`assess`). No model and no evaluation
run are required; gold labels sharpen the verdict but are optional.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .correlate import spearman
from .signals import Gold, Nuisance, Rankings


def movement(candidate: Rankings, base: Rankings) -> dict[str, float]:
    """Mean rank improvement per item (positive = the candidate promoted it).

    Items absent from a ranking are treated as sitting just past its tail, so a promotion
    into the list counts as movement rather than being silently dropped.
    """
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for qid in sorted(set(candidate) & set(base)):
        c, b = list(candidate[qid]), list(base[qid])
        c_pos = {item: i for i, item in enumerate(c)}
        b_pos = {item: i for i, item in enumerate(b)}
        for item in set(c) | set(b):
            cp = c_pos.get(item, len(c))
            bp = b_pos.get(item, len(b))
            totals[item] = totals.get(item, 0.0) + (bp - cp)  # up = positive
            counts[item] = counts.get(item, 0) + 1
    return {i: totals[i] / counts[i] for i in totals}


@dataclass(frozen=True)
class InterferenceReport:
    """Layer 3 outcome.

    ``verdict`` is deliberately three-valued, because nuisance-correlation alone does
    NOT imply interference — in many corpora the nuisance genuinely correlates with
    relevance, and a signal that exploits it while rescuing the base's failures is
    earning its promotions:

      ``INTERFERING``          nuisance-correlated AND rescues little/nothing
      ``NUISANCE_CORRELATED``  nuisance-correlated BUT rescues base failures (legitimate)
      ``CLEAN``                no nuisance signature
    """

    rho: float                 # corr(movement, nuisance)
    nuisance_name: str
    n_items: int
    moved_items: int
    top_promoted_nuisance_ratio: float  # mean nuisance of promoted vs corpus mean
    rescue_rate: float | None  # fraction of base failures rescued (None if no gold)
    verdict: str
    why: str

    @property
    def interfering(self) -> bool:
        return self.verdict == "INTERFERING"

    def as_dict(self) -> dict[str, object]:
        return {
            "rho": f"{self.rho:.6f}",
            "nuisance_name": self.nuisance_name,
            "n_items": self.n_items,
            "moved_items": self.moved_items,
            "top_promoted_nuisance_ratio": f"{self.top_promoted_nuisance_ratio:.6f}",
            "rescue_rate": None if self.rescue_rate is None else f"{self.rescue_rate:.6f}",
            "verdict": self.verdict,
            "why": self.why,
        }


def assess(
    candidate: Rankings,
    base: Rankings,
    nuisance: Nuisance,
    gold: Gold | None = None,
    *,
    name: str = "nuisance",
    rho_threshold: float = 0.3,
    ratio_threshold: float = 1.5,
    rescue_threshold: float = 0.34,
    k: int = 10,
) -> InterferenceReport:
    """Run layer 3 against one nuisance variable (e.g. graph degree, doc length).

    Detection is two-step, and the second step is what keeps this honest.

    **Step 1 — is there a nuisance signature?** Either movement correlates with the
    nuisance across items, or the most-promoted items carry unusually high nuisance
    versus the corpus. (The second catches a candidate that moves few items but moves
    exactly the popular ones — small correlation, large blast radius.)

    **Step 2 — is it earning those promotions?** A signature alone is not a verdict.
    The discriminator is whether the candidate rescues queries the base got WRONG. A
    signal ranking by relevance rescues failures; one riding the nuisance mostly
    re-orders wins. Without ``gold`` this step cannot run, and the verdict is reported
    as ``NUISANCE_CORRELATED`` (a caution, not a conviction) rather than overclaiming.

    The two-step rule is not a tuned threshold — it is the same "correlated AND not
    complementary" logic layer 2 uses. Calibration note: on this project's measured
    pair, a naive correlation-only rule flagged BOTH the known-good and known-bad
    signals; requiring low rescue separates them without threshold-fitting.
    """
    moves = movement(candidate, base)
    shared = sorted(set(moves) & set(nuisance))
    if len(shared) < 2:
        return InterferenceReport(
            0.0, name, len(shared), 0, 1.0, None, "CLEAN",
            "insufficient overlap between ranked items and the nuisance map",
        )

    mv = [moves[i] for i in shared]
    nv = [float(nuisance[i]) for i in shared]
    rho = spearman(mv, nv)

    moved = [i for i in shared if abs(moves[i]) > 1e-9]
    promoted = sorted((i for i in shared if moves[i] > 0), key=lambda i: -moves[i])
    corpus_mean = (sum(nv) / len(nv)) or 1.0
    if promoted:
        head = promoted[: max(5, len(promoted) // 10)]
        promoted_mean = sum(float(nuisance[i]) for i in head) / len(head)
        ratio = promoted_mean / corpus_mean if corpus_mean else 1.0
    else:
        ratio = 1.0

    signature = rho >= rho_threshold or ratio >= ratio_threshold
    rescue = _rescue_rate(candidate, base, gold, k=k) if gold else None

    if not signature:
        return InterferenceReport(
            rho, name, len(shared), len(moved), ratio, rescue, "CLEAN",
            f"movement is not {name}-correlated (rho={rho:.3f}, promoted/corpus "
            f"ratio={ratio:.2f}x) — no interference signature",
        )

    sig_parts = []
    if rho >= rho_threshold:
        sig_parts.append(f"rho={rho:.3f} >= {rho_threshold}")
    if ratio >= ratio_threshold:
        sig_parts.append(f"promoted carry {ratio:.2f}x corpus-mean {name}")
    sig = f"{name} signature present ({'; '.join(sig_parts)})"

    if rescue is None:
        return InterferenceReport(
            rho, name, len(shared), len(moved), ratio, None, "NUISANCE_CORRELATED",
            f"{sig}, but no gold labels were supplied, so it cannot be determined "
            "whether those promotions are earned — supply gold to resolve",
        )

    if rescue > rescue_threshold:
        return InterferenceReport(
            rho, name, len(shared), len(moved), ratio, rescue, "NUISANCE_CORRELATED",
            f"{sig}, but it rescues {rescue:.0%} of the base's failures — the "
            f"promotions are earned; {name} correlates with relevance in this corpus",
        )

    return InterferenceReport(
        rho, name, len(shared), len(moved), ratio, rescue, "INTERFERING",
        f"{sig} AND it rescues only {rescue:.0%} of the base's failures — it promotes "
        f"by {name} without fixing what the base gets wrong. This is the "
        "nuisance-correlated shape; expect it to win on tuning data and lose on held-out.",
    )


def _rescue_rate(candidate: Rankings, base: Rankings, gold: Gold, *, k: int) -> float:
    """Fraction of the base's failures the candidate turns into hits."""
    failures = rescued = 0
    for qid in sorted(set(candidate) & set(base) & set(gold)):
        want = set(gold[qid])
        if any(i in want for i in list(base[qid])[:k]):
            continue
        failures += 1
        if any(i in want for i in list(candidate[qid])[:k]):
            rescued += 1
    return (rescued / failures) if failures else 0.0


def assess_all(
    candidate: Rankings,
    base: Rankings,
    nuisances: Mapping[str, Nuisance],
    **kw: object,
) -> dict[str, InterferenceReport]:
    """Screen against several nuisance variables at once (degree, length, recency...)."""
    return {
        name: assess(candidate, base, nz, name=name, **kw)  # type: ignore[arg-type]
        for name, nz in nuisances.items()
    }
