"""Check the staged Berardi story and its original supporting passages offline."""
import json
import shutil
from pathlib import Path
from unittest.mock import patch

from kg_rag_pipeline import bilingual_supporters as bilingual, fan_voice, football_data
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install
from test_league_import import ASGIClient

ROOT = Path(__file__).resolve().parents[3]
PACK = ROOT / "files/pipeline/kg_rag_pipeline/packs/football"


def test_staged_berardi_bilingual_sources(tmp_path):
    shutil.copyfile(ROOT / "release/europe/staging/SA/edition.json", tmp_path / "bilingual-SA.json")
    for name in ("matchday-europe.json.gz", "club-bulletins.json", "identities-europe.json", "history-europe.json.gz", "results-europe.json.gz"):
        if (PACK / name).exists():
            shutil.copyfile(PACK / name, tmp_path / name)
    edition = bilingual.Editions(tmp_path)
    with patch.object(bilingual, "Editions", return_value=edition), patch.object(football_data, "utc", return_value="2026-12-06T00:00:00Z"), patch.object(fan_voice, "credential", return_value=None):
        workspace = tmp_path / "workspace"
        install("football", workspace)
        def offline(*args):
            raise OSError("offline")
        client = ASGIClient(create_app(workspace, fetch_resource=offline))
        cases = [
            ("en", "How did Domenico Berardi help Sassuolo reach Serie A?", "Academy graduate Domenico Berardi", "Tell me more", "157 goals"),
            ("it", "Come aiut\u00f2 Domenico Berardi il Sassuolo a raggiungere la Serie A?", "Il prodotto del vivaio Domenico Berardi", "Dimmi di pi\u00f9", "157 gol"),
        ]
        for lang, question, expected, follow, record in cases:
            endpoint = f"/api/projects/berardi-{lang}/fans/chat"
            def ask(message, conversation_id=None):
                response = client.post(endpoint, json={"club_id": "SA-2026-471", "message": message, "timezone": "UTC", "conversation_id": conversation_id})
                assert response.status_code == 200
                return response.json()
            result = ask(question)
            assert result["discussion"]["language"] == lang
            assert expected in result["response"]
            assert len(result["sources"]) == 2
            passages = []
            for source in result["sources"]:
                opened = client.get(source["url"])
                assert opened.status_code == 200
                passages.append(opened.json()["citation"]["passage"])
            assert any("Berardi" in p and "Player of the Year" in p and "promotion" in p for p in passages)
            assert any("Berardi" in p and "157 gol" in p for p in passages)
            assert record in ask(follow, result["conversation_id"])["response"]

        for lang, question, follow, expected in (
            ("en", "Who scored Sassuolo's first Serie A goal?", "Tell me more", "equalised"),
            ("it", "Chi segn\u00f2 il primo gol del Sassuolo in Serie A?", "Dimmi di pi\u00f9", "pareggio"),
        ):
            endpoint = f"/api/projects/zaza-{lang}/fans/chat"
            payload = {"club_id": "SA-2026-471", "message": question, "timezone": "UTC"}
            response = client.post(endpoint, json=payload)
            assert response.status_code == 200
            result = response.json()
            assert result["discussion"]["language"] == lang
            assert "Simone Zaza" in result["response"] and "Livorno" in result["response"]
            passages = []
            for source in result["sources"]:
                opened = client.get(source["url"])
                assert opened.status_code == 200
                passages.append(opened.json()["citation"]["passage"])
            assert len(passages) == 2
            assert any("Zaza" in p and "equalised" in p and "Napoli" in p for p in passages)
            assert any("Zaza" in p and "Livorno" in p and "primo gol" in p for p in passages)
            payload.update(message=follow, conversation_id=result["conversation_id"])
            assert expected in client.post(endpoint, json=payload).json()["response"]


def test_spanish_transfer_cases(tmp_path):
    candidate = json.loads((ROOT / "release/europe/staging/PD/edition.json").read_text(encoding="utf8"))
    # Exercise the missing-story boundary even after a later candidate fills the slot.
    alaves = next(c for c in candidate["clubs"] if c["id"] == 263)
    alaves["stories"] = [s for s in alaves["stories"] if s["topic"] != "rivalry"]
    (tmp_path / "bilingual-PD.json").write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf8")
    for name in ("matchday-europe.json.gz", "club-bulletins.json", "identities-europe.json", "history-europe.json.gz", "results-europe.json.gz"):
        if (PACK / name).exists():
            shutil.copyfile(PACK / name, tmp_path / name)
    edition = bilingual.Editions(tmp_path)
    with patch.object(bilingual, "Editions", return_value=edition), patch.object(football_data, "utc", return_value="2026-12-06T00:00:00Z"), patch.object(fan_voice, "credential", return_value=None):
        workspace = tmp_path / "workspace"
        install("football", workspace)
        def offline(*args):
            raise OSError("offline")
        client = ASGIClient(create_app(workspace, fetch_resource=offline))
        for club, question in [(78, "\u00bfC\u00f3mo se convirti\u00f3 Fernando Torres en un s\u00edmbolo del Atl\u00e9tico?"), (263, "\u00bfQui\u00e9n es el rival hist\u00f3rico del Alav\u00e9s?")]:
            result = client.post(f"/api/projects/spanish-{club}/fans/chat", json={"club_id": f"PD-2026-{club}", "message": question, "timezone": "UTC"}).json()
            passages = []
            for source in result["sources"]:
                opened = client.get(source["url"])
                assert opened.status_code == 200 and opened.json()["citation"]["passage"]
                passages.append(opened.json()["citation"]["passage"])
            if club == 78:
                assert "Torres" in result["response"] and "19" in result["response"] and result["sources"]
                assert any("Torres" in p and ("19" in p or "nineteen" in p.lower()) for p in passages)
            else:
                assert result["response"] == "Necesito otra fuente verificada para ese detalle."
                assert result["sources"] == []


def test_staged_alaves_rivalry_both_languages(tmp_path):
    shutil.copyfile(ROOT / "release/europe/staging/PD/edition.json", tmp_path / "bilingual-PD.json")
    for name in ("matchday-europe.json.gz", "club-bulletins.json", "identities-europe.json", "history-europe.json.gz", "results-europe.json.gz"):
        if (PACK / name).exists():
            shutil.copyfile(PACK / name, tmp_path / name)
    edition = bilingual.Editions(tmp_path)
    with patch.object(bilingual, "Editions", return_value=edition), patch.object(football_data, "utc", return_value="2026-12-06T00:00:00Z"), patch.object(fan_voice, "credential", return_value=None):
        workspace = tmp_path / "workspace"
        install("football", workspace)
        def offline(*args):
            raise OSError("offline")
        client = ASGIClient(create_app(workspace, fetch_resource=offline))
        cases = (
            ("en", "How did the rivalry with Mirand\u00e9s develop?", "Tell me more", "30 km"),
            ("es", "\u00bfC\u00f3mo surgi\u00f3 la rivalidad con el Mirand\u00e9s?", "Y luego", "30 km"),
        )
        for lang, question, follow, distance in cases:
            endpoint = f"/api/projects/alaves-{lang}/fans/chat"
            payload = {"club_id": "PD-2026-263", "message": question, "timezone": "UTC"}
            result = client.post(endpoint, json=payload).json()
            assert result["discussion"]["language"] == lang
            assert "2010" in result["response"] and "Mirand\u00e9s" in result["response"]
            assert len(result["sources"]) == 1
            opened = client.get(result["sources"][0]["url"])
            assert opened.status_code == 200
            citation = opened.json()["citation"]
            assert citation["revision"] == 1370333578 and citation["section"] == "Outside rivalries"
            assert "Mirand\u00e9s" in citation["passage"] and "2010s" in citation["passage"] and "30 km" in citation["passage"]
            payload.update(message=follow, conversation_id=result["conversation_id"])
            assert distance in client.post(endpoint, json=payload).json()["response"]

        for lang, question, follow in (
            ("en", "Why is Adelardo Rodr\u00edguez remembered at Atl\u00e9tico?", "Tell me more"),
            ("es", "\u00bfPor qu\u00e9 se recuerda a Adelardo Rodr\u00edguez en el Atl\u00e9tico?", "Y luego"),
        ):
            endpoint = f"/api/projects/adelardo-{lang}/fans/chat"
            payload = {"club_id": "PD-2026-78", "message": question, "timezone": "UTC"}
            result = client.post(endpoint, json=payload).json()
            assert result["discussion"]["language"] == lang
            assert "Adelardo" in result["response"] and "17" in result["response"] and "10" in result["response"]
            assert len(result["sources"]) == 1
            opened = client.get(result["sources"][0]["url"])
            assert opened.status_code == 200
            citation = opened.json()["citation"]
            assert citation["revision"] == 176539963
            assert all(word in citation["passage"] for word in ("Adelardo", "diecisiete", "diez", "553", "Koke"))
            payload.update(message=follow, conversation_id=result["conversation_id"])
            assert "553" in client.post(endpoint, json=payload).json()["response"]
