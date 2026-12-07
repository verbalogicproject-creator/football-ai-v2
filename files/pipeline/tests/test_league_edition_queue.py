"""Offline queue checks, including input staleness and diagnosed failure routing."""
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("league_edition", ROOT / "scripts/league-edition.py")
league = importlib.util.module_from_spec(spec)
spec.loader.exec_module(league)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf8")


def test_queue_routes_only_current_diagnoses_and_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr(league, "ROOT", tmp_path)
    data = tmp_path / "files/research/europe"
    roster = data / "roster.json"
    write(roster, {"body": {"teams": [{"id": 471}]}})
    manifest = {"schema": 1, "competition": "SA", "season": "2026", "inputs": {"roster": {"path": str(roster), "sha256": league.sha(roster)}}, "coverage": {"distinct_subjects": {"legend": 2}, "minimum_eras": 1}}
    stage = tmp_path / "stage"
    edition = stage / "edition.json"
    write(edition, {"code": "SA", "season": "2026", "clubs": [{"id": 471, "stories": [{"id": "one", "topic": "legend", "subject": "One", "era": 2010}]}]})
    for name in ("holdout-SA.json", "holdout-freeze.json", "holdout-inputs.json"):
        write(data / name, {"name": name})
    signature = lambda value: json.dumps(value, sort_keys=True)
    result = {"scope": "full_league", "matches_current_inputs": True, "holdout_sha256": league.sha(data / "holdout-SA.json"), "freeze_sha256": league.sha(data / "holdout-freeze.json"), "input_seal_sha256": league.sha(data / "holdout-inputs.json"), "source_sha256": {"teams": "pin"}, "runtime_sha256": {"engine": "pin"}, "edition_sha256": league.sha(edition)}
    result["receipt_sha256"] = signature(result)
    write(stage / "holdout.json", result)
    cases = {str(i): {"category": category, "topic": "legend", "lang": "en"} for i, category in enumerate(league.ROUTES)}
    diag = {"cases": cases, "chat_receipt_sha256": result["receipt_sha256"], "holdout_sha256": result["holdout_sha256"], "runtime_sha256": result["runtime_sha256"], "edition_sha256": result["edition_sha256"]}
    diag["receipt_sha256"] = signature(diag)
    write(stage / "retrieval-diagnostics.json", diag)
    monkeypatch.setattr(league.runpy, "run_path", lambda _: {"signature": signature, "source_pins": lambda code, data: {"teams": "pin"}, "runtime_digests": lambda: {"engine": "pin"}})
    queue = league.queue(manifest, stage)
    assert queue["diagnostics"] == "current"
    assert queue["counts_by_route"] == {"wiki-source": 2, "replay": 1, "retrieval-evaluation": 1, "ranking-evaluation": 1, "answer-construction": 1}
    write(data / "holdout-SA.json", {"changed": True})
    queue = league.queue(manifest, stage)
    assert queue["diagnostics"] == "stale"
    assert queue["counts_by_route"] == {"wiki-source": 1, "replay": 1, "retrieval-evaluation": 1}
    write(roster, {"body": {"teams": []}})
    assert league.queue(manifest, stage) == {"status": "stale_manifest", "refresh_inputs": ["roster"], "work": []}


def test_real_manifest_pins_are_reproducible():
    assert league.make_manifest("SA") == league.read(ROOT / "release/europe/edition-SA.json")
