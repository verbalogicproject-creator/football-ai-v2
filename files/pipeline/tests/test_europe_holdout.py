"""Release gate contracts for evidence-limited answers and visible source links."""

from pathlib import Path
import runpy

HOLDOUT = runpy.run_path(
    str(Path(__file__).resolve().parents[3] / "scripts/qualify-europe-holdout.py")
)
DIAGNOSE = runpy.run_path(
    str(Path(__file__).resolve().parents[3] / "scripts/diagnose-europe-holdout.py")
)


def receipt(references=()):
    return {
        "response": "The supplied archive does not establish that detail.",
        "status": 200,
        "same_thread": True,
        "all_reopened": True,
        "refs": list(references),
        "grade": {"fact_ok": True, "language_ok": True, "citation_ok": True},
    }


def test_scoped_archive_boundary_can_pass_without_positive_source():
    turn = {
        "topic": "rivalry",
        "expected": "The supplied archive does not establish the rivalry.",
    }
    assert HOLDOUT["behavior_ok"](turn, receipt(), {})
    refused = receipt()
    refused["grade"]["fact_ok"] = False
    assert not HOLDOUT["behavior_ok"](turn, refused, {})


def test_affirmative_part_of_a_mixed_key_still_requires_evidence():
    turn = {
        "topic": "victory",
        "expected": "The source confirms a promotion but does not establish the score.",
    }
    assert not HOLDOUT["behavior_ok"](turn, receipt(), {})
    assert HOLDOUT["behavior_ok"](turn, receipt(["opened"]), {"opened": {}})


def test_visible_citation_is_passed_to_anonymous_grader():
    turn = {
        "id": "test",
        "question": "Source?",
        "expected": "A direct reference.",
        "lang": "en",
        "topic": "citation",
        "evidence": [],
    }
    proof = {"digest": {"ref": "source-id", "record": {"text": "Archived evidence"}}}
    _, cases = HOLDOUT["grader_input"](
        {"turns": [turn]}, {"test": receipt(["digest"])}, proof
    )
    assert cases[0]["visible_citation_links"] == [
        "/api/projects/holdout/source/source-id"
    ]
    assert cases[0]["returned_evidence"][0]["evidence"] == {"text": "Archived evidence"}
    assert not HOLDOUT["behavior_ok"](turn, receipt(), {})


def test_an_absent_qualification_has_one_actionable_error(tmp_path):
    assert HOLDOUT["qualification_errors"]("SA", tmp_path) == [
        "Independent holdout has not been replayed."
    ]


def test_failure_attribution_distinguishes_available_retrieved_and_delivered_evidence():
    classify = DIAGNOSE["classification"]
    assert classify(False, False, [], []) == "evidence_absent_from_corpus"
    assert classify(False, True, [], []) == "evidence_absent_from_first_ten"
    assert classify(False, True, [3], []) == "evidence_ranked_too_low"
    assert classify(False, True, [2], [2]) == "evidence_ignored_or_misused_in_answer"
    assert classify(True, True, [2], [2]) is None


def test_corpus_support_checks_original_revision_text_and_provider_record_value():
    source = {
        "url": "https://example.org/revision/12",
        "revision": 12,
        "text": "Source passage",
    }
    row = {
        "url": "https://example.org/table",
        "revision": "digest",
        "record": "standings:33",
        "text": "2 points",
    }
    inventory = {DIAGNOSE["source_key"](source)}, {"standings:33": "2 points"}
    assert DIAGNOSE["known_sources"]([source, row], inventory) == [True, True]
    assert DIAGNOSE["known_sources"](
        [dict(source, revision=11), dict(row, text="3 points")], inventory
    ) == [False, False]


def test_missing_named_passage_uses_alternate_corpus_review_before_attribution():
    turn = {
        "id": "sample",
        "lang": "en",
        "topic": "victory",
        "expected": "A supported historic result.",
        "evidence": [
            {"text": "A score.", "url": "https://example.org/r/1", "revision": 1}
        ],
    }
    chat = {
        "passed": False,
        "refs": [],
        "ranking": {"candidates": [], "selected_refs": []},
    }
    inventory = set(), {}
    reviewed, _ = DIAGNOSE["prepare_case"](
        turn, chat, {}, inventory, lambda: {"witness": ["alternate"]}
    )
    assert reviewed["category"] == "evidence_absent_from_first_ten"
    absent, _ = DIAGNOSE["prepare_case"](
        turn, chat, {}, inventory, lambda: {"witness": []}
    )
    assert (
        absent["category"] == "evidence_absent_from_corpus"
        and absent["recall_at_ten"] is None
    )
