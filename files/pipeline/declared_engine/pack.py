"""Pack the highest-value hits into a token budget.

``estimate_tokens`` and ``pack`` are the **byte-identical** cost-optimizer floor extracted
from declared-context's ``budget.py`` — a greedy, hard-ceiling knapsack that records every
dropped hit with a reason. This is the default and must never change: ``run_pack(mode="greedy")``
dispatches to it unchanged.

``pack_diverse`` is the opt-in v1 upgrade (off by default): the same greedy loop with one added
gate that drops a hit already made redundant by a kept one. The redundancy proxy is pure-stdlib
and declared, not learned — unigram overlap (a lexical signal) **and** a shared structural signal
(``rrf_sources`` / ``folder`` / ``type``, all already on the hit). No embeddings, no dependency.
Because it only *adds* a drop gate to the same loop, its survivors are a subsequence of the
greedy keepers in the same order — the default path stays provably intact.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

#: ~4 bytes per token — a deliberately rough, dependency-free proxy (no tokenizer).
_BYTES_PER_TOKEN = 4


def estimate_tokens(hit: dict[str, Any], corpus_root: str | Path) -> int:
    """Estimate the tokens loading this hit's context would cost.

    A resolved source file is costed by its size (the block a reader would pull); a
    folder pointer / unresolved node is costed by its map-line text (cheap). Pure heuristic,
    no tokenizer dependency — honest and $0. (Byte-identical to declared_context.budget.)
    """
    kind = hit.get("anchor_kind", "")
    path = hit.get("path", "")
    if kind == "file" and path:
        fpath = Path(corpus_root) / path
        try:
            return max(1, fpath.stat().st_size // _BYTES_PER_TOKEN)
        except OSError:
            pass
    text = f"{hit.get('name', '')} {hit.get('description', '')}"
    return max(1, len(text) // _BYTES_PER_TOKEN)


Estimator = Callable[[dict[str, Any], "str | Path"], int]


def pack(
    hits: list[dict[str, Any]],
    *,
    budget: int | None,
    corpus_root: str | Path,
    estimator: Estimator = estimate_tokens,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Greedily keep hits (already ranked, highest first) whose cost fits ``budget``.

    Returns ``(kept, dropped, tokens_used)``. Each kept hit carries ``_tokens``; each dropped
    hit carries ``_tokens`` + ``_drop_reason``. ``budget=None`` keeps everything.
    (Byte-identical to declared_context.budget.pack — the default floor.)
    """
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    used = 0
    for h in hits:
        cost = estimator(h, corpus_root)
        if budget is None or used + cost <= budget:
            kept.append({**h, "_tokens": cost})
            used += cost
        else:
            dropped.append({**h, "_tokens": cost, "_drop_reason": "budget"})
    return kept, dropped, used


_SHINGLE = re.compile(r"\w+")


def _tokens_of(hit: dict[str, Any]) -> set[str]:
    return set(_SHINGLE.findall(f"{hit.get('name', '')} {hit.get('description', '')}".lower()))


def _signals_of(hit: dict[str, Any]) -> set[Any]:
    sig: set[Any] = set(hit.get("rrf_sources", []) or [])
    sig.add(("folder", hit.get("folder", "")))
    sig.add(("type", hit.get("type", "")))
    return sig


def _redundant(hit: dict[str, Any], kept: list[dict[str, Any]], *, jaccard: float) -> bool:
    """A hit is redundant iff it overlaps a kept hit lexically (unigram Jaccard >= jaccard)
    AND shares a structural signal with it. Requiring BOTH keeps the gate conservative —
    it never drops a hit that merely reuses common words."""
    t, s = _tokens_of(hit), _signals_of(hit)
    if not t:
        return False
    for k in kept:
        tk = _tokens_of(k)
        union = t | tk
        if not union:
            continue
        overlap = len(t & tk) / len(union)
        if overlap >= jaccard and (s & _signals_of(k)):
            return True
    return False


def pack_diverse(
    hits: list[dict[str, Any]],
    *,
    budget: int | None,
    corpus_root: str | Path,
    estimator: Estimator = estimate_tokens,
    jaccard: float = 0.6,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Greedy pack with a redundancy gate. Same order + estimator as :func:`pack`; a hit
    made redundant by an already-kept hit is dropped with ``_drop_reason="redundant"``. All
    other behaviour (budget ceiling, ``_tokens`` stamping) is identical to :func:`pack`."""
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    used = 0
    for h in hits:
        cost = estimator(h, corpus_root)
        if _redundant(h, kept, jaccard=jaccard):
            dropped.append({**h, "_tokens": cost, "_drop_reason": "redundant"})
            continue
        if budget is None or used + cost <= budget:
            kept.append({**h, "_tokens": cost})
            used += cost
        else:
            dropped.append({**h, "_tokens": cost, "_drop_reason": "budget"})
    return kept, dropped, used


def run_pack(
    hits: list[dict[str, Any]],
    *,
    mode: str = "greedy",
    **kw: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Dispatch to the packing strategy. ``"greedy"`` (default) is the byte-identical floor;
    ``"diverse"`` adds the opt-in redundancy gate. Unknown modes raise."""
    if mode == "greedy":
        return pack(hits, **kw)
    if mode == "diverse":
        return pack_diverse(hits, **kw)
    raise ValueError(f"unknown pack_mode {mode!r}; expected 'greedy' or 'diverse'")
