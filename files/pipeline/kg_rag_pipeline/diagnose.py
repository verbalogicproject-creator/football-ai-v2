"""Find where a corpus's declaration is missing information the task needs.

THE RULE THIS IMPLEMENTS
------------------------
`docs/design-law.md`: *retrieval improves when you give the system information it did not
have; it does not improve when you rearrange information it already had.* Eight
interventions that added no information produced nothing; three that added information
produced the only established win.

But the law's operative clause is narrower and harder than "declare more":

    Find where the declaration is missing information the task actually needs.

That is a **diagnosis**, not a reflex. This module is that diagnosis. Every check here was
run by hand during the investigation that produced the winning intervention — the
neighbour-confusion measure is what pointed at granularity before a line was written.

COLD AND WARM
-------------
`diagnose()` runs **cold** — corpus only, no queries, no gold. That is deliberate: it is
the state every new engagement starts in, and a diagnosis that requires a query set cannot
be delivered on day one. Supplying `queries`/`gold` adds the retrieval-behaviour checks
that need them.

Each finding carries evidence, a prescription, and — where one can be measured rather than
guessed — a **ceiling**: the best any fix of that class could achieve. A gap without a
ceiling is a claim; a gap with one is a decision.

No model, no network, stdlib only, deterministic.
"""

from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from .declare import DeclaredCorpus

# A finding is worth reporting when acting on it is plausibly worth the reader's time.
# These thresholds are declared, not tuned — each one is stated with its rationale so a
# reviewer can disagree with the number rather than guess at it.
DUPLICATE_JACCARD = 0.60      # above this two nodes are near-restatements lexically
HUB_RATIO = 3.0               # top degree > 3x median => the graph term is a popularity prior
LONG_NODE_RATIO = 4.0         # a node 4x the median length is probably several units fused
NEIGHBOUR_CONFUSION = 0.50    # half or more of rank-1 errors landing on a declared neighbour


@dataclass(frozen=True)
class Finding:
    """One declaration gap: what is missing, how it shows, and what to declare."""

    gap: str
    severity: str                       # high | medium | low
    evidence: str
    prescribe: str
    affects: int = 0                    # queries or nodes implicated
    ceiling: str | None = None          # measured upper bound for fixing this class

    def as_dict(self) -> dict[str, object]:
        return {
            "gap": self.gap,
            "severity": self.severity,
            "evidence": self.evidence,
            "prescribe": self.prescribe,
            "affects": self.affects,
            "ceiling": self.ceiling,
        }


@dataclass
class Diagnosis:
    corpus: str
    mode: str                           # cold | warm
    stats: dict[str, object] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "corpus": self.corpus,
            "mode": self.mode,
            "stats": self.stats,
            "findings": [f.as_dict() for f in self.findings],
        }


_ORDER = {"high": 0, "medium": 1, "low": 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if (a or b) else 0.0


# ── cold checks: corpus only ─────────────────────────────────────────────────

def _check_granularity(corpus: DeclaredCorpus, lengths: dict[str, int]) -> list[Finding]:
    """Does a node contain enumerated structure its declaration never encoded?

    Length is the weak signal — it depends on truncation and on how verbose the source is.
    The strong signal is **structural**: if a node's own text carries several enumerated
    markers, the author of the source drew boundaries the corpus then threw away. That is
    the exact shape of the gap that cost this project its largest measured win: one node
    held 68 numbered definitions, and a retriever cannot rank a unit that is not a unit.

    Deliberately looks for the boundaries the SOURCE already declares — not boundaries we
    invent — which is why it survives truncation and generalises past this corpus.
    """
    import re

    # (1) (a) (iv) on their own, and "1." / "2." paragraph openers
    marker = re.compile(r"(?:^|\s)\((?:\d{1,3}|[a-z]|[ivxl]{1,4})\)(?=\s)|(?:^|\s)\d{1,2}\.\s")
    fused: dict[str, int] = {}
    for nid, text in corpus.nodes.items():
        hits = len(marker.findall(text))
        if hits >= 3:                       # one or two markers is a cross-reference, not structure
            fused[nid] = hits
    if not fused:
        return []

    worst = max(fused, key=lambda n: fused[n])
    med = statistics.median(lengths.values()) if lengths else 0
    return [Finding(
        gap="under-declared granularity",
        severity="high" if len(fused) > len(corpus.nodes) * 0.20 else "medium",
        evidence=(f"{len(fused)} of {len(corpus.nodes)} node(s) contain enumerated structure "
                  f"their declaration does not encode — {worst!r} carries {fused[worst]} "
                  f"markers in one node (median node length {med:.0f} tokens). The source "
                  "drew those boundaries; the corpus discarded them."),
        prescribe=("declare the sub-units, splitting on the structure the source already "
                   "has (numbered paragraphs, lettered points, sections). A retriever cannot "
                   "rank a unit that was never declared."),
        affects=len(fused),
    )]


def _check_duplicates(corpus: DeclaredCorpus, toks: dict[str, set[str]]) -> list[Finding]:
    """Near-identical vocabulary means lexical scoring cannot separate the pair.

    This is the cost fine granularity introduces: more units, each shorter, many sharing a
    common phrase. Only a signal carrying *meaning* — declared dimensions — separates them.
    """
    ids = list(toks)
    pairs = 0
    example: tuple[str, str, float] | None = None
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            j = _jaccard(toks[a], toks[b])
            if j >= DUPLICATE_JACCARD:
                pairs += 1
                if example is None or j > example[2]:
                    example = (a, b, j)
    if not pairs:
        return []
    a, b, j = example  # type: ignore[misc]
    return [Finding(
        gap="lexically near-identical units",
        severity="high" if pairs > len(ids) * 0.10 else "medium",
        evidence=(f"{pairs} node pair(s) share ≥{DUPLICATE_JACCARD:.0%} of their vocabulary "
                  f"(worst: {a!r} vs {b!r} at {j:.0%})."),
        prescribe=("declare dimensions (the α leg). BM25 cannot prefer the node that "
                   "*defines* a term over the many that merely mention it; a declared "
                   "attribute can, and it is scored at ingest so query time stays $0."),
        affects=pairs,
    )]


def _check_edges(corpus: DeclaredCorpus) -> list[Finding]:
    """Is the graph term carrying information, or is it a popularity prior?"""
    out: list[Finding] = []
    degrees = corpus.degree or {}
    isolated = [n for n in corpus.nodes if degrees.get(n, 0) == 0]
    if isolated:
        out.append(Finding(
            gap="nodes with no declared relations",
            severity="medium",
            evidence=f"{len(isolated)} of {len(corpus.nodes)} nodes have degree 0 — the "
                     "graph term contributes exactly nothing for them.",
            prescribe="declare edges for them, or accept that they are lexical-only.",
            affects=len(isolated),
        ))

    values = sorted(degrees.values(), reverse=True)
    if len(values) >= 4 and values[0] > 0:
        med = statistics.median(values) or 1
        if values[0] > med * HUB_RATIO:
            hub = max(degrees, key=lambda n: degrees[n])
            out.append(Finding(
                gap="graph term is degree-dominated",
                severity="medium",
                evidence=(f"top degree {values[0]} vs median {med:g} ({hub!r}). The graph "
                          "boost is then largely a popularity prior — it ranks well-connected "
                          "nodes, which generalises only as far as popularity predicts "
                          "relevance on THIS corpus."),
                prescribe=("measure whether degree predicts relevance here before trusting γ. "
                           "If it does, keep it and record the dependency; if it does not, "
                           "lower γ for this project. This is a per-corpus property, not a "
                           "defect to correct globally."),
                affects=len(corpus.nodes),
            ))
    return out


def _check_vocabulary(toks: dict[str, set[str]]) -> list[Finding]:
    """If every node draws on the same vocabulary, BM25 saturates and cannot discriminate."""
    if len(toks) < 4:
        return []
    df: Counter[str] = Counter()
    for t in toks.values():
        df.update(t)
    n = len(toks)
    ubiquitous = [w for w, c in df.items() if c >= n * 0.5]
    share = len(ubiquitous) / len(df) if df else 0.0
    if share < 0.02:
        return []
    return [Finding(
        gap="vocabulary shared across the corpus",
        severity="high" if share > 0.05 else "medium",
        evidence=(f"{len(ubiquitous)} term(s) appear in ≥50% of nodes ({share:.1%} of the "
                  "vocabulary). Documents that talk alike cannot be told apart by the words "
                  "they use."),
        prescribe=("declare dimensions, or declare finer units so each carries distinctive "
                   "vocabulary. Re-weighting lexical against structural will not help — both "
                   "signals see the same shared terms."),
        affects=len(ubiquitous),
    )]


# ── warm checks: need queries + gold ─────────────────────────────────────────

def _check_neighbour_confusion(
    corpus: DeclaredCorpus,
    queries: Mapping[str, str],
    gold: Mapping[str, Sequence[str]],
) -> list[Finding]:
    """THE diagnostic that found the winning intervention.

    If the wrong top-1 is usually a *declared neighbour* of the right one, the system is
    finding the right region and losing the right node — and no re-weighting can fix it,
    because neighbours share vocabulary by construction and are explicitly linked.
    """
    from .retrieve import rank

    errors = 0
    neighbours = 0
    for qid, q in queries.items():
        ranked = [h.node_id for h in rank(corpus, q, limit=1)]
        if not ranked or ranked[0] in gold.get(qid, []):
            continue
        errors += 1
        if any(ranked[0] in corpus.neighbours(g) for g in gold.get(qid, [])):
            neighbours += 1
    if not errors or neighbours / errors < NEIGHBOUR_CONFUSION:
        return []
    return [Finding(
        gap="co-topical confusion at rank 1",
        severity="high",
        evidence=(f"{neighbours} of {errors} rank-1 errors land on a DECLARED NEIGHBOUR of "
                  "the correct node. The right region is found; the right node is lost."),
        prescribe=("declare finer units, or declare dimensions. Do NOT re-weight: lexical "
                   "and structural signals both see neighbours as similar by construction, "
                   "so no ratio over the two can separate them."),
        affects=errors,
    )]


def _check_reachability(
    corpus: DeclaredCorpus,
    queries: Mapping[str, str],
    gold: Mapping[str, Sequence[str]],
) -> tuple[list[Finding], dict[str, object]]:
    """Split the gap into what ranking could fix and what only more content can."""
    depth = min(10, len(corpus.nodes))
    from .retrieve import rank
    ranked = {q: [h.node_id for h in rank(corpus, t, limit=depth)] for q, t in queries.items()}
    n = len(queries) or 1

    def recall(k: int) -> float:
        return sum(1 for q in queries if set(ranked[q][:k]) & set(gold.get(q, []))) / n

    curve = {f"@{k}": round(recall(k), 4) for k in (1, 3, 5, depth) if k <= depth}
    unreachable = [q for q in queries if not set(ranked[q][:5]) & set(gold.get(q, []))]

    findings: list[Finding] = []
    at1, at3 = recall(1), recall(3)
    if at3 - at1 > 0.05:
        findings.append(Finding(
            gap="ranking headroom at the top",
            severity="high" if at3 - at1 > 0.20 else "medium",
            evidence=(f"recall@1 is {at1:.4f} but recall@3 is {at3:.4f} — the correct answer "
                      f"is already retrieved for {round(at3 * n)} of {n} queries and merely "
                      "ranked below first."),
            prescribe=("add a discriminator that carries new information (declared "
                       "dimensions), not another weighting of the signals already present."),
            affects=round((at3 - at1) * n),
            ceiling=f"perfect discrimination over top-3 would give recall@1 = {at3:.4f} "
                    f"(+{at3 - at1:.4f}, {round((at3 - at1) * n)} queries)",
        ))
    if unreachable:
        findings.append(Finding(
            gap="content not reachable at any rank",
            severity="high",
            evidence=(f"{len(unreachable)} quer(y/ies) never surface a correct node in the "
                      f"top 5: {', '.join(sorted(unreachable)[:5])}"
                      f"{' …' if len(unreachable) > 5 else ''}. No reranker can fix these."),
            prescribe=("check the corpus actually contains the answer, and that the gold "
                       "labels are right. If both hold, the units are wrong — the content "
                       "exists but is not declared where the query can reach it."),
            affects=len(unreachable),
        ))
    return findings, {"recall_curve": curve, "unreachable": sorted(unreachable)}


def diagnose(
    corpus: DeclaredCorpus,
    *,
    queries: Mapping[str, str] | None = None,
    gold: Mapping[str, Sequence[str]] | None = None,
) -> Diagnosis:
    """Report where this corpus's declaration is missing information the task needs.

    Runs **cold** with a corpus alone — the state a new engagement starts in. Pass
    ``queries`` and ``gold`` together to add the retrieval-behaviour checks.
    """
    from .retrieve import _tokens
    toks = {nid: set(_tokens(text)) for nid, text in corpus.nodes.items()}
    lengths = {nid: len(_tokens(text)) for nid, text in corpus.nodes.items()}
    warm = bool(queries and gold)

    report = Diagnosis(corpus=corpus.name, mode="warm" if warm else "cold")
    report.stats = {
        "nodes": len(corpus.nodes),
        "edges": len(corpus.edges),
        "relations": len({e.relation for e in corpus.edges}),
        "median_tokens": round(statistics.median(lengths.values())) if lengths else 0,
        "isolated_nodes": sum(1 for n in corpus.nodes if corpus.degree.get(n, 0) == 0),
    }

    findings: list[Finding] = []
    findings += _check_granularity(corpus, lengths)
    findings += _check_duplicates(corpus, toks)
    findings += _check_edges(corpus)
    findings += _check_vocabulary(toks)

    if warm:
        findings += _check_neighbour_confusion(corpus, queries, gold)  # type: ignore[arg-type]
        reach, stats = _check_reachability(corpus, queries, gold)      # type: ignore[arg-type]
        findings += reach
        report.stats.update(stats)

    report.findings = sorted(findings, key=lambda f: (_ORDER[f.severity], -f.affects))
    return report
