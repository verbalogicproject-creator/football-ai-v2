"""The outcome of one engine query: the results + the verifiable audit receipt."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .receipt import StageReceipt
from .run import RunReceipt


@dataclass
class Answer:
    """What a query returns.

    ``hits`` are the ranked results (grep-style emission; projected when ``project=True``).
    ``kept``/``dropped`` are the packed selection (context-style; empty when ``pack=False``).
    ``run_receipt`` is the one verifiable audit record for this answer; ``stage_receipts`` are
    the per-hit provenance rows (also the JSONL floor). ``meta`` carries the source id + the
    retrieval mode/intent.
    """

    task: str
    hits: list[dict[str, Any]]
    kept: list[dict[str, Any]] = field(default_factory=list)
    dropped: list[dict[str, Any]] = field(default_factory=list)
    total_candidates: int = 0
    tokens_used: int = 0
    run_receipt: RunReceipt | None = None
    stage_receipts: list[StageReceipt] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def verified(self) -> bool:
        """Whether this answer's audit record is on a verified tamper-evident chain."""
        return bool(self.run_receipt and self.run_receipt.verified)

    def anchors(self) -> list[str]:
        """The anchors to pull for the kept context (context-style callers)."""
        return [h.get("anchor", "") for h in self.kept if h.get("anchor")]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "hits": self.hits,
            "kept": self.kept,
            "dropped": self.dropped,
            "total_candidates": self.total_candidates,
            "tokens_used": self.tokens_used,
            "run_receipt": self.run_receipt.to_dict() if self.run_receipt else None,
            "stage_receipts": [r.to_dict() for r in self.stage_receipts],
            "meta": self.meta,
        }
