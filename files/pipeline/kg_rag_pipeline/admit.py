"""L7 — the admission gate. May this retrieval change enter the pipeline?

Every other layer answers "what does this corpus return for this query?". This one answers
a different and harder question: **is the new version better than the old one, and how do
you know?**

That distinction is the reason this layer exists. A per-answer `RunReceipt` proves a given
answer was traceable to declared sources. It says nothing about whether the blend that
produced it is an improvement on last month's. In a regulated deployment the second
question is the one that gets asked in an audit, and the honest answers to it are an
interval, an exact test, and a receipt someone else can re-execute years later — not
"our benchmark went up".

No model participates in this decision. `mud_detection` is arithmetic end to end, so the
same inputs and seed give a byte-identical verdict on any machine, in any year. That
determinism is not a cost saving; it is the audit property.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

# Exit codes are CI-shaped so a pipeline can gate on them directly. `UNDECIDED` is
# deliberately NOT success: "we could not tell" must never be mistaken for "it is safe".
EXIT_ADMIT, EXIT_REFUSE, EXIT_UNDECIDED = 0, 1, 2

# Which verdicts are allowed through. NOT_ESTABLISHED is excluded on purpose: at small n
# it is the most common outcome, and admitting on it would launder noise into approval.
_ADMIT = {"SYNTHESIS"}
_REFUSE = {"MUD", "REDUNDANT"}


@dataclass(frozen=True)
class Admission:
    """The gate's decision, with everything needed to re-check it."""

    admitted: bool
    verdict: str
    why: str
    screen_verdict: str
    delta: Mapping[str, object]
    receipt: Mapping[str, object]
    exit_code: int

    def as_dict(self) -> dict[str, object]:
        return {
            "admitted": self.admitted,
            "verdict": self.verdict,
            "why": self.why,
            "screen_verdict": self.screen_verdict,
            "delta": dict(self.delta),
            "receipt": dict(self.receipt),
            "exit_code": self.exit_code,
        }


def admit(
    candidate: Mapping[str, Sequence[str]],
    base: Mapping[str, Sequence[str]],
    gold: Mapping[str, Sequence[str]],
    *,
    contexts: Mapping[str, Sequence[str]] | None = None,
    nuisance: Mapping[str, Mapping[str, float]] | None = None,
    k: int = 10,
    seed: int = 0,
    iterations: int = 10_000,
    journal_path: str | None = None,
    label: str = "retrieval-change",
) -> Admission:
    """Decide whether a retrieval change may enter the pipeline.

    ``candidate`` and ``base`` are rankings — ``{query_id: [node_id, ...]}``, best first —
    so anything that can emit an ordered result list can be gated, whatever produced it.

    Pass ``nuisance={"degree": corpus.degree}`` to let the interference layer check the
    failure this project actually shipped once: a signal that promotes well-connected
    nodes rather than relevant ones, wins on the set it was tuned against, and quietly
    loses recall everywhere else.

    Only `SYNTHESIS` is admitted. `NOT_ESTABLISHED` is refused as *undecided* (exit 2),
    not as failure — the sample could not settle it, which usually means the honest next
    step is more queries, not a different threshold.
    """
    from mud_detection import gate

    verdict = gate(
        dict(candidate), dict(base), dict(gold),
        contexts=dict(contexts) if contexts else None,
        nuisance={k_: dict(v) for k_, v in nuisance.items()} if nuisance else None,
        k=k, seed=seed, iterations=iterations,
        journal_path=journal_path, label=label,
    )

    delta = verdict.measurement.overall.delta
    admitted = verdict.verdict in _ADMIT
    if admitted:
        exit_code = EXIT_ADMIT
    elif verdict.verdict in _REFUSE:
        exit_code = EXIT_REFUSE
    else:
        exit_code = EXIT_UNDECIDED

    why = _explain(verdict.verdict, delta, verdict.screen)
    return Admission(
        admitted=admitted,
        verdict=verdict.verdict,
        why=why,
        screen_verdict=verdict.screen.verdict,
        delta=delta.as_dict(),
        receipt=dict(verdict.receipt or {}),
        exit_code=exit_code,
    )


def _explain(verdict: str, delta, screen) -> str:
    """State the verdict in the terms a reviewer needs, including what was NOT shown."""
    if verdict == "SYNTHESIS":
        return (
            f"established gain: delta={delta.delta:+.4f} with CI "
            f"[{delta.lo:+.4f}, {delta.hi:+.4f}] excluding zero (p={delta.p_value:.4f}); "
            "no established regression elsewhere."
        )
    if verdict == "MUD":
        return (
            f"evidence of harm: delta={delta.delta:+.4f} CI [{delta.lo:+.4f}, {delta.hi:+.4f}]"
            f", p={delta.p_value:.4f}; screen said {screen.verdict}. Refused."
        )
    if verdict == "REDUNDANT":
        return (
            "adds nothing measurable — it costs runtime and buys no recall. Refused as "
            "redundant rather than harmful; a zero delta is not evidence of harm."
        )
    return (
        f"the sample cannot settle it: delta={delta.delta:+.4f} with CI "
        f"[{delta.lo:+.4f}, {delta.hi:+.4f}] including zero, p={delta.p_value:.4f}, "
        f"discordant pairs={delta.discordant}. NOT a pass — 'we could not tell' is not "
        "'it is safe'. The usual fix is a larger held-out set, not a looser test."
    )
