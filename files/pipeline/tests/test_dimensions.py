"""The α leg — what the declared dimensions do, and the measured reason four are demoted."""

from __future__ import annotations

import pytest

from kg_rag_pipeline.dimensions import (
    COMPLIANCE_DIMENSIONS,
    DEFAULT_DIMENSIONS,
    install,
    score_citation_match,
    score_defines_queried_term,
    score_states_obligation,
)

DEFN = "Article 3(63) — ‘general-purpose AI model’ means an AI model that displays "\
       "significant generality and is capable of performing a wide range of tasks."
MENTION = "Article 53(1)(a) — providers of a general-purpose AI model shall draw up "\
          "technical documentation of the model."


def test_a_definition_outscores_a_mention_when_a_definition_is_asked_for():
    """The whole point: 'general-purpose AI model' is in both; only one DEFINES it."""
    q = "How does Article 3 define general-purpose AI model?"
    assert score_defines_queried_term({"text": DEFN}, q, {}) > \
           score_defines_queried_term({"text": MENTION}, q, {})


def test_a_definition_does_not_outrank_an_obligation_when_duties_are_asked_about():
    """Being a definition is not intrinsically good — it has to be what was asked."""
    q = "What obligations does Article 53 impose on providers?"
    assert score_defines_queried_term({"text": DEFN}, q, {}) <= 0.3


def test_citation_match_separates_adjacent_subclauses():
    """'53(1)(b)' and '53(1)(c)' differ by one character to BM25 and completely to this."""
    q = "What does Article 53(1)(b) require?"
    b = score_citation_match({"text": "Article 53(1)(b) — information shall be made..."}, q, {})
    c = score_citation_match({"text": "Article 53(1)(c) — a policy to comply with..."}, q, {})
    assert b == 1.0 and c < b


def test_citation_match_is_silent_when_no_provision_is_named():
    """A dimension that fires on everything carries no information — see the demotion below."""
    assert score_citation_match({"text": DEFN}, "what are the training data rules?", {}) == 0.0


def test_the_rhetorical_roles_fire_on_almost_everything():
    """The measured reason four dimensions are demoted, pinned as a test.

    `states_obligation` matches any provision containing "shall" — in a regulation, nearly
    all of them. A dimension true of most of the corpus adds a near-constant, which is
    arithmetically like adding nothing and practically worse: it displaces signal. Measured,
    the four roles drop recall@1 from 0.6667 to 0.6000.
    """
    q = "irrelevant query text"
    hits = sum(
        score_states_obligation({"text": t}, q, {}) > 0
        for t in (MENTION,
                  "Article 52(1) — the provider shall notify the Commission.",
                  "Article 55(1) — providers shall assess and mitigate systemic risks.",
                  "Article 73(1) — serious incidents shall be reported.")
    )
    assert hits == 4, "if this ever fails, the demotion below should be revisited"


def test_the_default_excludes_the_dimensions_that_measured_worse():
    names = {d.name for d in DEFAULT_DIMENSIONS.dims}
    assert names == {"citation_match", "defines_queried_term"}
    for demoted in ("states_obligation", "states_procedure", "states_criteria",
                    "states_exemption"):
        assert demoted not in names
        assert demoted in {d.name for d in COMPLIANCE_DIMENSIONS.dims}, \
            "demoted, not deleted — a schema may name a dimension before it earns its weight"


def test_install_registers_every_scorer_even_for_demoted_dimensions():
    """A caller declaring the full schema must get working scorers, not neutral 0.5s."""
    from declared_core.dimensions import has_scorer

    install()
    for d in COMPLIANCE_DIMENSIONS.dims:
        assert has_scorer(d.name), f"{d.name} has no registered scorer"


def test_install_is_idempotent():
    assert {d.name for d in install().dims} == {d.name for d in install().dims}


def test_scores_stay_in_range():
    for q in ("How does Article 3 define general-purpose AI model?",
              "What does Article 53(1)(b) require?", ""):
        for text in (DEFN, MENTION, ""):
            for fn in (score_defines_queried_term, score_citation_match,
                       score_states_obligation):
                assert 0.0 <= fn({"text": text}, q, {}) <= 1.0


def test_no_model_in_the_dimension_path():
    from pathlib import Path

    src = (Path(__file__).resolve().parent.parent / "kg_rag_pipeline" / "dimensions.py").read_text()
    for forbidden in ("import requests", "import httpx", "openai", "anthropic", "torch"):
        assert forbidden not in src
