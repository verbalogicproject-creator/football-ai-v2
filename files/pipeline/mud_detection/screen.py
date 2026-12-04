"""The cheap pre-filter — layers 1-4, milliseconds, no evaluation run.

This is the half of the gate that the original semantic mud-check was trying to be. It
answers "is this combination likely to be mud?" from the rankings alone, before anyone
pays for a full measured fold-in.

It is a *filter*, not a verdict: a clean screen does not mean the candidate helps, only
that it is not obviously redundant or nuisance-driven. Only :func:`mud_detection.gate`
issues SYNTHESIS/MUD, and only from measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from . import correlate, interference
from .signals import Gold, InvalidSignal, Nuisance, Rankings, validate


@dataclass(frozen=True)
class ScreenVerdict:
    """Layer 1-4 outcome.

    ``verdict`` is one of:
      ``LIKELY_MUD``   — redundant or nuisance-driven; measuring is likely to confirm loss
      ``CAUTION``      — a signature is present but appears earned; measure before trusting
      ``PASS``         — no cheap red flag; the measured gate decides
      ``REFUSED``      — the inputs are not comparable (layer 1)
    """

    verdict: str
    layer: str
    why: str
    redundancy: dict[str, object] = field(default_factory=dict)
    interference: dict[str, object] = field(default_factory=dict)
    signal: dict[str, object] = field(default_factory=dict)

    @property
    def likely_mud(self) -> bool:
        return self.verdict == "LIKELY_MUD"

    def as_dict(self) -> dict[str, object]:
        return {
            "verdict": self.verdict,
            "layer": self.layer,
            "why": self.why,
            "redundancy": dict(self.redundancy),
            "interference": dict(self.interference),
            "signal": dict(self.signal),
        }


def screen(
    candidate: Rankings,
    base: Rankings,
    *,
    gold: Gold | None = None,
    nuisance: Mapping[str, Nuisance] | None = None,
    k: int = 10,
    strict: bool = False,
) -> ScreenVerdict:
    """Run layers 1-4 over two ranking sets.

    ``nuisance`` maps a variable name to ``{item_id: value}`` — e.g.
    ``{"degree": {...}}``. Screening against several at once is normal; the worst
    verdict wins, because a candidate riding *any* nuisance variable is suspect.

    ``strict=True`` raises :class:`InvalidSignal` instead of returning ``REFUSED``.
    """
    report = validate(candidate, base)
    if not report.ok:
        if strict:
            raise InvalidSignal("; ".join(report.issues))
        return ScreenVerdict(
            "REFUSED", "signals", "; ".join(report.issues), signal=report.as_dict()
        )

    red = correlate.assess(candidate, base, gold, k=k)

    worst: interference.InterferenceReport | None = None
    for name, values in sorted((nuisance or {}).items()):
        r = interference.assess(candidate, base, values, gold, name=name, k=k)
        rank = {"INTERFERING": 2, "NUISANCE_CORRELATED": 1, "CLEAN": 0}
        if worst is None or rank[r.verdict] > rank[worst.verdict]:
            worst = r

    if red.redundant:
        return ScreenVerdict(
            "LIKELY_MUD", "redundancy", red.why,
            redundancy=red.as_dict(),
            interference=worst.as_dict() if worst else {},
            signal=report.as_dict(),
        )

    if worst is not None and worst.verdict == "INTERFERING":
        return ScreenVerdict(
            "LIKELY_MUD", "interference", worst.why,
            redundancy=red.as_dict(), interference=worst.as_dict(),
            signal=report.as_dict(),
        )

    if worst is not None and worst.verdict == "NUISANCE_CORRELATED":
        return ScreenVerdict(
            "CAUTION", "interference", worst.why,
            redundancy=red.as_dict(), interference=worst.as_dict(),
            signal=report.as_dict(),
        )

    return ScreenVerdict(
        "PASS", "screen",
        f"no cheap red flag ({red.why}); the measured gate decides",
        redundancy=red.as_dict(),
        interference=worst.as_dict() if worst else {},
        signal=report.as_dict(),
    )
