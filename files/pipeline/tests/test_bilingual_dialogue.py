from kg_rag_pipeline import football_data, supporter_history
from test_bilingual_supporters import NOW, ask, client_for
from kg_rag_pipeline import bilingual_supporters
from kg_rag_pipeline.pack_store import journal

import json
import pytest


@pytest.mark.parametrize(
    "club,question,score,date",
    [
        (
            "SA-2026-107",
            "What was Genoa's home result against Inter in 2011/12?",
            "Genoa 0–1 Inter",
            "2011-12-13",
        ),
        (
            "PD-2026-5335",
            "¿Qué resultado tuvo el Racing en casa contra el Valencia en 2010/11?",
            "Racing Santander 1–1 Valencia CF",
            "2011-01-31",
        ),
        (
            "DED-2026-678",
            "Wat was de uitslag van de thuiswedstrijd tegen PSV in 2010/11?",
            "Ajax 0–0 PSV",
            "2010-11-20",
        ),
    ],
)
def test_historical_score_has_an_offline_row(
    tmp_path, monkeypatch, club, question, score, date
):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    response = ask(client, club, question)
    assert date in response["response"] and score in response["response"]
    assert len(response["sources"]) == 1
    source = response["sources"][0]
    metadata = client.get(source["url"]).json()["citation"]
    assert metadata["publisher"] == "Local football-datasets SQLite archive"
    assert "match_api_id=" in metadata["url"] and len(metadata["revision"]) == 64
    monkeypatch.delitem(supporter_history.EVIDENCE, source["ref"])
    assert client.get(source["url"]).json()["citation"] == metadata


def test_missing_club_and_ambiguous_season(tmp_path):
    client = client_for(tmp_path)
    absent = ask(client, "DED-2026-1912", "Wat was de uitslag tegen Ajax in 2010?")
    assert "geen passende wedstrijd" in absent["response"]
    assert (
        "selected_rows"
        in client.get(absent["sources"][0]["url"]).json()["citation"]["passage"]
    )
    pair = ask(client, "SA-2026-107", "What were the results against Inter in 2011/12?")
    assert (
        "Genoa 0–1 Inter" in pair["response"] and "Inter 5–4 Genoa" in pair["response"]
    )
    assert len(pair["sources"]) == 2


def test_dutch_dated_match_margin_binds_one_oriented_archive_row(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "DED-2026-678"
    ordinary = ask(client, club, "Wat was de uitslag tegen NAC Breda op 7 december 2013?")
    assert ordinary["response"] == "2013-12-07 · Ajax 4–0 NAC Breda (2013/2014)."
    for day in ("07-12-2013", "7 december 2013", "2013-12-07"):
        result = ask(client, club, f"Wat was het doelpuntenverschil tegen NAC Breda op {day}?")
        assert result["facts"] == [*ordinary["facts"], dict(
            text="Het verschil was 4 doelpunten.", refs=ordinary["facts"][0]["refs"]
        )]
        assert result["sources"] == ordinary["sources"]
    citation = client.get(ordinary["sources"][0]["url"]).json()["citation"]
    row = json.loads(citation["passage"])
    assert (row["match_api_id"], row["home"], row["away"], row["home_goals"], row["away_goals"]) == (
        1473159, "Ajax", "NAC Breda", 4, 0,
    )
    away = ask(client, club, "Met hoeveel doelpunten verschil eindigde de uitwedstrijd tegen NAC Breda in 2013/14?")
    assert "NAC Breda 0–0 Ajax" in away["response"] and "Het verschil was 0 doelpunten." in away["response"]


def test_dutch_final_score_can_be_verified_by_a_later_feed(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "DED-2026-678"
    match = {
        "id": 12345,
        "utcDate": "2026-12-04T19:00:00Z",
        "status": "FINISHED",
        "competition": {"code": "DED"},
        "season": {"id": 2026, "startDate": "2026-08-01"},
        "homeTeam": {"id": 678, "name": "Ajax", "shortName": "Ajax"},
        "awayTeam": {"id": 674, "name": "PSV", "shortName": "PSV"},
        "score": {"fullTime": {"home": 1, "away": 1}},
    }
    with journal(tmp_path, "europe", True) as db:
        football_data.initialize(db)
        football_data.store(
            db, "matchday-DED-2026-matches", {"competition": {"code": "DED"}, "matches": [match]}, NOW
        )
    result = ask(client, club, "Hoe liep het duel tegen PSV af op 4 december 2026? Wat was de eindstand?")
    assert result["response"] == "Uitslag · 2026-12-04 · Ajax 1–1 PSV"
    [source] = result["sources"]
    evidence = client.get(source["url"]).json()
    match = evidence["original"]
    assert match["competition"]["code"] == "DED"
    assert match["status"] == "FINISHED"
    assert match["score"]["fullTime"] == {"home": 1, "away": 1}
    follow = ask(client, club, "Is de uitslag van de eerstvolgende competitiewedstrijd na PSV op 4 december 2026 bekend?")
    assert follow["response"].startswith("Ik heb geen geverifieerde uitslag")
    assert "Laatste uitslag · 2026-12-04 · Ajax 1–1 PSV" in follow["response"]
    assert follow["sources"] == result["sources"]
    english = ask(client, club, "Do we know the outcome of the next league match after the 4 December 2026 draw?")
    assert english["response"].startswith("I have no verified result")
    assert "Last result · 2026-12-04 · Ajax 1–1 PSV" in english["response"]
    assert english["sources"] == result["sources"]
    for question in (
        "Wat was de eindstand tegen Feyenoord op 4 december 2026?",
        "Wat was de eindstand tegen PSV in de KNVB Beker op 4 december 2026?",
    ):
        other = ask(client, club, question)
        assert "Ajax 1–1 PSV" not in other["response"]
        assert source["ref"] not in [row["ref"] for row in other["sources"]]


def test_qualified_english_identity_question_rejects_incompatible_clues(tmp_path):
    client = client_for(tmp_path)
    result = ask(client, "SA-2026-107", "Which Genoese club has blue and white colours and is nicknamed the Aquile?")
    assert result["response"] == "I need another verified passage for that detail."
    assert result["sources"] == []


def test_dutch_source_request_verifies_the_figure_and_reopens_the_passage(tmp_path):
    client = client_for(tmp_path)
    club = "DED-2026-678"
    template = "Geef een bronlink voor de bewering dat Piet van Reenen {} officiële doelpunten voor Ajax maakte."
    supported = ask(client, club, template.format(273))
    assert "273 treffers" in supported["response"]
    [source] = supported["sources"]
    passage = client.get(source["url"]).json()["citation"]["passage"]
    assert "273 treffers" in passage and "officiële wedstrijden" in passage
    contradicted = ask(client, club, template.format(274), supported["conversation_id"])
    assert "een andere geverifieerde bron" in contradicted["response"]
    assert contradicted["sources"] == []


def test_reviewed_cup_provenance_keeps_the_score_and_competition_together():
    story = {
        "claim_evidence": True,
        "answer": {"nl": "AZ versloeg PSV met 2-1 in de finale van de KNVB Beker van 2012/13."},
        "followup": {"nl": "AZ won daarmee de beker."},
    }
    pilot = {"stories": {"cup-final": story}}
    request = "Geef een bronlink voor de bewering dat AZ de KNVB Bekerfinale van 2013 met {} van PSV won."
    assert bilingual_supporters.reviewed_provenance(pilot, request.format("2-1"), "nl") == (True, story)
    assert bilingual_supporters.reviewed_provenance(pilot, request.format("3-1"), "nl") == (True, None)


@pytest.mark.parametrize(
    "question, gap, played",
    [
        ("Do the standings establish where Ajax will finish this league season?", "not known yet", "Played 14"),
        ("Is de eindklassering van Ajax dit seizoen al bekend?", "nog niet vastgesteld", "Gespeeld 14"),
    ],
)
def test_season_finish_uses_the_verified_interim_table(tmp_path, monkeypatch, question, gap, played):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "DED-2026-678"
    response = ask(client, club, question)
    assert gap in response["response"] and played in response["response"]
    [source] = response["sources"]
    original = client.get(source["url"]).json()["original"]
    assert original["team"]["id"] == 678 and original["playedGames"] == 14
    other = ask(client, club, "Wat is de eindpositie van Ajax in het seizoen 2028/29?")
    assert other["sources"] == []


def test_singular_fixture_margin_does_not_pick_between_season_meetings(tmp_path):
    client = client_for(tmp_path)
    club = "DED-2026-678"
    ambiguous = ask(client, club, "Wat was het doelpuntenverschil tegen NAC Breda in 2013/14?")
    assert ambiguous["response"] == "Welke tegenstander, datum of thuis- of uitwedstrijd bedoel je?"
    [scope] = ambiguous["sources"]
    assert json.loads(client.get(scope["url"]).json()["citation"]["passage"])["selected_rows"] == 2
    plain = ask(client, club, "Wat waren de uitslagen tegen NAC Breda in 2013/14?")
    assert plain["response"] == "2013-12-07 · Ajax 4–0 NAC Breda (2013/2014). 2014-03-16 · NAC Breda 0–0 Ajax (2013/2014)."
    assert len(plain["sources"]) == 2
    multiple = ask(client, club, "Wat was het doelpuntenverschil over beide wedstrijden tegen NAC Breda in 2013/14?")
    assert multiple["response"] == plain["response"] and multiple["sources"] == plain["sources"]
    invalid = ask(client, club, "Wat was het doelpuntenverschil tegen NAC Breda op 31-02-2013?")
    assert "geen passende wedstrijd" in invalid["response"]
    [gap] = invalid["sources"]
    assert json.loads(client.get(gap["url"]).json()["citation"]["passage"])["selected_rows"] == 0


def test_decisive_margin_requires_a_source_binding_to_one_calendar_year_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    editions = bilingual_supporters.Editions()
    club = "DED-2026-678"
    ref = "history-eu-development-decider"
    # A fictional significance claim over two real, independently keyed fixture rows.
    # The proof deliberately describes the earlier match, so date sorting cannot pass.
    passage = "On 27 April 2013, Ajax clinched the league title with a 2–0 win over NAC Breda."
    citation = dict(title="Development example", passage=passage, language="en", revision="synthetic-1")
    monkeypatch.setitem(supporter_history.EVIDENCE, ref, dict(ref=ref, source=citation))
    monkeypatch.setitem(editions.clubs[club]["stories"], "development-decider", dict(
        id="development-decider", topic="defining_victory", refs=[ref],
        answer={"en": passage, "nl": "Ajax won in 2013 met 2–0 tegen NAC Breda."},
        questions={"en": [], "nl": []}, followup={"en": "", "nl": ""},
    ))
    monkeypatch.setattr(bilingual_supporters, "Editions", lambda: editions)
    client = client_for(tmp_path)
    q = "Wat was het doelpuntenverschil in de kampioenswedstrijd tegen NAC Breda in 2013?"
    decided = ask(client, club, q)
    assert decided["response"] == "2013-04-27 · NAC Breda 0–2 Ajax (2012/2013). Het verschil was 2 doelpunten."
    [row, proof] = [client.get(item["url"]).json()["citation"] for item in decided["sources"]]
    assert json.loads(row["passage"])["date"] == "2013-04-27" and proof == citation

    unmatched = ask(client, club, "Wat was het doelpuntenverschil in de laatste speelronde tegen NAC Breda in 2013?")
    assert unmatched["response"] == "Welke tegenstander, datum of thuis- of uitwedstrijd bedoel je?"
    plain = ask(client, club, "Wat waren de uitslagen tegen NAC Breda in 2013?")
    assert "NAC Breda 0–2 Ajax" in plain["response"] and "Ajax 4–0 NAC Breda" in plain["response"]

    scored = "Ajax won op 27 april 2013 met 2–0 van NAC Breda."
    citation["passage"] = "Ajax greep ondanks die uitslag naast de landstitel. " + scored
    split = ask(client, club, q)
    assert split["response"] == decided["response"] and split["sources"] == decided["sources"]
    loss = ask(client, club, "Wat was het doelpuntenverschil toen Ajax de landstitel misliep tegen NAC Breda in 2013?")
    assert loss["response"] == decided["response"] and loss["sources"] == decided["sources"]

    for boundary in (
        "Op 7 december 2013 greep Ajax naast de landstitel. ",
        "Op 07-12-2013 greep Ajax naast de landstitel. ",
        "Na een 4–0 uitslag greep Ajax naast de landstitel. ",
    ):
        citation["passage"] = boundary + scored
        rejected = ask(client, club, q)
        assert rejected["response"] == unmatched["response"] and rejected["sources"] == unmatched["sources"]

    cup = "Op 20 april 2013 won Ajax met 4–0 van NAC Breda in de KNVB Beker"
    league = "een week later greep Ajax naast de landstitel ondanks de 2–0 winst tegen NAC Breda"
    for multi_score_passage in (
        f"{cup}.{league.capitalize()}.",
        f"{cup}, maar {league}.",
    ):
        citation["passage"] = multi_score_passage
        scoped = ask(client, club, q)
        assert scoped["response"] == decided["response"] and scoped["sources"] == decided["sources"]

    for unbound in (
        "Ajax greep naast de landstitel tegen NAC Breda met 2–0 of 4–0.",
        "Ajax greep naast de landstitel tegen NAC Breda, met een ruststand van 2–0.",
        "Ajax had 2–0 nodig tegen NAC Breda om de titel te behouden maar greep naast de landstitel.",
    ):
        citation["passage"] = unbound
        rejected = ask(client, club, q)
        assert rejected["response"] == unmatched["response"] and rejected["sources"] == unmatched["sources"]

    citation["passage"] = passage
    citation["passage"] += " On 7 December 2013, Ajax also clinched the league title with a 4–0 win over NAC Breda."
    conflict = ask(client, club, q)
    assert conflict["response"] == unmatched["response"] and conflict["sources"] == unmatched["sources"]


def test_italian_current_fixture_and_standings_keep_the_provider_source(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    game = ask(client, "SA-2026-107", "Com'è andata la trasferta contro l'Inter in campionato?")
    assert "Inter 4–0 Genoa" in game["response"]
    dated = ask(client, "SA-2026-107", "Che dice il tabellino di Inter-Genoa del 28 novembre?")
    assert "Inter 4–0 Genoa" in dated["response"] and "2026-11-28" in dated["response"]
    wrong_day = ask(client, "SA-2026-107", "Che risultato ha avuto Inter-Genoa il 27 novembre?")
    assert not wrong_day["sources"] and "2026-11-28" not in wrong_day["response"]
    shortened = ask(client, "SA-2026-107", "Che risultato ha fatto il Genoa contro il Como?")
    assert "Genoa 1–4 Como" in shortened["response"]
    table = ask(client, "SA-2026-98", "Quanti punti abbiamo adesso dopo l'ultima sconfitta?")
    assert "Punti" in table["response"]
    for response in (game, dated, shortened, table):
        source = response["sources"][0]
        assert source["ref"].startswith("fd-")
        assert client.get(source["url"]).status_code == 200


def test_dated_table_provenance_repeat_and_forecast(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "SA-2026-107"
    table = ask(
        client, club, "How many points had Genoa earned as of December 5, 2026?"
    )
    assert "Points 16" in table["response"] and len(table["sources"]) == 1
    proof = ask(
        client, club, "What verified record backs that up?", table["conversation_id"]
    )
    assert (
        proof["sources"] == table["sources"]
        and "football-data.org/v4/competitions/SA/standings" in proof["response"]
    )
    repeat = ask(client, club, "In italiano", table["conversation_id"])
    assert "Punti 16" in repeat["response"] and repeat["sources"] == table["sources"]
    future = ask(client, club, "Can you predict the final score of the next fixture?")
    assert "can't know the result" in future["response"] and len(future["sources"]) == 1
    old = ask(client, club, "How many points were we on at 2026-09-15?")
    assert "don't have a verified" in old["response"]


def test_calendar_day_does_not_mean_five_games_and_source_keeps_its_subject(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "PD-2026-5335"
    result = ask(
        client,
        club,
        "¿Cuál fue el último resultado del Racing según el registro del 5 de diciembre de 2026?",
    )
    assert (
        "Santander 1–2 Deportivo" in result["response"] and len(result["sources"]) == 1
    )
    cited = ask(client, club, "¿Qué fuente lo confirma?", result["conversation_id"])
    assert (
        cited["sources"] == result["sources"]
        and "football-data.org" in cited["response"]
    )
    tradition = ask(
        client,
        "DED-2026-1912",
        "Wat gebeurde er op het scorebord bij een doelpunt van Telstar?",
    )
    assert "vismanden" in tradition["response"] and tradition["sources"]


def test_year_in_club_name_is_not_historical_season(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    result = ask(
        client_for(tmp_path),
        "SA-2026-98",
        "What was our last completed league result against Bologna FC 1909?",
    )
    assert "Milan 2–4 Bologna" in result["response"]
    assert result["sources"][0]["ref"].startswith("fd-")


def test_evidence_identifies_event_despite_indirect_reference(tmp_path, monkeypatch):
    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    comeback = ask(
        client, "SA-2026-98", "Who overturned our three-goal lead in Istanbul in 2005?"
    )
    assert "Liverpool" in comeback["response"] and "penalties" in comeback["response"]
    assert comeback["sources"]
    switched = ask(client, "SA-2026-98", "In italiano", comeback["conversation_id"])
    assert (
        "Liverpool" in switched["response"]
        and switched["sources"] == comeback["sources"]
    )
    cup = ask(
        client, "DED-2026-1912", "Which Dutch opponent ended the cup run in 1992?"
    )
    assert "Roda JC" in cup["response"] and cup["discussion"]["language"] == "en"


def test_read_only_inspection_uses_the_served_ranking(tmp_path, monkeypatch):
    from kg_rag_pipeline import bilingual_archive, bilingual_supporters

    monkeypatch.setattr(football_data, "utc", lambda: NOW)
    client = client_for(tmp_path)
    club = "SA-2026-98"
    question = "Who designed the Milanello mascot?"
    served = ask(client, club, question)
    editions = bilingual_supporters.Editions()
    editions.register_sources()
    ranking = bilingual_supporters.diagnose(
        editions.clubs[club], question, {}, served["context"]
    )
    assert ranking["selected_refs"] == [s["ref"] for s in served["sources"]]
    assert (
        ranking["candidates"][0]["source"]["id"]
        == served["discussion"]["archive_hit"]["id"]
    )
    assert "Warner" in ranking["candidates"][0]["extraction"]
    assert ranking["stages"][-1]["stage"] == "archive:en"
    assert (
        len({x["ref"] for x in ranking["candidates"]})
        == len(ranking["candidates"])
        <= 10
    )
    assert bilingual_archive.RETRIEVAL_TRACE.get() is None
