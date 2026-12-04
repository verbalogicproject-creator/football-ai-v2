import json
from copy import deepcopy
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from test_league_import import ASGIClient

from kg_rag_pipeline import fan_voice
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install, journal
from kg_rag_pipeline.wiki_bundles import project_knowledge, validate_bundle

SPECIMEN = Path(__file__).parent / "data/wiki_source_contract_v1.json"
ROOT = "/api/projects/sample/wiki-bundles"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    calls = []
    provider = {
        "competition": {
            "id": 2014,
            "code": "PD",
            "name": "Primera Division",
            "type": "LEAGUE",
        },
        "season": {"id": 430, "startDate": "2026-08-01", "endDate": "2027-05-30"},
        "filters": {"season": 2026},
        "teams": [
            {
                "id": 81,
                "name": "FC Barcelona",
                "shortName": "Barça",
                "squad": [
                    {"id": 123, "name": "Example Player", "position": "Midfield"},
                ],
            },
            {"id": 99, "name": "Other FC", "shortName": "Other"},
        ],
    }

    def fetch(path, envfile):
        calls.append(path)
        if provider.get("failed"):
            raise ValueError("Provider unavailable.")
        return deepcopy(provider)

    monkeypatch.setattr(fan_voice, "credential", lambda _: None)
    install("football", tmp_path)
    client = ASGIClient(create_app(tmp_path, fetch))
    return client, provider, calls, tmp_path


def posted(client, path, payload, status=200):
    result = client.post(path, json=payload)
    assert result.status_code == status, result.text
    return result.json()


def get(client, path, status=200):
    result = client.get(path)
    assert result.status_code == status, result.text
    return result.json()


def resolve(client, **extra):
    return posted(
        client,
        ROOT + "/resolve-club",
        {"competition": "PD", "season": 2026, "club_id": 81, **extra},
    )


def test_released_v1_contract_and_offline_exact_scope(lab):
    client, _, calls, workspace = lab
    specimen = json.loads(SPECIMEN.read_text())
    assert validate_bundle(specimen) == specimen
    assert get(client, ROOT) == {"bundles": []}
    posted(client, ROOT, specimen, 409)
    assert not calls
    verified = resolve(client)
    assert verified["destination"] == specimen["destination"]
    assert verified["squad"]["players"] == [
        {"id": 123, "name": "Example Player", "position": "Midfield"}
    ]
    assert calls == ["competitions/PD/teams?season=2026"]
    assert get(client, "/api/projects/sample/league-imports")["batches"] == []
    saved = posted(client, ROOT, specimen)
    assert saved["accepted"] == 1 and saved["review"] == 0
    assert posted(client, ROOT, specimen) == saved
    detail = get(client, ROOT + "/" + saved["job_id"])
    assert detail["bundle"] == specimen
    ref = detail["claims"][0]["ref"]
    knowledge = get(client, ROOT + "/knowledge")
    assert len(knowledge) == 1
    assert {claim["ref"] for claim in knowledge[0]["claims"]} == {ref, "fd-squad-1-123"}
    with journal(workspace, "sample") as db:
        assert project_knowledge(db) == knowledge
    graph = get(client, "/api/projects/sample")["graph"]
    assert graph["nodes"]["provider-player:123"] == "Example Player"
    assert any(
        edge["ref"] == ref and edge["source"] == "provider-club:81"
        for edge in graph["edges"]
    )
    assistant = posted(
        client,
        "/api/projects/sample/fans/chat",
        {"club_id": "PD-2026-81", "message": "Tell me about the stadium"},
    )
    assert "Camp Nou" in assistant["response"] and assistant["facts"][0]["refs"] == [
        ref
    ]
    squad = posted(
        client,
        "/api/projects/sample/fans/chat",
        {"club_id": "PD-2026-81", "message": "Who was in our 2026 squad?"},
    )
    assert squad["facts"][0]["refs"] == ["fd-squad-1-123"]
    foreign = posted(
        client,
        "/api/projects/sample/fans/chat",
        {"club_id": "PD-2026-81", "message": "Who was in our 2024 squad?"},
    )
    assert foreign["facts"] == []
    assert calls == ["competitions/PD/teams?season=2026"]

    question = "/api/projects/sample/ask"
    ground = posted(client, question, {"question": "What is Barcelona’s stadium?"})
    assert ground["status"] == "answered" and "Camp Nou" in ground["text"]
    assert ground["refs"] == [ref] and ground["labels"][ref] == "FC Barcelona · Infobox"
    streaming = client.post(
        question, json={"question": "What is Barcelona’s stadium?", "stream": True}
    )
    assert streaming.status_code == 200
    streamed = [json.loads(line) for line in streaming.text.splitlines()]
    assert streamed == [{"text": ground["text"]}, ground]
    roster = posted(
        client, question, {"question": "Who was in FC Barcelona’s 2026 squad?"}
    )
    assert roster["status"] == "answered" and roster["refs"] == ["fd-squad-1-123"]
    old_roster = posted(
        client, question, {"question": "Who was in FC Barcelona’s 2024 squad?"}
    )
    assert old_roster["status"] == "insufficient_evidence" and old_roster["refs"] == []
    fixture = posted(
        client,
        question,
        {
            "question": "What was the score when Arsenal hosted Chelsea on March 16, 2025?"
        },
    )
    assert fixture["status"] == "answered" and fixture["refs"] == ["228920"]


def test_bundle_review_cross_entity_graph_undo_and_older_receipts(lab):
    client, _, _, _ = lab
    specimen = json.loads(SPECIMEN.read_text())
    resolve(client)
    posted(client, ROOT, specimen)
    later = deepcopy(specimen)
    later["job_id"] = "a" * 32
    later["topics"] = ["heroes"]
    later["entities"].append({"id": "wp:es:221", "label": "A Player"})
    later["claims"] = [
        {
            **later["claims"][0],
            "subject": "wp:es:221",
            "object": "Q7156",
            "predicate": "played_for",
            "value": "FC Barcelona",
            "topic": "heroes",
            "status": "review",
            "valid_at": "2023–24",
        }
    ]
    saved = posted(client, ROOT, later)
    assert saved["review"] == 1 and saved["accepted"] == 0
    route = ROOT + "/" + later["job_id"]
    ref = get(client, route)["claims"][0]["ref"]
    assert all(
        c["ref"] != ref
        for member in get(client, ROOT + "/knowledge")
        for c in member["claims"]
    )
    assert not any(
        edge["ref"] == ref
        for edge in get(client, "/api/projects/sample")["graph"]["edges"]
    )
    accepted = posted(client, route + "/review", {"index": 0, "decision": "accept"})
    assert accepted["accepted"] == 1
    graph = get(client, "/api/projects/sample")["graph"]
    assert any(
        edge["ref"] == ref
        and edge["source"] == "wiki-entity:wp:es:221"
        and edge["target"] == "provider-club:81"
        for edge in graph["edges"]
    )
    assert graph["nodes"]["wiki-entity:wp:es:221"] == "A Player"
    fan = posted(
        client,
        "/api/projects/sample/fans/chat",
        {"club_id": "PD-2026-81", "message": "What about our heroes?"},
    )
    assert fan["facts"][0]["refs"] == [ref] and "2023–24" in fan["response"]
    posted(client, route + "/review", {"index": 0, "decision": "reject"})
    posted(client, route + "/review", {"index": 0, "decision": "accept"})
    posted(client, route + "/review", {"index": 0, "decision": "accept"})
    assert posted(client, route + "/undo", {})["undone"]
    knowledge = get(client, ROOT + "/knowledge")
    assert any(c.get("value") == "Camp Nou" for c in knowledge[0]["claims"])
    assert all(c["ref"] != ref for c in knowledge[0]["claims"])
    evidence = get(client, f"/api/projects/sample/source/{ref}")["original"]
    assert evidence["undone"] and evidence["valid_at"] == "2023–24"
    assert [row["decision"] for row in evidence["review_history"]] == [
        "accept",
        "reject",
        "accept",
    ]
    assert get(client, "/api/projects/other/wiki-bundles") == {"bundles": []}
    get(client, f"/api/projects/other/source/{ref}", 404)


@pytest.mark.parametrize(
    "change", ["version", "project", "revision", "url", "entity", "checked"]
)
def test_import_rejects_invalid_bundle_without_network(lab, change):
    client, _, calls, _ = lab
    specimen = json.loads(SPECIMEN.read_text())
    if change == "version":
        specimen["schema_version"] = 2
    elif change == "project":
        specimen["destination"]["project"] = "other"
    elif change == "revision":
        specimen["claims"][0]["source"]["revision"] = 3
    elif change == "url":
        specimen["claims"][0]["source"]["url"] = (
            "https://en.wikipedia.org.example.com/wiki/Special:PermanentLink/1388972622"
        )
    elif change == "entity":
        specimen["claims"][0]["object"] = "Q123"
    else:
        specimen["claims"][0]["source"]["checked"] = "2026-12-04T11:00:00"
    posted(client, ROOT, specimen, 400)
    assert not calls and get(client, ROOT) == {"bundles": []}


def test_club_resolution_confirmation_and_failed_squad_refresh(lab):
    client, provider, calls, _ = lab
    specimen = json.loads(SPECIMEN.read_text())
    destination = resolve(client)["destination"]
    assert resolve(client)["destination"] == destination
    assert calls == ["competitions/PD/teams?season=2026"]
    specimen["subject"]["label"] = "Un club de Barcelone"
    specimen["entities"] = [specimen["subject"]]
    posted(client, ROOT, specimen, 409)
    posted(
        client,
        ROOT + "/resolve-club",
        {
            "competition": "PD",
            "season": 2026,
            "club_id": 81,
            "subject": specimen["subject"],
        },
        400,
    )
    resolve(client, subject=specimen["subject"], confirm_subject=True)
    posted(client, ROOT, specimen)
    posted(
        client,
        ROOT + "/resolve-club",
        {
            "competition": "PD",
            "season": 2026,
            "club_id": 99,
            "subject": specimen["subject"],
            "confirm_subject": True,
        },
        409,
    )
    original = get(client, "/api/projects/sample/source/fd-squad-1-123")["original"]
    provider["teams"][0]["squad"][0]["name"] = "Changed Player"
    changed = resolve(client, refresh=True)
    assert changed["squad"]["players"][0]["name"] == "Changed Player"
    assert (
        get(client, "/api/projects/sample/source/fd-squad-1-123")["original"]
        == original
    )
    provider["failed"] = True
    posted(
        client,
        ROOT + "/resolve-club",
        {"competition": "PD", "season": 2026, "club_id": 81, "refresh": True},
        400,
    )
    assert resolve(client)["squad"] == changed["squad"]
    different_payload_same_job = deepcopy(specimen)
    different_payload_same_job["claims"][0]["value"] = "Different Ground"
    posted(client, ROOT, different_payload_same_job, 409)


def test_rival_object_reuses_unique_provider_identity_in_same_season(lab):
    client, _, _, _ = lab
    resolve(client)
    resolve(client, club_id=99)
    specimen = json.loads(SPECIMEN.read_text())
    specimen["entities"].append(dict(id="Q99", label="Other"))
    specimen["topics"] = ["rivals"]
    claim = specimen["claims"][0]
    claim.update(topic="rivals", predicate="rival_of", object="Q99", value="Other")
    claim["source"]["passage"] = "Test passage naming Other as a rival."
    posted(client, ROOT, specimen)
    graph = get(client, "/api/projects/sample")["graph"]
    assert any(e["source"] == "provider-club:81" and e["target"] == "provider-club:99"
               and e["relation"] == "rival of" for e in graph["edges"])


def test_primary_source_requires_exact_excerpt_fingerprint(lab):
    from hashlib import sha256
    client, _, _, _ = lab
    specimen = json.loads(SPECIMEN.read_text())
    resolve(client)
    specimen["schema_version"] = 2
    source = dict(type="primary", title="Archive", publisher="Example club",
                  url="https://example.org/archive", passage="Season review",
                  published=None, checked="2025-05-10T12:00:00Z", sha256="0" * 64)
    specimen["claims"][0]["source"] = source
    posted(client, ROOT, specimen, 400)
    source["sha256"] = sha256(source["passage"].encode()).hexdigest()
    posted(client, ROOT, specimen)
    ref = get(client, ROOT + "/" + specimen["job_id"])["claims"][0]["ref"]
    sheet = get(client, "/api/projects/sample/source/" + ref)
    assert sheet["table"] == source["publisher"]
    assert sheet["citation"] == dict(source, official_refs=[])
