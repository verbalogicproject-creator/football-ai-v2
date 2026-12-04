"""The gate — all six layers, one verdict, optionally receipted.

The decision rule is deliberately conservative, and the reason is the failure that
created this tool: a change that looked compatible and won on its tuning set lost on
held-out data. So a candidate is admitted only on *measured* evidence, and the absence
of evidence is reported as absence of evidence:

    SYNTHESIS        an established gain in at least one context AND no established
                     regression in any other
    MUD              evidence of HARM: an established regression, or a screen-flagged
                     signature together with a negative observed delta
    REDUNDANT        no measured benefit and no harm, but the screen found the signal
                     already present in the blend — it costs runtime and buys nothing
    NOT_ESTABLISHED  the sample cannot settle it — the honest default, not a coin flip

Two distinctions carry real weight here. ``MUD`` requires evidence of *harm*; a delta of
exactly zero is not harm, and calling it mud would be as dishonest as calling noise a
win. And ``NOT_ESTABLISHED`` is first-class: most small-n comparisons land there, and a
gate that pretended otherwise would launder noise into proof.

Note that a verdict is always relative to the ``k`` and the query slice it was asked
about. A signal can be REDUNDANT at k=10 and a genuine gain at k=3 — the gate answers
the question posed, and the question is part of the receipt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from .measure import MeasureReport, measure
from .screen import ScreenVerdict, screen
from .signals import Contexts, Gold, Nuisance, Rankings
from .stats import PowerReport, power_report


@dataclass(frozen=True)
class MudVerdict:
    """The full L1-L6 outcome. ``as_dict()`` is float-free and journal-ready."""

    verdict: str
    why: str
    screen: ScreenVerdict
    measurement: MeasureReport
    power: PowerReport
    screen_agreed: bool
    receipt: dict[str, object] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "verdict": self.verdict,
            "why": self.why,
            "screen": self.screen.as_dict(),
            "measurement": self.measurement.as_dict(),
            "power": self.power.as_dict(),
            "screen_agreed": self.screen_agreed,
            "receipt": dict(self.receipt),
        }


def gate(
    candidate: Rankings,
    base: Rankings,
    gold: Gold,
    *,
    contexts: Contexts | None = None,
    nuisance: Mapping[str, Nuisance] | None = None,
    k: int = 10,
    seed: int = 0,
    iterations: int = 10_000,
    alpha: float = 0.05,
    journal_path: str | None = None,
    label: str = "candidate",
) -> MudVerdict:
    """Screen, measure, then decide — and record whether the cheap screen was right.

    ``screen_agreed`` is how this gate earns its own credibility: over time the journal
    accumulates whether the millisecond screen predicted the expensive measurement. A
    gate whose screen does not track measured outcomes should not be trusted to skip
    measurements, and this field is the evidence either way.
    """
    sv = screen(candidate, base, gold=gold, nuisance=nuisance, k=k)
    mr = measure(
        candidate, base, gold, contexts=contexts, k=k,
        seed=seed, iterations=iterations, alpha=alpha,
    )
    pw = power_report(mr.overall.n, alpha=alpha)

    # These two must be built symmetrically. `regressed` folded in the OVERALL slice while
    # `gained` read only per-context, so a comparison run without declared contexts could
    # be convicted on overall harm but never approved on overall gain: a +0.50 delta at
    # p=0.000061 returned NOT_ESTABLISHED while its exact mirror returned MUD. A gate that
    # cannot acquit on the same evidence it convicts on is not conservative, it is biased.
    gained = list(mr.improved_contexts)
    if mr.overall.improved:
        gained.append("ALL")
    regressed = [c.context for c in mr.per_context if c.regressed]
    if mr.overall.regressed:
        regressed.append("ALL")

    if regressed:
        verdict = "MUD"
        why = (
            f"established regression in {', '.join(sorted(set(regressed)))} "
            f"(overall delta {mr.overall.delta.delta:+.4f}, "
            f"CI [{mr.overall.delta.lo:+.4f}, {mr.overall.delta.hi:+.4f}])"
        )
    elif gained:
        verdict = "SYNTHESIS"
        why = (
            f"established gain in {', '.join(gained)} with no established regression "
            f"elsewhere (overall delta {mr.overall.delta.delta:+.4f})"
        )
    elif sv.likely_mud and mr.overall.delta.delta < 0:
        # screen-flagged AND pointing the wrong way: harm is the likely reading, even
        # though this sample cannot establish it on its own
        verdict = "MUD"
        why = (
            f"observed delta {mr.overall.delta.delta:+.4f} is negative and the screen "
            f"flagged it at the {sv.layer} layer: {sv.why}"
        )
    elif sv.likely_mud and abs(mr.overall.delta.delta) < 1e-9:
        # exactly zero movement: it is already in the blend. Drop it for cost, not danger.
        # A positive-but-unestablished delta is NOT redundancy — it falls through to
        # NOT_ESTABLISHED, because "might help, cannot prove it" is a different claim.
        verdict = "REDUNDANT"
        why = (
            f"no measured benefit (delta {mr.overall.delta.delta:+.4f}) and no harm, but "
            f"the screen found it redundant at the {sv.layer} layer: {sv.why} "
            "It adds runtime without buying recall at this k."
        )
    else:
        verdict = "NOT_ESTABLISHED"
        why = (
            f"no established gain or regression at n={mr.overall.n}. {pw.note}. "
            f"Observed overall delta {mr.overall.delta.delta:+.4f} "
            f"(CI [{mr.overall.delta.lo:+.4f}, {mr.overall.delta.hi:+.4f}], "
            f"p={mr.overall.delta.p_value:.3f}) — collect more queries before deciding."
        )

    agreed = (verdict in ("MUD", "REDUNDANT")) == sv.likely_mud

    receipt: dict[str, object] = {}
    if journal_path:
        from .receipt import journal_verdict  # local import: journaling is optional

        receipt = journal_verdict(
            journal_path,
            label=label,
            verdict=verdict,
            why=why,
            screen=sv,
            measurement=mr,
            power=pw,
            screen_agreed=agreed,
            seed=seed,
        )

    return MudVerdict(
        verdict=verdict, why=why, screen=sv, measurement=mr,
        power=pw, screen_agreed=agreed, receipt=receipt,
    )
