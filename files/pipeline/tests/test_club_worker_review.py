import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from club_workers import audit_claims, handoff, read


def response(value):
    return {"completed": True, "answer": json.dumps(value), "elapsed_s": 0.4,
            "usage": {"input_tokens": 3}}


def test_review_reopens_changed_source_and_checks_cached_output(tmp_path):
    candidate = {"answer": {"en": "Seven league wins.", "nl": "Zeven zeges in de competitie."},
                 "question": "League wins?", "refs": ["row"]}
    rows = {"row": {"passage": "Seven wins in the league."}}
    inputs = []
    def judge(prompt):
        inputs.append(prompt)
        return response({"items": [{"i": 0, "accepted": True, "reason": "Seven wins."}]})
    args = tmp_path, "Testclub", "nl", [candidate], rows
    assert not audit_claims(*args, invoke=judge)[1]
    assert audit_claims(*args, invoke=judge)[1]
    rows["row"]["passage"] = "Seven wins in the league, three in the cup."
    assert not audit_claims(*args, invoke=judge)[1]
    (tmp_path / "result.json").write_text("truncated", encoding="utf8")
    assert not audit_claims(*args, invoke=judge)[1]
    assert len(inputs) == 3
    assert "three in the cup" in inputs[-1]
    with pytest.raises(KeyError):
        audit_claims(tmp_path, "Testclub", "nl", [candidate], {}, invoke=judge)
    assert len(inputs) == 3


def test_malformed_review_keeps_attempt_cost_and_result_is_validated(tmp_path):
    outputs = iter([response({"verdict": "yes"}), response({"verdict": True})])
    def validate(value):
        if type(value.get("verdict")) is not bool:
            raise ValueError("Expected boolean verdict")
    result, cached = handoff(tmp_path, "review", "reviewer", "claim", lambda _:next(outputs), validate)
    assert result == {"verdict": True} and not cached
    receipt = read(tmp_path / "checkpoint.json")
    assert receipt["model_calls"] == 2 and receipt["elapsed_s"] == 0.8
    assert receipt["attempts"][0]["retry_reason"] == "Expected boolean verdict"
    assert receipt["review_wait_s"] >= 0
