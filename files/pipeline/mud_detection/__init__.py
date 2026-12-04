"""mud_detection — an AI-less, deterministic gate for retrieval-pipeline changes.

Decides whether adding a signal to a retrieval blend is **synthesis** (a measured
improvement) or **mud** (a change that degrades results while looking reasonable).
No model and no network are ever in the decision path: every layer is arithmetic, and
every verdict is reproducible from the same inputs and seed. That determinism is what
makes a verdict auditable years later.

Six layers, cheap to expensive:

    1 base validity      signals.validate      are these inputs even comparable?
    2 redundancy         correlate.assess      is this signal already in the blend?
    3 interference       interference.assess   is it ranking by a nuisance variable?
    4 diversity          diversity.greedy_prune which subset earns its runtime cost?
    5 measurement        measure.measure       per-context delta, paired and corrected
    6 validity           stats.*               intervals, exact tests, multiplicity

Two entry points:

    screen(candidate, base, gold=..., nuisance={"degree": {...}})
        Layers 1-4. Milliseconds, no evaluation run. Returns LIKELY_MUD / CAUTION /
        PASS / REFUSED — a filter, never an admission.

    gate(candidate, base, gold, contexts=..., journal_path="mud.db")
        All six layers. Returns SYNTHESIS / MUD / NOT_ESTABLISHED, optionally receipted
        into a tamper-evident hash chain.

Rankings are plain data — ``{query_id: [item_id, ...]}`` — so anything that can emit an
ordered result list can be gated, regardless of what produced it.
"""

from __future__ import annotations

from .correlate import assess as assess_redundancy
from .diversity import greedy_prune, pairwise_disagreement
from .gate import MudVerdict, gate
from .interference import assess as assess_interference
from .measure import ContextDelta, MeasureReport, measure
from .screen import ScreenVerdict, screen
from .signals import (
    Contexts,
    Gold,
    InvalidSignal,
    Nuisance,
    Rankings,
    hits,
    recall_at_k,
    validate,
)
from .stats import (
    DeltaResult,
    Interval,
    PowerReport,
    benjamini_hochberg,
    bonferroni,
    mcnemar_exact,
    paired_bootstrap_delta,
    power_report,
    wilson_interval,
)

__version__ = "0.1.1"

__all__ = [
    "__version__",
    # entry points
    "screen", "gate",
    # results
    "ScreenVerdict", "MudVerdict", "MeasureReport", "ContextDelta",
    "Interval", "DeltaResult", "PowerReport",
    # layers
    "validate", "assess_redundancy", "assess_interference", "measure",
    "greedy_prune", "pairwise_disagreement",
    # statistics
    "wilson_interval", "paired_bootstrap_delta", "mcnemar_exact",
    "benjamini_hochberg", "bonferroni", "power_report",
    # helpers + types
    "hits", "recall_at_k", "InvalidSignal",
    "Rankings", "Gold", "Contexts", "Nuisance",
]
