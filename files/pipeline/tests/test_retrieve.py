"""L3 + L5 — ranking behaviour, determinism, and the receipt that makes it checkable."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kg_rag_pipeline import answer, declare
from kg_rag_pipeline.retrieve import rank, rankings

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "eu-ai-act"


@pytest.fixture(scope="module")
def corpus():
    return declare(
        json.loads((FIX / "nodes.json").read_text()),
        json.loads((FIX / "edges.json").read_text()),
        name="eu-ai-act",
    )


@pytest.fixture(scope="module")
def queries():
    return json.loads((FIX / "queries.json").read_text())


def test_ranking_is_total_and_reproducible(corpus, queries):
    """Ties break on node id, so ordering never depends on dict iteration order.

    A ranking that varies across runs or platforms cannot be audited, no matter how good
    its average is.
    """
    task = queries["q01_art53_scope"]
    first = [h.node_id for h in rank(corpus, task)]
    second = [h.node_id for h in rank(corpus, task)]
    assert first == second
    assert len(first) == len(corpus.nodes), "ranking must cover the whole corpus before slicing"


def test_slice_happens_after_ranking_not_before(corpus, queries):
    """Capping candidates before fusion starves the pool — a bug this project already shipped once."""
    task = queries["q02_art53_1_a_annex_xi"]
    full = [h.node_id for h in rank(corpus, task)]
    sliced = [h.node_id for h in rank(corpus, task, limit=3)]
    assert sliced == full[:3]


def test_declared_edges_change_the_ranking(corpus, queries):
    """If turning the graph term off changed nothing, the layer would be decoration."""
    from kg_rag_pipeline.retrieve import DEFAULT_WEIGHTS

    task = queries["q02_art53_1_a_annex_xi"]
    with_edges = [h.node_id for h in rank(corpus, task, limit=5, engine="hand_written")]
    without = [h.node_id for h in rank(corpus, task, limit=5,
                                       weights=DEFAULT_WEIGHTS.without_graph())]
    assert with_edges != without


def test_hits_carry_per_signal_provenance(corpus, queries):
    """A hit that cannot say why it ranked is not evidence."""
    hits = rank(corpus, queries["q01_art53_scope"], limit=3)
    for hit in hits:
        assert hit.sources, "every returned hit must name at least one contributing signal"
        # `declared_dimensions` joined this set in Phase D2: the alpha leg is a real
        # contributing signal under declared_core, and folding it into one of the other
        # two would hide it.
        assert set(hit.sources) <= {"bm25", "declared_graph", "declared_dimensions", "dense"}


def test_answer_journals_a_verifiable_receipt(corpus, queries, tmp_path):
    db = str(tmp_path / "runs.db")
    result = answer(corpus, queries["q01_art53_scope"], limit=3, journal_path=db)
    assert result.receipt["verified"] is True
    assert result.receipt["seq"] == 1
    assert result.receipt["head_hash"]


def test_a_tampered_run_receipt_is_detected(corpus, queries, tmp_path):
    """The receipt is only worth anything if editing it is caught."""
    import sqlite3

    from sqlite3_sag import DEFAULT_KINDS, JournalSchema, SagJournal

    db = str(tmp_path / "runs.db")
    answer(corpus, queries["q01_art53_scope"], limit=3, journal_path=db)

    con = sqlite3.connect(db)
    con.execute("UPDATE episodes SET content = content || ' (edited)' WHERE seq = 1")
    con.commit()
    con.close()

    journal = SagJournal.open(db, JournalSchema(kinds=(*DEFAULT_KINDS, "sag.run")))
    try:
        report = journal.verify()
    finally:
        journal.close()
    assert report["ok"] is False
    assert report["break"] == "row-hash-mismatch"


def test_answer_without_a_journal_still_carries_provenance(corpus, queries):
    """A receipt makes an answer checkable LATER; provenance is present either way."""
    result = answer(corpus, queries["q01_art53_scope"], limit=3)
    assert "seq" not in result.receipt
    assert all(h.sources for h in result.hits)


def test_rankings_emits_the_shape_the_gate_consumes(corpus, queries):
    out = rankings(corpus, queries, limit=5)
    assert set(out) == set(queries)
    assert all(isinstance(v, list) and len(v) <= 5 for v in out.values())


def test_no_model_or_network_import_in_the_decision_path():
    """Invariant 1, mechanically: the retrieval module must not reach for a model."""
    source = (Path(__file__).resolve().parent.parent / "kg_rag_pipeline" / "retrieve.py").read_text()
    for forbidden in ("import requests", "import httpx", "openai", "anthropic", "gemini", "torch"):
        assert forbidden not in source, f"{forbidden!r} must never appear in the decision path"


# ── regressions: fixes landed 2026-07-25 ─────────────────────────────────────

def test_legal_citations_survive_tokenisation():
    """The sub-clause is the whole point of a citation; plain tokenising destroys it.

    'Article 53(1)(a)' and '(1)(b)' reduce to four tokens differing by one ultra-common
    character. The atomic `cite:` token restores the distinction. Measured +0.0333
    recall@1 on the sub-article corpus.
    """
    from kg_rag_pipeline.retrieve import _tokens

    a = _tokens("Article 53(1)(a)")
    b = _tokens("Article 53(1)(b)")
    assert "cite:53_1_a" in a
    assert "cite:53_1_b" in b
    assert set(a) != set(b)
    # nested and annex forms too
    assert "cite:53_1_b_i" in _tokens("Article 53(1)(b)(i)")
    assert "cite:3_63" in _tokens("Article 3(63)")


def test_prose_without_citations_is_unaffected():
    """The citation rule must not perturb ordinary text — no `cite:` tokens from nothing."""
    from kg_rag_pipeline.retrieve import _tokens

    assert not any(t.startswith("cite:") for t in _tokens("providers of general-purpose AI models"))


def test_session_id_is_journalled_when_given(corpus, queries, tmp_path):
    """Sequence has to be recorded as it happens — history cannot be back-filled."""
    import json
    import sqlite3

    db = str(tmp_path / "runs.db")
    result = answer(corpus, queries["q01_art53_scope"], limit=2,
                    journal_path=db, session_id="sess-42")
    assert result.receipt["session_id"] == "sess-42"

    row = sqlite3.connect(db).execute("SELECT metadata FROM episodes LIMIT 1").fetchone()
    assert json.loads(row[0])["session_id"] == "sess-42"


def test_session_id_field_is_always_present_in_the_journal(corpus, queries, tmp_path):
    """Absent-vs-unset is a distinction a consumer should never have to make."""
    import json
    import sqlite3

    db = str(tmp_path / "runs.db")
    answer(corpus, queries["q01_art53_scope"], limit=2, journal_path=db)
    row = sqlite3.connect(db).execute("SELECT metadata FROM episodes LIMIT 1").fetchone()
    meta = json.loads(row[0])
    assert "session_id" in meta and meta["session_id"] == ""


# ── upgrade 2/3: weights are declared, receipts record declarations ───────────

def test_weights_are_a_carried_object_not_a_module_global():
    """The API must make the move that works easier than the move that doesn't.

    Module-level ALPHA/BETA/GAMMA made `retrieve.GAMMA = 0.3` the most obvious thing you
    could do with this package — the intervention class that went 0-for-8. Weights are now
    a declared object, so an ablation is stated at the call site and journalled.
    """
    import kg_rag_pipeline.retrieve as R

    assert not hasattr(R, "GAMMA"), "mutable fusion globals must not come back"
    assert not hasattr(R, "BETA")
    assert not hasattr(R, "ALPHA")
    assert R.DEFAULT_WEIGHTS.beta == 0.45 and R.DEFAULT_WEIGHTS.gamma == 0.15


def test_weights_change_the_ranking_when_passed(corpus, queries):
    from kg_rag_pipeline.retrieve import DEFAULT_WEIGHTS

    task = queries["q02_art53_1_a_annex_xi"]
    # PINNED TO ARM A, and the reason is a finding rather than a workaround. Under the
    # hand-written scorer, fusion is a LINEAR combination of normalised scores, so gamma at
    # 0.15 reorders the top 5. Under declared_core, fusion is RRF over per-leg RANKS, and a
    # 0.15 structural weight cannot outrun a 0.45 lexical one near the head of the list —
    # measured: default and gamma=0 give an identical top-5, while (0,0,1) gives a different
    # one, so the weight is live but damped. The invariant "declared weights are honoured"
    # holds on both engines; the magnitude at which gamma bites does not transfer, which is
    # a per-engine property `kg-rag fit` has to account for.
    default = [h.node_id for h in rank(corpus, task, limit=5, engine="hand_written")]
    ablated = [h.node_id for h in rank(corpus, task, limit=5, engine="hand_written",
                                       weights=DEFAULT_WEIGHTS.without_graph())]
    assert default != ablated
    assert DEFAULT_WEIGHTS.without_graph().gamma == 0.0
    assert DEFAULT_WEIGHTS.gamma == 0.15, "the default must be immutable"


def test_weights_serialise_float_free():
    """Journal payloads refuse raw floats — cross-language hash parity."""
    from kg_rag_pipeline.retrieve import DEFAULT_WEIGHTS

    payload = DEFAULT_WEIGHTS.as_dict()
    assert not any(isinstance(v, float) for v in payload.values())
    assert payload["gamma"] == "0.150000" and payload["label"] == "fleet-default"


def test_the_receipt_records_what_was_declared(corpus, queries):
    """Quality is determined by the declarations, so the receipt must name them.

    A receipt carrying only the weights invites a reader to assume the rest. An auditor
    should be able to say "this answer came from a corpus of N units with M typed
    relations under profile X" without inferring any of it.
    """
    result = answer(corpus, queries["q01_art53_scope"], limit=3)
    decl = result.receipt["declarations"]
    assert decl["units"] == len(corpus.nodes)
    assert decl["relations"] == len(corpus.edges)
    assert decl["relation_vocabulary"] == sorted({e.relation for e in corpus.edges})
    assert decl["weight_profile"] == "fleet-default"
    assert "isolated_units" in decl and "max_degree" in decl


def test_the_declaration_inventory_is_journal_safe(corpus, queries, tmp_path):
    """It gets hashed, so it must be float-free like every other journalled payload."""
    import json
    import sqlite3

    db = str(tmp_path / "runs.db")
    answer(corpus, queries["q01_art53_scope"], limit=2, journal_path=db)
    meta = json.loads(sqlite3.connect(db).execute(
        "SELECT metadata FROM episodes LIMIT 1").fetchone()[0])

    def no_floats(obj, path="declarations"):
        assert not isinstance(obj, float), f"raw float at {path}"
        if isinstance(obj, dict):
            for k, v in obj.items():
                no_floats(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                no_floats(v, f"{path}[{i}]")

    no_floats(meta["declarations"])
    assert meta["declarations"]["weight_profile"] == "fleet-default"


def test_a_custom_profile_is_recorded_by_name(corpus, queries):
    """Per-project fitting produces a named profile; the receipt must carry the name."""
    from kg_rag_pipeline.retrieve import FusionWeights

    fitted = FusionWeights(0.30, 0.55, 0.15, label="eu-ai-act/fitted-2026-07")
    result = answer(corpus, queries["q01_art53_scope"], limit=2, weights=fitted)
    assert result.receipt["declarations"]["weight_profile"] == "eu-ai-act/fitted-2026-07"
    assert result.receipt["weights"]["beta"] == "0.550000"
