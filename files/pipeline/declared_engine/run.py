"""The RunReceipt spine — one verifiable audit record per answer.

This is the composition layer neither instance had: it ties a whole answer
(``ingest → retrieve → pack → per-hit provenance``) into a single record and **chains it
into the tamper-evident SAG journal**, so every answer carries a receipt anyone can
re-``verify()``. This is the "audit per answer" the engine exists to make cheap.

Order of operations (the caller enforces the first step):

1. Build the per-hit ``StageReceipt`` list — this raises ``UntraceableRun`` on an
   untraceable *kept* hit **before** anything is journaled, so refuse-to-pretend is atomic.
2. :func:`build_run_receipt` composes the bound inputs (source, task, config, per-hit
   provenance, kept/dropped ids). These are what the hash protects.
3. :func:`bind_and_journal` writes exactly one ``sag.run`` entry whose ``metadata`` is the
   bound inputs (folded into the canonical preimage → tamper-evident, not merely logged),
   then reads back the chain coordinates and ``verify()`` and stamps them on the receipt.

The chain coordinates (``seq``/``row_hash``/``head_hash``/``verified``) are stamped *after*
journaling precisely because ``row_hash`` is computed *from* the content — they cannot live
inside what is hashed. What is hashed is the provenance; what is returned lets anyone verify it.

**Float discipline (frozen §13 no-floats rule):** the journal's ``check_payload`` refuses
floats in ``metadata`` (cross-language float formatting is not byte-identical). So every
score is journaled as a **string**; the full-precision float stays on the returned receipt
and the JSONL floor, never in the hashed metadata.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .receipt import StageReceipt

#: The journaled kind for a run receipt — declared before emit (register-before-emit).
SAG_RUN_KIND = "sag.run"

#: Fixed-precision string form for a journaled score (float-free, byte-stable).
_SCORE_FMT = "{:.6f}"


@dataclass
class RunReceipt:
    # ── bound inputs (these are what the hash chain protects) ──────────────────
    source_id: str
    task: str
    config: dict[str, Any]
    hits: list[dict[str, Any]]  # per hit: id/anchor/path/rrf_sources/score/decision/reason/tokens
    kept_ids: list[str]
    dropped: list[dict[str, Any]]  # {"id", "reason"}
    total_candidates: int
    ts: str
    # ── chain coordinates (stamped AFTER journaling; NOT part of the hashed content) ──
    seq: int | None = None
    row_hash: str | None = None
    head_hash: str | None = None
    verified: bool = False
    kind: str = SAG_RUN_KIND

    def all_sources(self) -> list[str]:
        seen: set[str] = set()
        for h in self.hits:
            for s in h.get("rrf_sources", []) or []:
                seen.add(s)
        return sorted(seen)

    def tags(self) -> list[str]:
        return [self.source_id, *self.all_sources()]

    def bound_metadata(self) -> dict[str, Any]:
        """The float-free provenance the journal hashes. Scores become strings."""
        return {
            "source_id": self.source_id,
            "task": self.task,
            "config": self.config,
            "total_candidates": self.total_candidates,
            "kept_ids": self.kept_ids,
            "dropped": self.dropped,
            "hits": [
                {
                    "id": h["id"],
                    "anchor": h["anchor"],
                    "path": h["path"],
                    "rrf_sources": h["rrf_sources"],
                    "score": _SCORE_FMT.format(float(h["score"])),
                    "decision": h["decision"],
                    "reason": h["reason"],
                    "tokens": h["tokens"],
                }
                for h in self.hits
            ],
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_run_receipt(
    task: str,
    *,
    source_id: str,
    config: dict[str, Any],
    stage_receipts: list[StageReceipt],
    total_candidates: int,
    ts: str,
) -> RunReceipt:
    """Compose the run receipt's bound inputs from the per-hit stage receipts."""
    hits = [
        {
            "id": r.id,
            "anchor": r.anchor,
            "path": r.path,
            "rrf_sources": r.rrf_sources,
            "score": r.score,
            "decision": r.decision,
            "reason": r.reason,
            "tokens": r.tokens,
        }
        for r in stage_receipts
    ]
    kept_ids = [r.id for r in stage_receipts if r.decision == "kept"]
    dropped = [{"id": r.id, "reason": r.reason} for r in stage_receipts if r.decision == "dropped"]
    return RunReceipt(
        source_id=source_id,
        task=task,
        config=config,
        hits=hits,
        kept_ids=kept_ids,
        dropped=dropped,
        total_candidates=total_candidates,
        ts=ts,
    )


def summary_line(rr: RunReceipt) -> str:
    """The one-line human summary journaled as the entry ``content`` (non-empty)."""
    return (
        f"answer source={rr.source_id} task={rr.task!r} "
        f"kept={len(rr.kept_ids)} dropped={len(rr.dropped)} "
        f"candidates={rr.total_candidates} sources={rr.all_sources()}"
    )


def bind_and_journal(journal: Any, rr: RunReceipt) -> RunReceipt:
    """Journal the receipt as one chained ``sag.run`` entry, then stamp the chain coordinates.

    ``journal`` is a ``SagJournal`` opened with ``sag.run`` among its declared kinds. After the
    single ``remember`` (one atomic append), reads back ``verify()`` + ``head_hash()`` so the
    returned receipt proves the answer is on the tamper-evident chain.
    """
    res = journal.remember(
        summary_line(rr),
        kind=rr.kind,
        tags=rr.tags(),
        metadata=rr.bound_metadata(),
    )
    verdict = journal.verify()
    rr.seq = res.get("seq")
    rr.row_hash = res.get("row_hash")
    rr.head_hash = journal.head_hash()
    rr.verified = bool(verdict.get("ok"))
    return rr
