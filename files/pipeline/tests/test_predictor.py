import json

import pytest

from kg_rag_pipeline import fan_voice, football_data as fd
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install, journal
from test_league_import import ASGIClient


@pytest.fixture
def preview(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    install("football", workspace)
    monkeypatch.setattr(fd, "utc", lambda: "2026-12-06T23:00:00Z")
    monkeypatch.setattr(fan_voice, "credential", lambda _: None)

    def offline(*_):
        raise OSError("offline")

    def open_app():
        return ASGIClient(create_app(workspace, fetch_resource=offline))

    return open_app, workspace


def send(client, message, project="trial", **options):
    response = client.post(f"/api/projects/{project}/predictor/chat", json={"message": message, **options})
    assert response.status_code == 200, response.text
    return response.json()


def test_forecast_reuses_receipt_and_thread_survives_restart(preview):
    open_app, _ = preview
    client = open_app()
    turn = send(client, "Forecast the next Liverpool match")
    forecast = turn["forecast"]
    assert forecast["issued"] < forecast["fixture"]["kickoff"]
    assert sum(forecast["probabilities"]) == pytest.approx(1)
    assert client.get(turn["receipt_url"]).status_code == 200
    for fact in turn["facts"]:
        for ref in fact["refs"]:
            assert client.get(f"/api/projects/trial/source/{ref}").status_code == 200

    thread = turn["conversation_id"]
    replay = open_app()
    form = send(replay, "What about their away form?", conversation_id=thread)
    assert any("away league matches" in fact["text"] for fact in form["facts"])
    followup = send(replay, "What are the probabilities?", conversation_id=thread)
    assert followup["forecast"]["id"] == forecast["id"]
    assert len(replay.get(f"/api/projects/trial/predictor/history/{thread}").json()["turns"]) == 3
    assert replay.get(f"/api/projects/other/predictor/history/{thread}").json()["turns"] == []
    assert replay.get(turn["receipt_url"].replace("/trial/", "/other/")).status_code == 404


def test_completed_match_keeps_its_original_receipt(preview, monkeypatch):
    open_app, ws = preview
    client = open_app()
    future = send(client, "Forecast the next Liverpool match")
    game = future["forecast"]["fixture"]
    resource = "matchday-PL-2026-matches"

    def observe(status, checked, score):
        with journal(ws, "trial", True) as db:
            data = json.loads(db.execute(
                "select v.data from feed_state s join feed_versions v on s.version=v.id where s.resource=?",
                (resource,),
            ).fetchone()[0])
            fixture = next(item for item in data["matches"] if item["id"] == game["id"])
            fixture.update(status=status, score={**fixture["score"], "fullTime": score})
            fd.store(db, resource, data, checked)
        monkeypatch.setattr(fd, "utc", lambda: checked)

    observe("FINISHED", "2026-12-31T23:00:00Z", {"home": 2, "away": 1})
    past = send(client, "Show this fixture", club_id="PL-2026-64", fixture_id=str(game["id"]))
    assert past["forecast"]["id"] == future["forecast"]["id"]
    assert past["forecast"]["result"]["score"] == {"home": 2, "away": 1}
    assert any("2-1 full time" in f["text"] for f in past["facts"])


def test_unsupported_expired_and_ambiguous(preview, monkeypatch):
    open_app, _ = preview
    client = open_app()
    both = send(client, "Liverpool v Everton")
    assert len(both["choices"]) >= 2
    choice = both["choices"][0]["id"]
    resolved = send(client, "Liverpool v Everton", club_id=both["club_id"], fixture_id=choice)
    assert resolved["fixture_id"] == choice and not resolved["choices"]

    unqualified = send(client, "Next Sevilla match")
    assert unqualified["forecast"] is None
    assert any("does not cover" in f["text"] for f in unqualified["facts"])
    monkeypatch.setattr(fd, "utc", lambda: "2026-11-30T23:00:00Z")
    expired = send(client, "Forecast the next Liverpool match", project="stale")
    assert expired["forecast"] is None


def test_postponed_fixture_does_not_create_a_new_forecast(preview):
    open_app, workspace = preview
    client = open_app()
    saved = send(client, "Forecast the next Liverpool match")["forecast"]
    fixture = saved["fixture"]
    resource = "matchday-PL-2026-matches"
    with journal(workspace, "trial", True) as db:
        data = json.loads(db.execute(
            "select v.data from feed_state s join feed_versions v on v.id=s.version where s.resource=?",
            (resource,),
        ).fetchone()[0])
        game = next(game for game in data["matches"] if game["id"] == fixture["id"])
        game.update(status="POSTPONED")
        fd.store(db, resource, data, fd.utc())
    turn = send(client, "Show this fixture", club_id="PL-2026-64", fixture_id=str(fixture["id"]))
    assert any("Postponed" in fact["text"] for fact in turn["facts"])
    assert turn["forecast"]["id"] == saved["id"]
    assert turn["forecast"]["result"]["state"] == "rescheduled"
    with journal(workspace, "trial") as db:
        assert db.execute("select count(*) from match_forecasts").fetchone()[0] == 1


def test_only_verified_luna_wording_is_displayed(preview, monkeypatch):
    open_app, _ = preview
    client = open_app()
    monkeypatch.setattr(fan_voice, "credential", lambda _: "test")
    monkeypatch.setattr(fan_voice, "generate", lambda *args: {"explanation": "Liverpool scored 50."})
    rejected = send(client, "Forecast the next Liverpool match")
    assert rejected["mode"] == "offline" and "50" not in rejected["explanation"]
    monkeypatch.setattr(fan_voice, "generate", lambda key, prompt, data, schema: {"explanation": data["options"][1]})
    accepted = send(client, "Forecast the next Liverpool match")
    assert accepted["mode"] == fan_voice.MODEL
