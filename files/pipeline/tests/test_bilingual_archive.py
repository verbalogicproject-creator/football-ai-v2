"""Check archived evidence through the chat and saved-receipt entry points."""

from kg_rag_pipeline import (
    bilingual_archive as archive,
    football_data,
    supporter_history,
)
from test_bilingual_supporters import API, NOW, ask, client_for


def test_pinned_detail_switches_language_with_both_originals(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "SA-2026-98"
    first = ask(client, club, "Who designed the Milanello mascot?")
    assert "Warner Bros." in first["response"]
    source = first["sources"][0]
    citation = client.get(source["url"]).json()["citation"]
    assert first["response"] in citation["passage"]
    assert citation["id"].startswith("wp-en-") and citation["attribution"]
    assert citation["section"] and str(citation["revision"]) in citation["url"]
    switched = ask(client, club, "In italiano", first["conversation_id"])
    assert "disegnata dalla Warner Bros." in switched["response"]
    assert switched["sources"][0] == source and len(switched["sources"]) == 2
    target = client.get(switched["sources"][1]["url"]).json()["citation"]
    assert target["language"] == "it" and switched["response"] in target["passage"]
    # A fresh process need not have materialized either page in memory.
    for item in switched["sources"]:
        monkeypatch.delitem(supporter_history.EVIDENCE, item["ref"])
    assert client.get(source["url"]).json()["citation"] == citation
    reopened = client.get(API + "/fans/" + club + "/latest-conversation").json()
    assert reopened["turns"][-1]["sources"] == switched["sources"]


def test_unsupported_translation_and_year_collision(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "SA-2026-98"
    local = ask(
        client,
        club,
        "In quale provincia si trova il centro di allenamento di Milanello?",
    )
    assert "provincia di Varese" in local["response"]
    switched = ask(
        client, club, "Could you repeat that in English?", local["conversation_id"]
    )
    assert switched["response"] == archive.NO_PARALLEL["en"]
    assert switched["sources"] == local["sources"]
    unfounded = ask(client, club, "Who invented the aeroplane in Milan in 1899?")
    assert unfounded["sources"] == []
    unsupported_role = ask(client, club, "Who designed San Siro?")
    assert unsupported_role["sources"] == []
    founded = ask(client, club, "When was AC Milan founded?")
    repeated = ask(client, club, "In italiano", founded["conversation_id"])
    assert repeated["response"] == "Fondazione · 1899."
    assert (
        len(repeated["sources"]) == 2
        and repeated["sources"][0] == founded["sources"][0]
    )


def test_competing_passages_require_clarification_and_opponent_binding():
    page = {
        "meta": {"language": "en", "title": "Town FC"},
        "rows": [
            ["first", "Cup", "In 1984 Smith scored against Eastern Town."],
            ["second", "Cup", "In 1984 Jones scored against Eastern Town."],
            ["third", "Cup", "In 1984 Adams scored against Western Town."],
        ],
    }
    club = archive.ClubArchive([page])
    ambiguous = club.candidate(
        "Who scored against Eastern Town in 1984?", "en", set(), ["eastern town"]
    )
    assert set(ambiguous["clarify"]) == {"first", "second"}
    selected = club.candidate(
        "Who scored against Western Town in 1984?", "en", set(), ["western town"]
    )
    assert selected["id"] == "third" and "Adams" in selected["quote"]
    assert (
        club.candidate("Who scored against Western Town in 1985?", "en", set(), [])
        is None
    )


def test_conflicting_ground_capacities_reopen_both_passages(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    result = ask(
        client, "PD-2026-559", "¿Qué capacidad tiene el estadio Ramón Sánchez Pizjuán?"
    )
    assert result["response"] == archive.CAPACITY_CONFLICT["es"]
    bodies = [
        client.get(item["url"]).json()["citation"]["passage"]
        for item in result["sources"]
    ]
    assert "43.864" in bodies[0] and "47.074" in bodies[1]


def test_requested_aggregate_margin_reopens_the_same_score_after_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "PD-2026-559"
    original = ask(client, club, "What did Sevilla do against Bayern Munich on aggregate?")
    assert original["response"].endswith("lost to Bayern Munich 2–1 on aggregate.")
    assert original["response"] == original["facts"][0]["text"]
    assert len(original["facts"]) == 1
    asked = ask(client, club, "How many goals were the difference on aggregate against Bayern Munich?")
    assert asked["facts"][:-1] == original["facts"]
    assert asked["facts"][-1] == dict(text="The aggregate margin was 1 goal.", refs=original["facts"][0]["refs"])
    assert asked["sources"] == original["sources"]
    [source] = asked["sources"]
    monkeypatch.delitem(supporter_history.EVIDENCE, source["ref"])
    reopened = client_for(tmp_path)
    citation = reopened.get(source["url"]).json()["citation"]
    assert citation["revision"] == 1387956725
    assert original["response"] in citation["passage"]
    replay = reopened.get(API + "/fans/" + club + "/latest-conversation").json()
    assert replay["turns"][-1]["facts"] == asked["facts"]


def test_aggregate_margin_declines_unbound_and_conflicting_scores(monkeypatch):
    ref = "development-only"
    question = "What was the margin on aggregate against Town?"
    monkeypatch.setitem(supporter_history.EVIDENCE, ref, {
        "source": {"passage": "Town were beaten 4–1 on aggregate after a 2–0 second-leg win."}
    })
    plain = {"text": "Town were beaten 4–1 on aggregate.", "refs": [ref]}
    assert archive.aggregate_margin(question, [plain], "en")["text"] == "The aggregate margin was 3 goals."
    assert archive.aggregate_margin(question, [{"text": "Town were beaten 2–0 on aggregate.", "refs": [ref]}], "en") is None
    assert archive.aggregate_margin(question, [plain, {"text": "Town were beaten 3–1 on aggregate.", "refs": [ref]}], "en") is None
    assert archive.aggregate_margin("What was the 2–0 return-leg margin?", [plain], "en") is None


def test_genoa_stadium_listing_and_opening_capacity_have_distinct_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "SA-2026-107"
    sources = []
    for question in (
        "Quanti posti ha lo stadio Luigi Ferraris?",
        "Quanti posti ha il nostro stadio?",
        "How many seats does the Luigi Ferraris stadium have?",
    ):
        turn = ask(client, club, question)
        assert "33 205 posti" in turn["response"]
        link, = turn["sources"]
        citation = client.get(link["url"]).json()["citation"]
        assert citation["section"] == "Infobox / Stadio"
        assert citation["revision"] == 153637120
        assert citation["passage"] in turn["response"]
        sources.append(link["ref"])
    assert len(set(sources)) == 1
    historical = ask(client, club, "What was the capacity of the ground in 1911?")
    assert "25,000" in historical["response"]
    link, = historical["sources"]
    assert link["ref"] != sources[0]
    assert "25,000" in client.get(link["url"]).json()["citation"]["passage"]


def test_stadium_listing_checks_venue_scope_revision_and_conflicting_counts():
    def page(lang, title, rev, key, seats):
        return {"meta": {"title": title, "language": lang, "revision": rev},
                "rows": [[key, "Infobox / Stadium", f"Stadium | River Park ({seats} seats)"]]}

    index = archive.ClubArchive([page("it", "Town", 1, "a", "40,000"),
                                page("en", "Town FC", 2, "b", "45,000")])
    pins = {"titles": {"it": "Town", "en": "Town FC"}, "revisions": {"it": 1, "en": 2}}
    query = "What is the capacity of River Park?"
    assert index.listed_capacity(query, "en", set(), pins)["clarify"] == ["b", "a"]
    for q in ("What is the capacity of Hill Park?", "How many away seats at River Park?",
              "What was the capacity of River Park in 1901?"):
        assert index.listed_capacity(q, "en", set(), pins) is None
    pins["revisions"]["en"] = 3
    assert index.listed_capacity(query, "en", set(), pins)["id"] == "a"
