import json
from pathlib import Path
import runpy
import sys

import pytest

from kg_rag_pipeline import bilingual_hybrid, bilingual_open, bilingual_supporters


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def wave(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    runner = runpy.run_path(str(ROOT / "scripts/examine-club-wave.py"))
    qa = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
    verify = runpy.run_path(str(ROOT / "scripts/verify-club-wave.py"))
    monkeypatch.setattr(sys.modules["sqlite3"], "sqlite_version_info", (3, 51, 3))
    stage = tmp_path / "candidate"
    prior = tmp_path / "predecessor"
    stage.mkdir()
    prior.mkdir()

    def write(path, payload):
        path.write_text(json.dumps(payload), encoding="utf-8")
        return qa["sha"](path.read_bytes())

    return runner, qa, verify, stage, prior, write


@pytest.fixture
def pins(wave, tmp_path):
    runner, qa, verify, stage, prior, write = wave
    data = tmp_path / "exam"
    data.mkdir()
    qa["DATA"] = data
    version = {"code": "SA", "clubs": [{"id": 1, "stories": []}], "passages": {}}
    edition = write(stage / "edition.json", version)
    write(prior / "edition.json", version)
    exam = write(data / "holdout-SA.json", {"clubs": {"1": {}}})
    write(data / "exam-SA.json", {"1": []})
    freeze = write(data / "holdout-freeze.json", {"editions": {"SA": exam}})
    feeds = {"matches": "pinned"}
    qa["source_pins"] = lambda _: feeds
    seal = write(data / "holdout-inputs.json", {
        "freeze_sha256": freeze, "competitions": {"SA": {"provider_sha256": feeds}},
    })
    receipt = {
        "scope": "full_league", "holdout_sha256": exam,
        "grader_contract_sha256": qa["sha"](qa["GRADER"].encode()),
        "edition_sha256": edition, "freeze_sha256": freeze,
        "input_seal_sha256": seal, "source_sha256": feeds, "clubs": {"1": {}},
    }
    receipt["receipt_sha256"] = qa["signature"](receipt)
    write(prior / "holdout.json", receipt)
    index = tmp_path / "index.zip"
    index.write_bytes(b"example")
    return receipt, index


@pytest.mark.parametrize("broken", ["edition", "index", "receipt", "exam"])
def test_preflight_rejects_changed_inputs(wave, pins, monkeypatch, broken):
    runner, qa, verify, stage, prior, write = wave
    receipt, index = pins
    model = type("Model", (), {"sha": "model"})()
    archive = runner["ARCHIVE"]
    metadata = {"edition": receipt["edition_sha256"], "league": "SA",
                "archive": qa["sha"](archive.read_bytes())}
    monkeypatch.setattr(bilingual_hybrid, "LocalModel", lambda port: model)
    monkeypatch.setattr(bilingual_hybrid, "Index", lambda *_: type("Index", (), {"pins": metadata})())
    monkeypatch.setattr(bilingual_hybrid, "local_reranker", lambda port: pytest.fail("Preflight reached a model probe"))
    if broken == "edition":
        write(stage / "edition.json", {"code": "SA", "clubs": [{"id": 1, "stories": []}],
                                       "passages": {}, "changed": True})
    elif broken == "index":
        metadata["archive"] = "stale"
    elif broken == "receipt":
        write(prior / "holdout.json", {**receipt, "tampered": True})
    else:
        write(qa["DATA"] / "holdout-SA.json", {"clubs": {}})
    with pytest.raises(ValueError, match="holdout|Index|source seal"):
        runner["preflight"]("SA", stage, index, prior / "holdout.json", qa, verify)


def test_exact_grading_input_required_for_predecessor_reuse(wave, tmp_path, monkeypatch):
    _, qa, _, _, _, _ = wave
    grade = qa["grade_club"]
    turn = {"id": "one", "question": "Who won?", "lang": "en", "topic": "result",
            "expected": "Home", "evidence": []}
    club = {"provider_id": 1, "turns": [turn]}
    rows = {"one": {"response": "Home won.", "refs": ["key"]}}
    opened = {"key": {"ref": "source-one", "record": {"ground": "Home"}}}
    stamp = qa["signature"]([qa["GRADER"], qa["grader_input"](club, rows, opened)[1]])
    verdict = {"fact_ok": True, "language_ok": True, "citation_ok": True, "reason": "Verified."}
    baseline = {"receipt_sha256": "old-receipt", "clubs": {
        "1": {"grader": {"input_sha256": stamp}, "receipts": {"one": {"grade": verdict}}},
    }}
    calls = []
    def evaluator(prompt, timeout):
        calls.append(prompt)
        return {"answer": json.dumps({"judgments": [{"case": 1, **verdict}]}), "elapsed_s": 0.1}
    monkeypatch.setitem(grade.__globals__, "terra", evaluator)
    monkeypatch.setitem(grade.__globals__, "CACHE", tmp_path / "cache")
    assert grade(club, rows, opened, 10, baseline)["reused_from"] == "old-receipt"
    assert calls == []
    assert "reused_from" not in grade(club, {"one": {**rows["one"], "response": "Away won."}}, opened, 10, baseline)
    assert "reused_from" not in grade(club, rows, {"key": {**opened["key"], "record": {"ground": "Away"}}}, 10, baseline)
    assert len(calls) == 2


def test_wave_summary_reconciles_existing_receipts(wave):
    runner, _, _, _, _, _ = wave
    timing = dict(holdout_receipt="new", edition_sha256="edition", frozen_grade_hits=17,
                  preexisting_grade_hits=0, newly_graded=1, newly_graded_attempts=2,
                  shared_seconds=10, independent_seconds=90)
    verification = dict(competition="DED", receipt="new", edition_sha256="edition",
                        identical_grading_inputs=17, qualified=["1", "2"], previously_qualified=["1"],
                        independent=[399, 432], prior_independent=[397, 432], shared=[432, 432],
                        targets={"2": {}}, lost_qualifications=[], lost_critical_cases=[], wave_passed=True)
    result = runner["wave_summary"](timing, verification, {"phases_seconds": {"diagnosis": 5}})
    assert result["newly_qualified"] == ["2"]
    assert result["grading"]["newly_graded_attempts"] == 2
    assert result["phases_seconds"] == {"diagnosis": 5, "shared_seconds": 10, "independent_seconds": 90}
    with pytest.raises(ValueError, match="disagree"):
        runner["wave_summary"]({**timing, "frozen_grade_hits": 16}, verification, {})


def test_bilingual_open_person_and_dutch_rivalry_intent():
    assert bilingual_open.english_open_story_hint("who from the club past achieved something memorable")["person"]
    pilot = {
        "member": ("DED", {}, {"name": "Example", "short": "Example"}),
        "stories": {"coach": {"topic": "legend",
                              "answer": {"en": "Coach Smith won promotion in 2012.",
                                         "nl": "Trainer Smith leidde de club in 2012 naar promotie."},
                              "followup": {"nl": "Hij was trainer."}}},
    }
    assert bilingual_open.choose(pilot, "Wie uit het verleden heeft veel voor Example betekend?", "nl") == pilot["stories"]["coach"]
    assert bilingual_supporters.language("welke rivaliteit leeft hier al jaren", "nl", {"language": "en"}) == "nl"
