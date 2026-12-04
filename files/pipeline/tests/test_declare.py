"""L2 — the declared-edge layer and the guarantees it refuses to break."""

from __future__ import annotations

import pytest

from kg_rag_pipeline import DeclaredCorpus, EdgeDeclaration, NoDeclaredEdges, declare
from kg_rag_pipeline.declare import DanglingEdge

NODES = {"a": "alpha text", "b": "beta text", "c": "gamma text"}
EDGES = [("a", "b", "cites"), ("b", "c", "cites")]


def test_declare_builds_a_corpus_with_degree():
    corpus = declare(NODES, EDGES, name="t")
    assert isinstance(corpus, DeclaredCorpus)
    assert corpus.degree == {"a": 1, "b": 2, "c": 1}
    assert corpus.summary()["isolated_nodes"] == 0


def test_a_corpus_with_no_edges_is_refused_not_degraded():
    """The load-bearing guarantee: no edges means no graph term, so it must not pretend.

    Returning a corpus here would produce a pipeline that calls itself knowledge-graph RAG,
    emits receipts implying a graph contributed, and is arithmetically plain BM25.
    """
    with pytest.raises(NoDeclaredEdges) as excinfo:
        declare(NODES, [])
    assert "identically zero" in str(excinfo.value)


def test_dangling_endpoints_raise_rather_than_vanish():
    """A typo'd id yields an edge that contributes nothing and never announces itself."""
    with pytest.raises(DanglingEdge) as excinfo:
        declare(NODES, [("a", "typo", "cites")])
    assert "typo" in str(excinfo.value)


def test_dangling_can_be_dropped_deliberately_but_never_silently():
    corpus = declare(NODES, [("a", "b", "cites"), ("a", "typo", "cites")], strict=False)
    assert len(corpus.edges) == 1


def test_all_edges_dangling_still_refuses():
    """Dropping every edge leaves the same zero graph term — strict=False is not an escape."""
    with pytest.raises(NoDeclaredEdges):
        declare(NODES, [("a", "typo", "cites")], strict=False)


def test_edge_declarations_carry_provenance_float_free():
    """Journal payloads refuse raw floats; confidence must already be a string."""
    edge = EdgeDeclaration("a", "b", "cites", confidence=0.9, declared_by="lawyer")
    payload = edge.as_dict()
    assert payload["confidence"] == "0.900000"
    assert payload["declared_by"] == "lawyer"
    assert not any(isinstance(v, float) for v in payload.values())


def test_edges_accept_tuple_mapping_and_dataclass_forms():
    corpus = declare(
        NODES,
        [
            ("a", "b", "cites"),
            {"source": "b", "target": "c", "relation": "cites", "confidence": 0.5},
            EdgeDeclaration("a", "c", "cites"),
        ],
    )
    assert len(corpus.edges) == 3


def test_neighbours_are_undirected_and_deduplicated():
    corpus = declare(NODES, EDGES)
    assert set(corpus.neighbours("b")) == {"a", "c"}


def test_empty_corpus_is_rejected():
    with pytest.raises(ValueError):
        declare({}, EDGES)


# ── regressions: defects found by empirical probe, 2026-07-25 ─────────────────

def test_duplicate_edges_are_counted_once():
    """A relation declared twice must not count twice.

    Found by probe: `[(a,b,x), (a,b,x)]` produced degree 2 for each endpoint. Duplicates
    arrive routinely from merged or regenerated edge files, and degree feeds the graph
    term — so every accidental copy bought both endpoints an unearned relevance boost.
    """
    nodes = {"a": "alpha", "b": "beta"}
    once = declare(nodes, [("a", "b", "cites")])
    twice = declare(nodes, [("a", "b", "cites"), ("a", "b", "cites")])
    assert len(twice.edges) == len(once.edges) == 1
    assert twice.degree == once.degree == {"a": 1, "b": 1}


def test_the_same_pair_with_a_different_relation_is_kept():
    """Dedup is on (source, target, relation) — two genuinely different relations stand."""
    nodes = {"a": "alpha", "b": "beta"}
    corpus = declare(nodes, [("a", "b", "cites"), ("a", "b", "supersedes")])
    assert len(corpus.edges) == 2


def test_self_loops_are_refused():
    """A node is not related to itself; left in, it silently doubles that node's degree."""
    from kg_rag_pipeline.declare import SelfLoop

    with pytest.raises(SelfLoop) as excinfo:
        declare({"a": "alpha", "b": "beta"}, [("a", "a", "cites"), ("a", "b", "cites")])
    assert "doubles" in str(excinfo.value)


def test_self_loops_can_be_dropped_deliberately():
    corpus = declare({"a": "alpha", "b": "beta"},
                     [("a", "a", "cites"), ("a", "b", "cites")], strict=False)
    assert len(corpus.edges) == 1
    assert corpus.degree == {"a": 1, "b": 1}
