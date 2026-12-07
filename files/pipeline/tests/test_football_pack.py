import hashlib
import json
from pathlib import Path

import pytest

from kg_rag_pipeline.football import FIELDS, answer, fixtures, graph, parse_csv
from kg_rag_pipeline.pack_store import install


def test_frozen_reference_exam(tmp_path):
    pytest.importorskip("fastapi")
    from kg_rag_pipeline.pack_server import create_app
    from test_league_import import ASGIClient

    bundle = Path(__file__).resolve().parents[3] / "release/football-fixtures-v1.json"
    reference = json.loads(bundle.read_text(encoding="utf-8"))
    archive = install("football", tmp_path) / "v1.sqlite"
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == reference["provenance"]["sha256"]
    expected = {str(s["fields"]["id"]): s["fields"] for s in reference["sources"]}
    client = ASGIClient(create_app(tmp_path))
    api = "/api/projects/exam"
    statuses = dict(answered="answered", clarify="clarification_needed",
                    missing="insufficient_evidence", no_match="insufficient_evidence")
    for case in reference["examples"]:
        payload = {"question": case["question"]}
        result = client.post(api + "/ask", json=payload).json()
        assert result["status"] == statuses[case["status"]]
        assert sorted(result["refs"]) == case["expected"]
        for key in result["refs"]:
            source = client.get(api + "/source/" + key).json()
            assert source["table"] == "match_history"
            assert source["original"] == expected[key] == source["effective"]
        if case["status"] == "answered":
            assert result["text"] == case["summary"]
        elif case["status"] == "clarify":
            for key, label in result["labels"].items():
                assert expected[key]["match_date"] in label
                chosen = client.post(api + "/ask", json={**payload, "selected": key}).json()
                assert chosen["refs"] == [key] and chosen["status"] == "answered"
        elif case["status"] == "missing":
            assert "2025-03-16" in result["text"] and "Scorer events are missing" in result["text"]
        else:
            assert "No matching fixture" in result["text"]


def test_install_references_and_limits(tmp_path):
    pack = install("football", tmp_path)
    assert install("football", tmp_path) == pack
    rows = fixtures(pack)
    assert set(rows) == {"225652", "228920"}
    assert (
        answer(rows, "What was the Arsenal–Chelsea score?")["status"]
        == "clarification_needed"
    )
    assert (
        answer(rows, "Who scored for Arsenal on 2025-03-16?")["status"]
        == "insufficient_evidence"
    )
    assert answer(rows, "Who won Arsenal on 2025-03-16?")["refs"] == ["228920"]
    assert all(e["ref"] in rows for e in graph(rows)["edges"])


def test_csv_validation(tmp_path):
    rows = fixtures(install("football", tmp_path))
    header = ",".join(FIELDS) + "\n"
    with pytest.raises(ValueError, match="duplicate"):
        parse_csv(header + "2025-03-16,Arsenal,Chelsea,9,8,test", rows)
    with pytest.raises(ValueError, match="CSV line 3: ft_away"):
        parse_csv(header + "2025-01-01,A,B,1,2,test\n2025-02-01,C,D,1,no,test", rows)


def test_query_preserves_fixture_constraints(tmp_path):
    rows = fixtures(install("football", tmp_path))
    assert (
        answer(rows, "Who scored Arsenal's goal on March 16?")["status"]
        == "insufficient_evidence"
    )
    assert answer(rows, "Arsenal vs Barcelona on 2025-03-16 score?")["refs"] == []
    assert answer(rows, "Arsenal results in 2021?")["refs"] == []


@pytest.mark.parametrize("verb", ["played", "beat", "hosted", "vs"])
def test_opponent_substitution(tmp_path, verb):
    rows = fixtures(install("football", tmp_path))
    question = f"What was the score when Arsenal {verb} Chelsea on 16 March 2025?"
    assert answer(rows, question)["refs"] == ["228920"]
    for changed in (
        question.replace("Chelsea", "Barcelona"),
        question.replace("Arsenal", "Barcelona"),
        question.replace("16 March", "29 March"),
    ):
        result = answer(rows, changed)
        assert result["status"] == "insufficient_evidence"
        assert result["refs"] == []


def test_competition_and_range(tmp_path):
    rows = fixtures(install("football", tmp_path))
    q = "What was the Premier League result for Arsenal on March 16, 2025?"
    assert answer(rows, q)["refs"] == ["228920"]
    assert (
        answer(rows, q.replace("Premier League", "Champions League"))["status"]
        == "insufficient_evidence"
    )
    q = "What was the Arsenal–Chelsea score across 2024–30?"
    prompt = answer(rows, q)
    assert prompt["status"] == "clarification_needed"
    assert "stored" in prompt["text"]
    assert (
        answer(rows, prompt["followup"])["text"]
        == "Across 2 stored fixtures: Arsenal 2, Chelsea 1."
    )
