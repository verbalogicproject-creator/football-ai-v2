"""L7 — the admission gate: what gets in, what does not, and what stays undecided.

These tests are calibration, not tautology. The fixtures are the measured EU AI Act
artifacts, and the assertions record what the gate actually decides about this pipeline's
own headline mechanism — including where it declines to decide.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kg_rag_pipeline import admit, declare
from kg_rag_pipeline.admit import EXIT_ADMIT, EXIT_REFUSE, EXIT_UNDECIDED
from kg_rag_pipeline.retrieve import rank

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "eu-ai-act"


@pytest.fixture(scope="module")
def setup():
    corpus = declare(
        json.loads((FIX / "nodes.json").read_text()),
        json.loads((FIX / "edges.json").read_text()),
        name="eu-ai-act",
    )
    queries = json.loads((FIX / "queries.json").read_text())
    gold = json.loads((FIX / "gold.json").read_text())
    gold = {k: v for k, v in gold.items() if not k.startswith("_")}

    def rankings(use_edges: bool, limit: int = 5):
        from kg_rag_pipeline.retrieve import DEFAULT_WEIGHTS

        w = DEFAULT_WEIGHTS if use_edges else DEFAULT_WEIGHTS.without_graph()
        # Arm A: this module's measured edge-layer claim (+0.1333 recall@3) was
        # established on the hand-written scorer. Re-establishing it on declared_core is
        # one of the three measurements Phase D2 owes; until that lands the claim is
        # pinned to the arm it was measured on rather than silently re-attributed.
        return {q: [h.node_id for h in rank(corpus, t, limit=limit, weights=w, engine="hand_written")]
                for q, t in queries.items()}

    return corpus, gold, rankings(False), rankings(True)


def test_declared_edges_improve_recall_at_3(setup):
    """The direction of the measured effect. Direction is not significance — see below."""
    from mud_detection.signals import recall_at_k

    _, gold, base, candidate = setup
    assert recall_at_k(candidate, gold, k=3) > recall_at_k(base, gold, k=3)


def test_the_edge_layer_is_not_established_at_n30(setup):
    """The honest state of this pipeline's own headline claim.

    The declared-edge layer lifts recall@3 by +0.1333 — four queries out of thirty. At
    n=30 the exact test needs at least six one-directional flips to clear alpha=0.05, so
    the gate returns NOT_ESTABLISHED. That is the correct answer, and it is recorded here
    rather than papered over: this project's whole claim to being an instrument rests on
    it reporting this about itself.
    """
    corpus, gold, base, candidate = setup
    decision = admit(
        candidate, base, gold,
        nuisance={"degree": {k: float(v) for k, v in corpus.degree.items()}},
        k=3, seed=0, iterations=2000,
    )
    assert decision.verdict == "NOT_ESTABLISHED"
    assert decision.admitted is False
    assert decision.exit_code == EXIT_UNDECIDED
    assert "cannot settle it" in decision.why


def test_undecided_is_not_a_pass(setup):
    """`NOT_ESTABLISHED` must never share an exit code with success."""
    assert EXIT_UNDECIDED != EXIT_ADMIT
    assert EXIT_UNDECIDED == 2 and EXIT_ADMIT == 0 and EXIT_REFUSE == 1


def test_an_identical_change_is_refused_as_redundant(setup):
    """A change that alters nothing costs runtime and buys no recall."""
    corpus, gold, base, _ = setup
    decision = admit(base, base, gold, k=3, seed=0, iterations=500)
    assert decision.verdict in {"REDUNDANT", "NOT_ESTABLISHED"}
    assert decision.admitted is False


def test_verdicts_are_deterministic_under_a_fixed_seed(setup):
    """Same inputs plus same seed must give a byte-identical verdict — the audit property."""
    corpus, gold, base, candidate = setup
    kwargs = dict(k=3, seed=0, iterations=2000)
    first = admit(candidate, base, gold, **kwargs).as_dict()
    second = admit(candidate, base, gold, **kwargs).as_dict()
    assert first == second


def test_admission_is_receipted_and_verifiable(setup, tmp_path):
    corpus, gold, base, candidate = setup
    db = str(tmp_path / "admissions.db")
    decision = admit(candidate, base, gold, k=3, seed=0, iterations=500,
                     journal_path=db, label="test")
    assert decision.receipt.get("verified") is True

    from mud_detection.receipt import verify

    assert verify(db)["ok"] is True


def test_a_tampered_admission_is_detected(setup, tmp_path):
    """Flipping a stored verdict is exactly the edit that would matter."""
    import sqlite3

    from mud_detection.receipt import verify

    corpus, gold, base, candidate = setup
    db = str(tmp_path / "admissions.db")
    admit(candidate, base, gold, k=3, seed=0, iterations=500, journal_path=db, label="test")

    con = sqlite3.connect(db)
    con.execute(
        "UPDATE episodes SET content = REPLACE(content, 'NOT_ESTABLISHED', 'SYNTHESIS')"
    )
    con.commit()
    con.close()

    report = verify(db)
    assert report["ok"] is False
    assert report["break"] == "row-hash-mismatch"


def test_only_synthesis_is_admitted():
    """Guard the allow-list directly, so widening it is a deliberate, visible act."""
    from kg_rag_pipeline.admit import _ADMIT, _REFUSE

    assert _ADMIT == {"SYNTHESIS"}
    assert "NOT_ESTABLISHED" not in _ADMIT
    assert _REFUSE == {"MUD", "REDUNDANT"}


def test_no_model_in_the_admission_path():
    source = (Path(__file__).resolve().parent.parent / "kg_rag_pipeline" / "admit.py").read_text()
    for forbidden in ("import requests", "import httpx", "openai", "anthropic", "torch"):
        assert forbidden not in source
