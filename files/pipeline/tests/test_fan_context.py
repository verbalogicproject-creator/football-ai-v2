from kg_rag_pipeline.fan import respond


def test_two_fans_share_a_derby_but_react_to_their_own_form_and_position(monkeypatch):
    monkeypatch.setattr("kg_rag_pipeline.football_data.utc", lambda: "2026-12-01T00:00:00Z")
    liverpool = {"id": 1, "name": "Liverpool"}
    everton = {"id": 2, "name": "Everton"}
    match = {
        "id": 10, "homeTeam": liverpool, "awayTeam": everton,
        "utcDate": "2026-11-28T15:00:00Z", "status": "FINISHED",
        "score": {"fullTime": {"home": 2, "away": 1}},
    }
    upcoming = dict(match, id=11, utcDate="2026-12-12T15:00:00Z", status="TIMED")
    table = {"team": liverpool, "position": 1, "points": 29}
    season = {"id": 2026}
    feeds = {
        "matches": {"version": 7, "season": season, "rows": {10: match, 11: upcoming}},
        "standings": {"version": 8, "season": season, "rows": {
            1: table, 2: {"team": everton, "position": 9, "points": 15},
        }},
    }

    def ask(club):
        return respond(club, "How do you feel about the next match?", feeds, {}, {}, [])

    home, away = ask("Liverpool"), ask("Everton")
    assert (home["mood"], away["mood"]) == ("euphoric", "frustrated")
    assert (home["opponent"], away["opponent"]) == ("Everton", "Liverpool")
    for answer in (home, away):
        derby = next(f for f in answer["facts"] if "Merseyside" in f["text"])
        assert derby["refs"][0].startswith("derby-")
    assert "leading the table" in home["response"]
    assert "position 9" in away["response"]

    table["position"] = 4
    changed_table = ask("Liverpool")
    assert "leading the table" not in changed_table["response"]
    assert {"text": "We’re in position 4 on 29 points.", "refs": ["fd-8-1"]} in changed_table["facts"]
    assert changed_table["mood"] == home["mood"]

    match["score"]["fullTime"] = {"home": 0, "away": 1}
    assert ask("Liverpool")["mood"] == "frustrated"
    upcoming["awayTeam"] = {"id": 3, "name": "Fulham"}
    next_match = ask("Liverpool")
    assert "We play Fulham at home" in next_match["response"]
    assert all(not ref.startswith("derby-") for fact in next_match["facts"] for ref in fact["refs"])
