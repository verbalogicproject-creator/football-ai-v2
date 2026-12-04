"""Retrieve + rank — the shared retrieval core, consumed from ``declared_core``.

Both shipped instances do the identical thing: run ``declared_core.hybrid_query``
(BM25 + structural expansion + optional dense, intent-weighted RRF) and read hits in
fused-score order. This module is that call plus the exact ``_score`` re-sort both
instances use (``rrf_score`` on a small corpus, ``weighted_score`` on a large one).
Retrieval math is **not re-authored here** — it lives in the vendored engine.
"""

from __future__ import annotations

from typing import Any

from declared_core import HybridResult, hybrid_query

from .ingest import CorpusHandle

# Scorer internals declared_core attaches to hits; stripped by :func:`project`.
_RESERVED = ("_text", "_tags")


def score(hit: dict[str, Any]) -> float:
    """The fused relevance of a hit: RRF on a small corpus, weighted-sum on a large one."""
    return float(hit.get("rrf_score") or hit.get("weighted_score") or 0.0)


def retrieve_ranked(
    handle: CorpusHandle,
    task: str,
    *,
    limit: int = 25,
    dense: Any | None = None,
    use_intent: bool = True,
) -> tuple[HybridResult, list[dict[str, Any]]]:
    """Run the vendored hybrid query over ``handle`` and return ``(result, ranked hits)``.

    ``hybrid_query`` already returns hits in fused-score order; the re-sort is stable and
    a no-op for correct inputs — it is here so the engine's ordering is explicit and does
    not silently depend on the fusion module's internal ordering.
    """
    result = hybrid_query(task, handle.schema, handle.conn, limit=limit, dense=dense, use_intent=use_intent)
    ranked = sorted(result.hits, key=score, reverse=True)
    return result, ranked


def project(hit: dict[str, Any], *, verbose: bool = False) -> dict[str, Any]:
    """Strip engine-internal fields from a hit for emission.

    Matches ``FrontmatterRAG._project`` (and ``SagJournal._project``): drop the reserved
    ``_text``/``_tags`` always, and ``dimensions``/``body`` unless ``verbose`` — so the
    engine's grep-style output is byte-identical to the instance's.
    """
    out = {k: v for k, v in hit.items() if k not in _RESERVED}
    if not verbose:
        out.pop("dimensions", None)
        out.pop("body", None)
    return out
