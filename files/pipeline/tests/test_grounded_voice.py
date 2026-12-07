from kg_rag_pipeline import fan_voice, grounded_voice
from kg_rag_pipeline.pack_store import install
from kg_rag_pipeline.pack_server import create_app
from test_league_import import ASGIClient


def test_project_scoped_voice_replay_and_outage(tmp_path, monkeypatch):
    install("football", tmp_path)
    client = ASGIClient(create_app(tmp_path))
    monkeypatch.setattr(fan_voice, "credential", lambda _: None)
    calls = []

    def provider(_, instruction, data, schema):
        calls.append(data)
        if instruction == grounded_voice.JUDGE:
            return {"ok": True}
        facts = data["facts"]
        return {
            "spans": [
                {
                    "text": facts[0] if facts else "I'd take the point.",
                    "fact": 0 if facts else -1,
                }
            ]
        }

    monkeypatch.setattr(
        grounded_voice,
        "configured",
        lambda project: ("local-test", provider) if project == "voice" else None,
    )
    body = dict(
        club_id="PL-2026-57", message="What was the score at Chelsea in November?"
    )
    api = "/api/projects/voice"
    a = client.post(api + "/fans/chat", json=body).json()
    assert a["mode"] == "local-test" and "1–1" in a["response"]
    ref = a["sources"][0]["url"]
    assert client.get(ref).json()["effective"]["away_team"] == "Arsenal"
    body.update(
        conversation_id=a["conversation_id"], message="Would you take the point?"
    )
    social = client.post(api + "/fans/chat", json=body).json()
    assert social["response"] == "I'd take the point." and social["sources"] == []

    def down(*args):
        raise OSError("test outage")

    monkeypatch.setattr(
        grounded_voice, "configured", lambda project: ("local-test", down)
    )
    body["message"] = "And when they came to us in March?"
    result = client.post(api + "/fans/chat/stream", json=body)
    assert result.status_code == 200 and "offline" in result.text
    saved = client.get(api + "/fans/PL-2026-57/latest-conversation").json()["turns"]
    assert saved[0]["sources"] == a["sources"]
    assert saved[-1]["persona"]["voice_status"] == "provider_unavailable"
    assert "1–0" in saved[-1]["response"]


def test_numeric_invention_and_missing_source_never_reach_semantic_checker():
    data = dict(facts=["We won 1-0."])
    for span in [
        dict(text="We won 4-0.", fact=0),
        dict(text="We won.", fact=-1),
        dict(text="Good result.", fact=3),
    ]:
        assert not grounded_voice.evaluate(None, None, data, dict(spans=[span]))
