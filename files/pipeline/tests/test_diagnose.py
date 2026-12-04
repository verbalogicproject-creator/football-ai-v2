"""The declaration-gap finder — does it point at what actually turned out to be missing?

The load-bearing test is `test_the_diagnosis_tracks_a_real_fix`: the tool must have flagged
the gap *before* the intervention, and must stop flagging it *after*. A diagnostic that
cannot notice its own advice being taken is decoration.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from kg_rag_pipeline import declare, diagnose

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "fixtures" / "eu-ai-act"
SUB = ROOT / "fixtures" / "eu-ai-act-subarticle"
load = lambda p: json.loads(p.read_text())  # noqa: E731


@pytest.fixture(scope="module")
def article_corpus():
    return declare(load(ART / "nodes.json"), load(ART / "edges.json"), name="article-level")


@pytest.fixture(scope="module")
def sub_corpus():
    if not SUB.exists():
        pytest.skip("sub-article fixture not built")
    sys.path.insert(0, str(ROOT / "tools"))
    from compare_granularity import order_chain

    meta = load(SUB / "node_meta.json")
    return declare(load(SUB / "nodes.json"), order_chain(meta), name="sub-article"), meta


@pytest.fixture(scope="module")
def queries():
    return load(ART / "queries.json")


@pytest.fixture(scope="module")
def gold():
    return {k: v for k, v in load(ART / "gold.json").items() if not k.startswith("_")}


def _gaps(report) -> set[str]:
    return {f.gap for f in report.findings}


# ── the load-bearing test ────────────────────────────────────────────────────

def test_the_diagnosis_tracks_a_real_fix(article_corpus, sub_corpus):
    """It flagged granularity BEFORE the split, and stops flagging it after.

    The 12-node corpus was split into 168 provisions, which measurably lifted recall@1
    from 0.5000 to 0.8000 (SYNTHESIS). A diagnosis worth running must have seen the gap
    beforehand and must register that it closed.
    """
    sub, _ = sub_corpus
    before = diagnose(article_corpus)
    after = diagnose(sub)

    assert "under-declared granularity" in _gaps(before), "must flag the gap that was real"
    before_hit = next(f for f in before.findings if f.gap == "under-declared granularity")
    assert before_hit.severity == "high"
    assert before_hit.affects == len(article_corpus.nodes), "every node held hidden structure"

    after_hits = [f for f in after.findings if f.gap == "under-declared granularity"]
    if after_hits:
        # a residue is fine; dominance is not
        assert after_hits[0].severity != "high"
        assert after_hits[0].affects < len(sub.nodes) * 0.05


def test_cold_mode_needs_no_queries(article_corpus):
    """The day-1 state of every engagement: a corpus and nothing else."""
    report = diagnose(article_corpus)
    assert report.mode == "cold"
    assert report.findings, "a 12-node corpus of a 168-provision regulation is not healthy"
    assert "recall_curve" not in report.stats


def test_warm_mode_reports_the_ceiling(article_corpus, queries, gold):
    """A gap without a ceiling is a claim; a gap with one is a decision."""
    report = diagnose(article_corpus, queries=queries, gold=gold)
    assert report.mode == "warm"
    assert "recall_curve" in report.stats

    headroom = [f for f in report.findings if f.gap == "ranking headroom at the top"]
    assert headroom, "recall@1 0.5667 vs recall@3 0.9333 is headroom by any reading"
    assert headroom[0].ceiling and "recall@1" in headroom[0].ceiling


def test_it_finds_the_confusion_that_pointed_at_granularity(article_corpus, queries, gold):
    """10 of 13 rank-1 errors landing on a declared neighbour is the original finding."""
    report = diagnose(article_corpus, queries=queries, gold=gold)
    assert "co-topical confusion at rank 1" in _gaps(report)


def test_it_finds_the_cost_the_fix_introduced(sub_corpus):
    """Fine granularity trades co-topical confusion for near-duplicate confusion.

    Predicted before it was measured, and the diagnosis surfaces it independently — which
    is what makes it a diagnosis rather than a restatement of what we already knew.
    """
    sub, _ = sub_corpus
    assert "lexically near-identical units" in _gaps(diagnose(sub))


# ── individual checks ────────────────────────────────────────────────────────

def test_a_healthy_corpus_reports_little():
    """The tool must not manufacture findings — distinctive short nodes are fine."""
    nodes = {
        "quark": "quark charm strange bottom particle physics collider",
        "orbit": "orbit apogee perigee satellite launch window trajectory",
        "enzyme": "enzyme catalysis substrate binding kinetics inhibitor",
        "ledger": "ledger debit credit reconciliation accrual audit trail",
    }
    report = diagnose(declare(nodes, [("quark", "orbit", "relates_to"),
                                      ("enzyme", "ledger", "relates_to")]))
    assert "lexically near-identical units" not in _gaps(report)
    assert "vocabulary shared across the corpus" not in _gaps(report)


def test_isolated_nodes_are_reported():
    """A degree-0 node gets nothing from the graph term — that should be visible."""
    nodes = {"a": "alpha text here", "b": "beta text here", "orphan": "wholly unrelated"}
    report = diagnose(declare(nodes, [("a", "b", "cites")], strict=False))
    assert "nodes with no declared relations" in _gaps(report)


def test_findings_are_ordered_by_severity(article_corpus, queries, gold):
    order = {"high": 0, "medium": 1, "low": 2}
    sev = [order[f.severity] for f in diagnose(article_corpus, queries=queries, gold=gold).findings]
    assert sev == sorted(sev)


def test_every_finding_prescribes_a_declaration(article_corpus, queries, gold):
    """The point is to say what to DECLARE, never merely that something is wrong."""
    for f in diagnose(article_corpus, queries=queries, gold=gold).findings:
        assert f.prescribe and len(f.prescribe) > 20
        assert f.evidence and len(f.evidence) > 20


def test_diagnosis_is_deterministic(article_corpus, queries, gold):
    a = diagnose(article_corpus, queries=queries, gold=gold).as_dict()
    b = diagnose(article_corpus, queries=queries, gold=gold).as_dict()
    assert a == b


def test_no_model_in_the_diagnosis_path():
    source = (ROOT / "kg_rag_pipeline" / "diagnose.py").read_text()
    for forbidden in ("import requests", "import httpx", "openai", "anthropic", "torch", "numpy"):
        assert forbidden not in source
