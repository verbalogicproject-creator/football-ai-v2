"""Layer 1 — base validity. The input contract, and nothing more.

The gate is deliberately corpus-agnostic and pipeline-agnostic: it consumes *rankings*,
not documents, embeddings, or a retrieval engine. Anything that can produce "for each
query, an ordered list of item ids" can be screened — which is why this tool outlives
any particular pipeline it is pointed at.

    Rankings = {query_id: [item_id, ...]}    ordered best-first
    Gold     = {query_id: [acceptable_item_id, ...]}
    Contexts = {query_id: [context_tag, ...]}
    Nuisance = {item_id: number}             e.g. graph degree / popularity
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence

Rankings = Mapping[str, Sequence[str]]
Gold = Mapping[str, Sequence[str]]
Contexts = Mapping[str, Sequence[str]]
Nuisance = Mapping[str, float]


class InvalidSignal(ValueError):
    """Raised when a ranking set cannot be screened at all (layer 1 refusal)."""


@dataclass(frozen=True)
class SignalReport:
    """What layer 1 found. ``ok`` False means: refuse, do not proceed to layers 2-6."""

    ok: bool
    n_queries: int
    n_items: int
    shared_queries: int
    issues: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "n_queries": self.n_queries,
            "n_items": self.n_items,
            "shared_queries": self.shared_queries,
            "issues": list(self.issues),
        }


def validate(candidate: Rankings, base: Rankings, *, min_queries: int = 2) -> SignalReport:
    """Check the two ranking sets are comparable before any statistic is computed.

    A silent mismatch here (different query sets, empty rankings, duplicate ids) would
    produce a confident-looking correlation over incomparable inputs — the exact failure
    mode this tool exists to prevent, so it refuses loudly instead.
    """
    issues: list[str] = []
    shared = sorted(set(candidate) & set(base))

    if not candidate:
        issues.append("candidate rankings are empty")
    if not base:
        issues.append("base rankings are empty")
    if not shared:
        issues.append("candidate and base share no query ids — nothing is comparable")
    else:
        only_c = len(set(candidate) - set(base))
        only_b = len(set(base) - set(candidate))
        if only_c or only_b:
            issues.append(
                f"query sets differ (candidate-only={only_c}, base-only={only_b}); "
                f"screening the {len(shared)} shared queries only"
            )
        if len(shared) < min_queries:
            issues.append(f"only {len(shared)} shared queries; need >= {min_queries}")

    for name, rk in (("candidate", candidate), ("base", base)):
        for qid in list(rk)[:  # scan all, but report at most a few
                          len(rk)]:
            row = rk[qid]
            if not row:
                issues.append(f"{name}[{qid}] is an empty ranking")
                break
            if len(set(row)) != len(row):
                issues.append(f"{name}[{qid}] contains duplicate item ids")
                break

    items: set[str] = set()
    for rk in (candidate, base):
        for row in rk.values():
            items.update(row)

    fatal = [i for i in issues if "share no query" in i or "empty" in i or "need >=" in i]
    return SignalReport(
        ok=not fatal,
        n_queries=len(shared),
        n_items=len(items),
        shared_queries=len(shared),
        issues=issues,
    )


def hits(rankings: Rankings, gold: Gold, *, k: int = 10) -> dict[str, bool]:
    """Per-query hit@k — the paired outcome vector the statistics layer consumes."""
    out: dict[str, bool] = {}
    for qid, row in rankings.items():
        want = set(gold.get(qid, ()))
        out[qid] = any(item in want for item in list(row)[:k])
    return out


def recall_at_k(rankings: Rankings, gold: Gold, *, k: int = 10) -> float:
    h = hits(rankings, gold, k=k)
    return (sum(1 for v in h.values() if v) / len(h)) if h else 0.0
