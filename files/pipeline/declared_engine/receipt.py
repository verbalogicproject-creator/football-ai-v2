"""Per-hit provenance — the declared boundary, unified across both instances.

declared-grep's ``Receipt`` and declared-context's ``LoadReceipt`` are the same shape with
different field subsets. :class:`StageReceipt` is their union: one record per emitted or
dropped hit carrying the retrieval provenance (``rrf_sources``), the anchor/path to pull,
the score, the token cost, and the keep/drop decision + reason.

The boundary is ``events -> refuse-to-pretend``, **all-or-nothing on kept hits**: if any hit
the engine would *emit* (keep) cannot be traced back to a declared anchor + a retrieval
signal, :func:`build_stage_receipts` raises :class:`UntraceableRun` and the caller journals
nothing. Dropped hits are recorded as-is (they were never emitted).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


class UntraceableRun(ValueError):
    """A kept hit lacks the provenance required to emit it. The boundary refuses."""


@dataclass
class StageReceipt:
    id: str
    task: str
    anchor: str
    path: str
    title: str
    rrf_sources: list[str]
    score: float
    tokens: int
    decision: str  # "kept" | "dropped"
    reason: str  # "" when kept; e.g. "budget" / "redundant" when dropped
    ts: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def provenance(hit: dict[str, Any], *, strict_sources: bool = False) -> list[str]:
    """The retrieval signals that surfaced a hit.

    Prefer the labelled ``rrf_sources``. On the large-corpus weighted-sum path fusion
    attaches no labels, so ``weighted`` is itself a traceable signal — unless
    ``strict_sources`` (declared-grep's stricter boundary), which requires real labels.
    """
    sources = hit.get("rrf_sources")
    if sources:
        return list(sources)
    if not strict_sources and hit.get("weighted_score") is not None:
        return ["weighted"]
    return []


def trace(task: str, hit: dict[str, Any], decision: str, ts: str, *, strict_sources: bool = False) -> StageReceipt:
    """Build one :class:`StageReceipt`, refusing an untraceable KEPT hit."""
    anchor = hit.get("anchor") or hit.get("path") or ""
    sources = provenance(hit, strict_sources=strict_sources)
    if decision == "kept" and (not anchor or not sources):
        raise UntraceableRun(
            f"refusing to emit context without provenance "
            f"(anchor={anchor!r}, rrf_sources={sources!r})"
        )
    title = hit.get("title") or hit.get("name") or (Path(anchor).name if anchor else "")
    score = float(hit.get("rrf_score") or hit.get("weighted_score") or 0.0)
    return StageReceipt(
        id=str(hit.get("id") or anchor or hit.get("path") or ""),
        task=task,
        anchor=anchor,
        path=hit.get("path", ""),
        title=title,
        rrf_sources=sources,
        score=score,
        tokens=int(hit.get("_tokens", 0)),
        decision=decision,
        reason=hit.get("_drop_reason", ""),
        ts=ts,
    )


def build_stage_receipts(
    task: str,
    kept: list[dict[str, Any]],
    dropped: list[dict[str, Any]],
    *,
    ts: str,
    strict_sources: bool = False,
) -> list[StageReceipt]:
    """Receipts for a run. Raises :class:`UntraceableRun` on the first untraceable KEPT hit
    — the emit boundary is all-or-nothing. Dropped hits are recorded as-is. Raising here,
    before any journaling, is what keeps refuse-to-pretend atomic (no partial audit record)."""
    out = [trace(task, h, "kept", ts, strict_sources=strict_sources) for h in kept]
    for h in dropped:
        out.append(trace(task, h, "dropped", ts, strict_sources=strict_sources))
    return out


def write_jsonl(receipts: list[StageReceipt], log_path: str | Path) -> None:
    """Append receipts to a JSONL provenance log — the always-available $0 floor."""
    log = Path(log_path)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        for r in receipts:
            f.write(json.dumps(r.to_dict(), ensure_ascii=False) + "\n")
