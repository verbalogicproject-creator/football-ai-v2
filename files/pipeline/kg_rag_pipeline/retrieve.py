"""L3 + L5 — retrieve over the declared corpus, and receipt the answer.

This module docstring used to open *"There is no retrieval engine in this module, and that
is deliberate."* **That was false when it was written.** Directly below it sat `_bm25`,
`_graph_boost` and a fusion loop — a hand-written scorer, which is exactly the thing Plan #5
named as its own trap #1: *"do NOT write a 5th retrieval engine."* The docstring described
the intention; the code did the opposite; and nothing reconciled them for two plans.

**Phase D2 makes the sentence true.** Ranking now delegates to `declared_core.hybrid_query`,
the engine the fleet maintains. See `docs/engine-decision-2026-07-25.md` for why, and for
the measurement that refused to justify a preference either way — neither engine was
established as better, so the guardrail decided.

The hand-written scorer is still in the file, behind `engine="hand_written"`, and that is
deliberate too: it is the A arm the owed re-measurements are measured against. Deleting it
before they land would make them unmeasurable. See `ENGINES`.

What this module still adds is the declared-graph term the engine cannot supply for itself:
the corpus's hand-declared edges, projected onto the retrieval surface as a tag array so the
structural hop traverses them. Everything else is delegated.
"""

from __future__ import annotations

import json as _json
import math
import re
import sqlite3 as _sqlite3
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Mapping, Sequence

from declared_core import hybrid_query as _hybrid_query
from declared_core.schema import CorpusSchema as _CorpusSchema
from declared_core.schema import SourceTable as _SourceTable
from declared_core.store import install_fts as _install_fts

from .declare import DeclaredCorpus

@dataclass(frozen=True)
class FusionWeights:
    """How much each signal contributes — a **declaration**, carried, not a global.

    These were module-level mutable constants, which made the most obvious thing you could
    do with this package `retrieve.GAMMA = 0.3`. That is precisely the wrong affordance:
    eight interventions that re-weighted signals produced no detectable effect, while three
    that added declared information produced the program's only established win
    (`docs/design-law.md`). An API should make the move that works easier than the move
    that doesn't.

    Carrying them also makes per-project fitting possible at all. `kg-rag fit` must
    *produce* a weights object for a corpus; it cannot monkey-patch a module and call the
    result a deliverable. And because the object is declared, it can be journalled with the
    answer it produced — so a receipt says which weights were in force, rather than leaving
    a reader to assume the defaults.

    ``alpha`` is reserved for corpora that declare dimensions; where none are declared it
    contributes nothing and beta/gamma carry the ranking.

    Per the NLKE framing these are **per-project**, not universal — the right ratio is a
    property of a corpus, fitted and gated, never inherited on faith.
    """

    alpha: float = 0.40      # declared dimensions
    beta: float = 0.45       # lexical / BM25
    gamma: float = 0.15      # declared graph
    label: str = "fleet-default"

    def as_dict(self) -> dict[str, object]:
        # Float-free: journal payloads refuse raw floats (cross-language hash parity).
        return {
            "label": self.label,
            "alpha": f"{self.alpha:.6f}",
            "beta": f"{self.beta:.6f}",
            "gamma": f"{self.gamma:.6f}",
        }

    def without_graph(self) -> "FusionWeights":
        """The ablation the harnesses need — lexical only, stated rather than monkey-patched."""
        return FusionWeights(self.alpha, self.beta, 0.0, f"{self.label}+no-graph")


DEFAULT_WEIGHTS = FusionWeights()


@dataclass(frozen=True)
class Hit:
    """One ranked result with the provenance of *why* it ranked."""

    node_id: str
    score: float
    lexical: float
    graph: float
    sources: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "node_id": self.node_id,
            "score": f"{self.score:.6f}",
            "lexical": f"{self.lexical:.6f}",
            "graph": f"{self.graph:.6f}",
            "sources": list(self.sources),
        }


@dataclass(frozen=True)
class Answer:
    """Ranked hits plus the receipt that makes them checkable."""

    task: str
    hits: tuple[Hit, ...]
    corpus: str
    receipt: Mapping[str, object] = field(default_factory=dict)

    def ranking(self) -> list[str]:
        """Just the ids, best first — the shape `mud_detection` consumes."""
        return [h.node_id for h in self.hits]

    def as_dict(self) -> dict[str, object]:
        return {
            "task": self.task,
            "corpus": self.corpus,
            "hits": [h.as_dict() for h in self.hits],
            "receipt": dict(self.receipt),
        }


# A legal citation is the one place where this text is not natural language: the whole
# meaning sits in punctuation the tokeniser throws away. "Article 53(1)(a)" and
# "Article 53(1)(b)" reduce to four tokens differing by a single ultra-common character,
# so the sub-clause — the entire point of the citation — cannot discriminate. Emitting the
# citation as one atomic token restores it. Measured +0.0333 recall@1 on the sub-article
# corpus and exactly 0 on the article corpus, which is the expected shape: article-level
# nodes carry no sub-clause citations to discriminate on.
_CITATION = re.compile(r"(article|annex)\s*([0-9ivxl]+)\s*((?:\(\s*[0-9a-z]+\s*\))+)", re.I)


def _tokens(text: str) -> list[str]:
    tokens = [t for t in "".join(c.lower() if c.isalnum() else " " for c in text).split() if t]
    for match in _CITATION.finditer(text or ""):
        parts = re.findall(r"[0-9a-z]+", match.group(3), re.I)
        tokens.append("cite:" + match.group(2).lower() + "_" + "_".join(p.lower() for p in parts))
    return tokens


def _bm25(corpus: DeclaredCorpus, query: str, *, k1: float = 1.5, b: float = 0.75) -> dict[str, float]:
    """Okapi BM25 over the declared node texts. Deterministic, stdlib, no index build."""
    docs = {nid: _tokens(text) for nid, text in corpus.nodes.items()}
    lengths = {nid: len(toks) for nid, toks in docs.items()}
    avgdl = (sum(lengths.values()) / len(lengths)) if lengths else 0.0
    n_docs = len(docs)

    df: Counter[str] = Counter()
    for toks in docs.values():
        df.update(set(toks))

    scores: dict[str, float] = {nid: 0.0 for nid in docs}
    for term in _tokens(query):
        if term not in df:
            continue
        idf = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
        for nid, toks in docs.items():
            tf = toks.count(term)
            if not tf:
                continue
            dl = lengths[nid] or 1
            scores[nid] += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avgdl))
    return scores


def _graph_boost(corpus: DeclaredCorpus, seeds: Mapping[str, float]) -> dict[str, float]:
    """Propagate lexical mass one declared hop.

    Deliberately ONE hop, and deliberately edge-weighted rather than degree-weighted. A
    degree-weighted term ranks by popularity, which is the exact nuisance-correlated
    failure the L7 interference layer exists to catch — a signal that looks like relevance
    on the set you tuned it against and generalises only as far as popularity predicts
    relevance. Propagating *matched* mass instead means a node lifts its neighbours only
    when the query actually hit it.
    """
    boost: dict[str, float] = {nid: 0.0 for nid in corpus.nodes}
    if not seeds:
        return boost
    top = max(seeds.values()) or 1.0
    for edge in corpus.edges:
        for src, tgt in ((edge.source, edge.target), (edge.target, edge.source)):
            mass = seeds.get(src, 0.0)
            if mass > 0:
                boost[tgt] += (mass / top) * edge.confidence
    return boost


def _normalise(scores: Mapping[str, float]) -> dict[str, float]:
    top = max(scores.values(), default=0.0)
    return {k: (v / top if top else 0.0) for k, v in scores.items()}


@dataclass(frozen=True)
class MergedHit:
    """One parent document, anchored to the provision that actually matched.

    Fine granularity and coarse coverage are not competing options — they answer different
    halves of the same question. *Which provision applies?* wants the finest unit declared.
    *What else is relevant?* wants breadth across documents. Matching fine and returning
    coarse gives both: the anchor keeps the citation precise, the parent keeps the coverage
    wide.
    """

    parent: str
    anchor: str                 # the best-ranked child — the provision to cite
    score: float
    covered: int                # how many children of this parent were collapsed
    sources: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "parent": self.parent,
            "anchor": self.anchor,
            "score": f"{self.score:.6f}",
            "covered": self.covered,
            "sources": list(self.sources),
        }


def merge_to_parent(
    hits: Sequence[Hit],
    parent_of: Mapping[str, str] | Callable[[str], str],
    *,
    limit: int | None = None,
) -> list[MergedHit]:
    """Collapse hits sharing a parent, keeping the best-ranked child as the anchor.

    **Merge before slicing.** Splitting a 12-article corpus into 168 provisions measurably
    lifted recall@1 (+0.3000, `SYNTHESIS`) but cost the tail: top-5 of 168 provisions can
    be five paragraphs of the *same* article, covering one document where article-level
    retrieval covered five. Slicing first and merging after would return fewer than k and
    keep the loss; merging first restores the breadth without giving back the precision.

    This is the same discipline as ranking the whole corpus before slicing — a cut applied
    at the wrong moment silently changes what is being measured.
    """
    resolve = parent_of if callable(parent_of) else (lambda n: parent_of.get(n, n))

    best: dict[str, MergedHit] = {}
    for hit in hits:                       # already ordered best-first
        parent = resolve(hit.node_id)
        current = best.get(parent)
        if current is None:
            best[parent] = MergedHit(parent, hit.node_id, hit.score, 1, hit.sources)
        else:
            # keep the first (best-ranked) anchor; count the rest as coverage, and union
            # the signals so provenance reflects everything that contributed to the parent
            best[parent] = MergedHit(
                parent, current.anchor, current.score, current.covered + 1,
                tuple(dict.fromkeys(current.sources + hit.sources)),
            )

    merged = sorted(best.values(), key=lambda m: (-m.score, m.parent))
    return merged[:limit] if limit else merged


#: The declared corpus expressed as `declared_core` expects it. ``neighbours`` carries the
#: declared graph as a tag array so the structural hop sees the same edges the hand-written
#: scorer propagates through — otherwise the two engines would be given different
#: information and a comparison between them would measure the corpus, not the scorer.
#:
#: Moved here from `tools/compare_engines.py` in Phase D2. A tool is the wrong home for the
#: mapping between a `DeclaredCorpus` and the engine that ranks it: it made the tool the
#: only thing that could run arm B, so nothing else could.
_CORE_SCHEMA = _CorpusSchema(
    sources=(
        _SourceTable(
            name="provisions",
            id_column="id",
            text_columns=("text",),
            carry_columns=("parent",),
            cluster_columns=("parent",),
            tag_columns=("neighbours",),
        ),
    ),
)

#: One SQLite store per corpus, built once. Keyed by object identity, not content — a
#: `DeclaredCorpus` is frozen, so identity is a sound key and the alternative (hashing every
#: node on every query) would dominate the runtime of a measurement harness.
_STORE_CACHE: dict[int, object] = {}


def _core_store(corpus: DeclaredCorpus):
    """Materialise a declared corpus into SQLite + FTS5 for `hybrid_query`."""
    cached = _STORE_CACHE.get(id(corpus))
    if cached is not None:
        return cached
    conn = _sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE provisions (id TEXT PRIMARY KEY, text TEXT NOT NULL, "
        "parent TEXT, neighbours TEXT DEFAULT '[]')"
    )
    conn.executemany(
        "INSERT INTO provisions (id, text, parent, neighbours) VALUES (?,?,?,?)",
        [
            (nid, text, nid.rsplit("-", 1)[0], _json.dumps(sorted(corpus.neighbours(nid))))
            for nid, text in corpus.nodes.items()
        ],
    )
    conn.commit()
    _install_fts(conn, _CORE_SCHEMA)
    _STORE_CACHE[id(corpus)] = conn
    return conn


def _rank_declared_core(
    corpus: DeclaredCorpus, task: str, w: FusionWeights, *, use_intent: bool, dense=None
) -> list[Hit]:
    """Arm B — the fleet engine. Adopted as the default in Phase D2.

    `hybrid_query` returns only the candidates its legs surfaced, while this function's
    contract is to rank the WHOLE corpus and let the caller slice. Nodes the engine did not
    surface are therefore returned at score 0.0 with no sources, rather than dropped —
    dropping them would silently change `rank`'s meaning depending on which engine ran.
    """
    conn = _core_store(corpus)
    # THE DECLARED WEIGHTS ARE PASSED, NOT DROPPED. `FusionWeights` is this package's
    # carried declaration (Upgrade 2), and `kg-rag fit` must be able to produce one the
    # engine honours. The first version of this function accepted the object and ignored it,
    # because `hybrid_query` had no weights parameter — six tests in this repo caught that,
    # and the parameter was added to the engine rather than the declaration quietly dropped.
    #
    # The mapping is the one the two vocabularies already agree on:
    #     beta  (lexical)             -> bm25
    #     gamma (declared graph)      -> structural
    #     alpha (declared dimensions) -> rules
    #     dense                       -> 0.0; no embedder is configured here
    result = _hybrid_query(
        task, _CORE_SCHEMA, conn, limit=len(corpus.nodes), dense=dense,
        use_intent=use_intent,
        # The dense weight is 0.0 when no index is supplied and 1.0 when one is, so a
        # caller cannot accidentally fuse a leg that returned nothing — declared_core's
        # invariant is that an absent dense index degrades to exactly the lexical result.
        weights=(w.beta, w.gamma, w.alpha, 1.0 if dense is not None else 0.0),
    )
    ranked: dict[str, Hit] = {}
    total = max(len(result.hits), 1)
    for position, item in enumerate(result.hits):
        nid = item.get("id")
        if nid is None:
            continue
        # A fused rank, normalised to [0,1] so `Hit.score` stays comparable across engines.
        score = (total - position) / total
        # Leg provenance comes from the engine's own `rrf_sources`, not inferred from which
        # fields happen to be present — the engine already states which legs contributed, and
        # re-deriving it would be a second, driftable answer to a question already answered.
        #
        # Names are TRANSLATED into this package's vocabulary rather than passed through.
        # `declared_core` says bm25 / structural:<col> / rules / dense; a `Hit` has always
        # said bm25 / declared_graph, and callers and tests read that. `rules` becomes
        # `declared_dimensions`, because the alpha leg is a real contributing signal now and
        # folding it into one of the others would hide it.
        _LEGS = {"bm25": "bm25", "rules": "declared_dimensions", "dense": "dense"}
        contributed = []
        for leg in item.get("rrf_sources") or ():
            name = "declared_graph" if str(leg).startswith("structural") else _LEGS.get(str(leg))
            if name and name not in contributed:
                contributed.append(name)
        # Per-signal MAGNITUDES are not recoverable from a fused result: RRF consumes per-leg
        # ranks and returns one score. Reporting a fabricated split would be worse than
        # reporting none, so `lexical` and `graph` carry 0.0 and `sources` carries the truth —
        # which legs contributed, not how much.
        ranked[nid] = Hit(nid, score, 0.0, 0.0, tuple(contributed) or ("declared_core",))
    for nid in corpus.nodes:
        if nid not in ranked:
            ranked[nid] = Hit(nid, 0.0, 0.0, 0.0, ())
    return list(ranked.values())


#: THE ENGINE. `declared_core` is the fleet engine and the default as of Phase D2;
#: `hand_written` is the scorer this module used to be, kept as the A arm.
#:
#: WHY THE HAND-WRITTEN ONE IS STILL HERE. Plan #5 named "do NOT write a 5th retrieval
#: engine" as its own trap #1, and one was written anyway. It could not be deleted on
#: contrition, because it MEASURED well — `docs/engine-decision-2026-07-25.md` records
#: A 0.7667/0.9000/0.9333 against B 0.6667/0.9667/0.9667, `NOT_ESTABLISHED` at all three
#: cutoffs. Deleting it before the owed re-measurements land would make them unmeasurable:
#: it is the baseline they are measured against.
#:
#: It is scheduled for removal once the three measurements the decision document names as
#: owed — the granularity SYNTHESIS, the multi-granularity merge, and the L4 probe — are
#: re-established on `declared_core`. Until then this flag is the honest state of the repo:
#: one engine chosen, two engines present, and a stated reason for the second.
ENGINES = ("declared_core", "hand_written")
DEFAULT_ENGINE = "declared_core"


def _rank_hand_written(
    corpus: DeclaredCorpus, task: str, w: FusionWeights
) -> list[Hit]:
    """Arm A — the scorer this module shipped before D2. Unchanged."""
    lexical = _normalise(_bm25(corpus, task))
    graph = _normalise(_graph_boost(corpus, lexical))

    hits: list[Hit] = []
    for nid in corpus.nodes:
        lex, gr = lexical.get(nid, 0.0), graph.get(nid, 0.0)
        score = w.beta * lex + w.gamma * gr
        sources = tuple(
            s for s, v in (("bm25", lex), ("declared_graph", gr)) if v > 0.0
        )
        hits.append(Hit(nid, score, lex, gr, sources))
    return hits


def rank(
    corpus: DeclaredCorpus,
    task: str,
    *,
    limit: int | None = None,
    weights: FusionWeights | None = None,
    engine: str | None = None,
    use_intent: bool = False,
    dense=None,
) -> list[Hit]:
    """Rank the whole corpus, then slice.

    The slice happens LAST, on purpose. Capping candidates per-signal before fusion is a
    real bug this project already shipped once: it starves the pool so a node that would
    have won after fusion never reaches it, and it under-reports recall in a way that looks
    like a modest score rather than a broken measurement. Rank everything, then cut.

    ``weights`` is a declared object rather than a module global, so an ablation is stated
    at the call site and can be journalled with the answer it produced.

    ``engine`` selects the scorer; see ``ENGINES``. The default is ``declared_core``, the
    fleet engine, adopted in Phase D2.

    ``dense`` is an optional ``declared_core.DenseIndex``. The fleet engine has fused four
    ranked lists since it was written, and this leg has never been populated in any
    measurement this program holds — which is why ``intent.reallocate_absent`` exists at all.
    Supplying one is the only way a corpus gets a semantic signal.

    ``use_intent`` stays **False** by default, and the reason has changed. The engine
    decision justified it as measured — "routing costs 0.0667 here". Re-measured on the
    deterministic engine (2026-07-27) routing no longer costs anything: it gains 0.0334 at
    k=3 and k=5, discordant (1,0). **That justification is withdrawn.** One flip establishes
    nothing in either direction, so the default stays False as the conservative choice under
    an unestablished comparison — not because a cost was measured. Per-corpus fitting is
    what should set it, which is Phase H.
    """
    w = weights or DEFAULT_WEIGHTS
    name = engine or DEFAULT_ENGINE
    if name not in ENGINES:
        raise ValueError(f"unknown engine {name!r}; declared engines are {ENGINES}")

    if name == "hand_written":
        hits = _rank_hand_written(corpus, task, w)
    else:
        hits = _rank_declared_core(corpus, task, w, use_intent=use_intent, dense=dense)

    # Ties broken by node id so the ordering is total and reproducible across runs and
    # platforms — a ranking that depends on dict iteration order is not auditable. This is
    # the defect that had to be repaired in `declared_core` itself: its structural expansion
    # selected neighbours under a LIMIT with no stable tiebreak, so 32 of 70 queries on
    # another corpus returned a different top-4 purely by ingest order.
    hits.sort(key=lambda h: (-h.score, h.node_id))
    return hits[:limit] if limit else hits


def open_pipeline(journal_path: str = ":memory:"):
    """Open the shipped `declared_engine` with its audit journal.

    Kept as a seam rather than inlined: the engine owns the RunReceipt chain, and this is
    where a caller who wants the full engine surface (packing, intent profiles, the
    frontmatter_rag on-ramp) reaches it.
    """
    from declared_engine import Engine

    return Engine.open(journal_path)


def _declaration_inventory(corpus: DeclaredCorpus, w: FusionWeights) -> dict[str, object]:
    """What was DECLARED for this run — the thing that actually determined the answer.

    Float-free by construction: every number is an int or a formatted string, because the
    journal's payload gate refuses raw floats (cross-language hash parity).
    """
    degrees = list(corpus.degree.values()) or [0]
    return {
        "corpus": corpus.name,
        "units": len(corpus.nodes),
        "relations": len(corpus.edges),
        "relation_vocabulary": sorted({e.relation for e in corpus.edges}),
        "isolated_units": sum(1 for d in degrees if d == 0),
        "max_degree": max(degrees),
        "weight_profile": w.label,
        # Reserved for the α leg: a corpus that declares dimensions records which schema.
        "dimension_schema": getattr(corpus, "dimension_schema", "") or "",
    }


def answer(
    corpus: DeclaredCorpus,
    task: str,
    *,
    limit: int = 10,
    journal_path: str | None = None,
    session_id: str | None = None,
    weights: FusionWeights | None = None,
) -> Answer:
    """Retrieve over a declared corpus and receipt the run.

    With ``journal_path`` set, the run is chained into a tamper-evident `sag.run` journal
    and the returned receipt carries its coordinates. Without it, the answer still carries
    per-hit provenance — the receipt is what makes it *checkable later*, not what makes it
    traceable now.

    ``session_id`` groups queries into a traversal. It is optional and unused by ranking —
    it exists so the journal records *sequence*, not just individual answers. Without it
    every run is an isolated event and the order in which a user moved through the corpus
    is unrecoverable; with it, the audit spine doubles as an interaction log. This has to
    be present **before** usage accumulates, because history cannot be back-filled.
    """
    w = weights or DEFAULT_WEIGHTS
    hits = tuple(rank(corpus, task, limit=limit, weights=w))
    receipt: dict[str, object] = {
        "corpus": corpus.summary(),
        "task": task,
        "returned": len(hits),
        "weights": w.as_dict(),
        # The DECLARATION inventory, not just the tuning. An answer's quality is determined
        # by what was declared — the units, the relations, the weights in force — and a
        # receipt that records only the weights invites a reader to assume the rest. This
        # is what lets an auditor say "this answer came from a corpus declared at provision
        # granularity with 19 typed relations under profile X" rather than inferring it.
        "declarations": _declaration_inventory(corpus, w),
    }
    if session_id:
        receipt["session_id"] = session_id

    if journal_path:
        from sqlite3_sag import DEFAULT_KINDS, JournalSchema, SagJournal

        kind = "sag.run"
        journal = SagJournal.open(
            journal_path,
            JournalSchema(kinds=tuple(dict.fromkeys((*DEFAULT_KINDS, kind)))),
        )
        try:
            res = journal.remember(
                content=f"[query] {task} -> {', '.join(h.node_id for h in hits[:3])}",
                kind=kind,
                tags=sorted({corpus.name, "kg-rag"}),
                metadata={
                    "corpus": corpus.summary(),
                    "task": task,
                    "hits": [h.as_dict() for h in hits],
                    "weights": receipt["weights"],
                    "declarations": receipt["declarations"],
                    # str-or-None keeps the payload float-free and the field always present,
                    # so a consumer never has to distinguish "absent" from "unset".
                    "session_id": session_id or "",
                },
            )
            chain = journal.verify()
            receipt.update({
                # remember() omits seq/row_hash on a duplicate-id no-op — never index.
                "seq": res.get("seq"),
                "row_hash": res.get("row_hash"),
                "head_hash": journal.head_hash(),
                "verified": bool(chain.get("ok")),
            })
        finally:
            journal.close()

    return Answer(task=task, hits=hits, corpus=corpus.name, receipt=receipt)


def rankings(
    corpus: DeclaredCorpus,
    tasks: Mapping[str, str],
    *,
    limit: int = 10,
    weights: FusionWeights | None = None,
) -> dict[str, list[str]]:
    """Run a whole query set and return `{query_id: [node_id, ...]}`.

    This is the bridge to L7: `mud_detection` consumes exactly this shape, so any change
    to retrieval can be gated by running the set before and after.
    """
    return {qid: [h.node_id for h in rank(corpus, task, limit=limit, weights=weights)]
            for qid, task in tasks.items()}
