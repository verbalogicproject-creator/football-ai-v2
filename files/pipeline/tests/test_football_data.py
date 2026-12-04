from copy import deepcopy
import pytest

pytest.importorskip("fastapi")
from kg_rag_pipeline.pack_server import create_app, Question, Import
from kg_rag_pipeline.pack_store import install
from kg_rag_pipeline import football_data as fd


def team(i, name):
    return {"id": i, "name": name + " FC", "shortName": name}


A = team(1, "Arsenal")
C = team(2, "Chelsea")
U = team(3, "Chelsea United")
SEASON = {"id": 27, "startDate": "2026-08-01"}


def match(i, day, status, h, a, sh=None, sa=None):
    return {
        "id": i,
        "season": SEASON,
        "competition": {"code": "PL"},
        "utcDate": day + "T12:00:00Z",
        "status": status,
        "homeTeam": h,
        "awayTeam": a,
        "score": {"fullTime": {"home": sh, "away": sa}},
    }


def envelope(**kw):
    return dict(season=SEASON, competition={"code": "PL"}, **kw)


def player(i, name, goals):
    return dict(player=dict(id=i, name=name), team=A, goals=goals)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    install("football", tmp_path)
    monkeypatch.setattr(fd, "utc", lambda: "2026-12-04T12:00:00Z")
    games = [
        match(10, "2026-11-01", "FINISHED", C, A, 2, 2),
        match(11, "2026-12-02", "FINISHED", A, C, 2, 0),
        match(12, "2026-12-05", "POSTPONED", A, C),
        match(13, "2026-12-06", "TIMED", U, A),
    ]
    source = {
        fd.RESOURCES["matches"]: envelope(matches=games),
        fd.RESOURCES["standings"]: envelope(
            standings=[
                dict(
                    type="TOTAL",
                    table=[
                        dict(team=t, position=i, points=30 - i)
                        for i, t in enumerate((A, C, U), 1)
                    ],
                )
            ]
        ),
        fd.RESOURCES["scorers"]: envelope(
            scorers=[player(44, "Ada", 9), player(45, "Jo", 8)]
        ),
    }

    def fetch(path, _):
        result = source[path]
        if isinstance(result, Exception):
            raise result
        return deepcopy(result)

    def routes():
        app = create_app(tmp_path, fetch)
        return {r.name: r.endpoint for r in app.routes if hasattr(r, "endpoint")}

    api = routes()
    assert set(api["sync_league"]("p").values()) == {"Updated"}
    return api, source, routes


NEXT = "Who do Arsenal play next, and where are both clubs in the table?"
FORM = "How many points did Arsenal take from their last five Premier League matches?"
GOAL = "Did the league's leading scorer score in their club's last match?"


def ask(api, q):
    return api["ask"]("p", Question(question=q))


def test_synced_answers_and_versioned_citations(lab):
    api, data, routes = lab
    a = ask(api, NEXT)
    rows = [api["source"]("p", r)["original"] for r in a["refs"]]
    assert [rows[0]["id"], rows[1]["team"]["id"], rows[2]["team"]["id"]] == [13, 3, 1]
    assert "4 points from 2" in ask(api, FORM)["text"]
    head = ask(api, "What happened in the last two Arsenal–Chelsea meetings we have?")
    assert len(head["refs"]) == 2 and "Arsenal 2–0 Chelsea" in head["text"]
    old = ask(api, FORM)["refs"][0]
    api["sync_league"]("p")
    assert ask(api, FORM)["refs"][0] == old
    data[fd.RESOURCES["matches"]]["matches"][1]["score"]["fullTime"]["away"] = 3
    data[fd.RESOURCES["standings"]] = ValueError("football-data.org returned HTTP 429.")
    report = api["sync_league"]("p")
    assert "429" in report["standings"]
    offline = routes()
    assert "1 point from 2" in ask(offline, FORM)["text"]
    assert offline["source"]("p", old)["original"]["score"]["fullTime"]["away"] == 0
    assert offline["state"]("other")["coverage"]["count"] == 2
    assert ask(offline, NEXT)["refs"][1:] == a["refs"][1:]
    assert "429" in offline["state"]("p")["feedStatus"]["standings"]["error"]


def test_player_evidence_and_coverage(lab):
    api, data, _ = lab
    assert ask(api, GOAL)["status"] == "insufficient_evidence"
    m = deepcopy(data[fd.RESOURCES["matches"]]["matches"][1])
    data["matches/11"] = m
    api["match_details"]("p", 11)
    assert "omit goal events" in ask(api, GOAL)["text"]
    m["goals"] = [
        dict(minute=12, team=A, scorer=dict(id=44, name="Ada"), type="REGULAR")
    ]
    api["match_details"]("p", 11)
    a = ask(api, GOAL)
    assert (
        a["status"] == "answered"
        and api["source"]("p", a["refs"][-1])["original"]["minute"] == 12
    )
    m["goals"][0]["scorer"]["id"] = 45
    api["match_details"]("p", 11)
    assert "incomplete" in ask(api, GOAL)["text"]
    players = data[fd.RESOURCES["scorers"]]["scorers"]
    players[1]["goals"] = 9
    api["sync_league"]("p")
    assert "tied" in ask(api, "Who leads the Premier League scoring table?")["text"]
    players.pop()
    api["sync_league"]("p")
    assert (
        "runner-up unavailable"
        in ask(api, "Who leads the Premier League scoring table?")["text"]
    )


def test_status_transitions_and_overlap(lab):
    api, data, _ = lab
    m = data[fd.RESOURCES["matches"]]["matches"][3]
    m.update(status="IN_PLAY", score={"fullTime": {"home": 1, "away": 1}})
    api["sync_league"]("p")
    assert "IN_PLAY" in ask(api, "What is Arsenal's current score?")["text"]
    assert "2026-12-02" in ask(api, "What was Arsenal's latest result?")["text"]
    m["status"] = "FINISHED"
    api["sync_league"]("p")
    assert "2026-12-06" in ask(api, "What was Arsenal's latest result?")["text"]
    csv = "match_date,home_team,away_team,ft_home,ft_away,source\n2026-12-06,Chelsea United,Arsenal,1,1,sheet"
    api["imports"]("p", Import(csv=csv, commit=True))
    state = api["state"]("p")
    assert len(state["conflicts"]) == 1 and state["coverage"]["count"] == 6
    assert ask(api, FORM)["status"] == "insufficient_evidence"


def test_reviewed_csv_link_keeps_project_correction(lab):
    from kg_rag_pipeline.pack_server import Correction, Review

    api, _, routes = lab
    api["imports"](
        "p",
        Import(
            csv="match_date,home_team,away_team,ft_home,ft_away,source\n2026-12-02,Arsenal,Chelsea,2,0,paper",
            commit=True,
        ),
    )
    overlap = api["state"]("p")["conflicts"][0]
    api["review_overlap"](
        "p",
        Review(local=overlap["local"], provider=overlap["provider"], decision="same"),
    )
    n = api["draft"](
        "p",
        Correction(
            ref=overlap["local"],
            field="ft_away",
            value=3,
            reason="test",
            evidence="local report",
        ),
    )
    api["apply"]("p", n, "promote")
    api["sync_league"]("p")
    reopened = routes()
    assert not reopened["state"]("p")["conflicts"]
    a = ask(reopened, FORM)
    assert (
        "1 point" in a["text"]
        and overlap["local"] in a["refs"]
        and overlap["provider"] in a["refs"]
    )


def test_rate_limit_and_token_stay_on_server(monkeypatch, tmp_path):
    key = "secret-test-value"
    monkeypatch.setenv("FOOTBALL_DATA_API", key)
    monkeypatch.setattr(fd, "_retry_at", 0.0)
    monkeypatch.setattr(fd, "_requests", fd.deque())
    calls = []

    class Limit:
        status = 429

        def getheader(self, *args):
            return "60"

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.football-data.org"

        def request(self, method, path, headers):
            calls.append(path)
            assert headers["X-Auth-Token"] == key

        def getresponse(self):
            return Limit()

        def close(self):
            pass

    monkeypatch.setattr(fd.http.client, "HTTPSConnection", Connection)
    for expected in ("429", "limit reached"):
        with pytest.raises(ValueError, match=expected) as caught:
            fd.fetch(fd.RESOURCES["matches"], tmp_path / ".env")
        assert key not in str(caught.value)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "suffix",
    [
        "where are both teams in the table?",
        "where are both in the league table?",
        "where do they both stand in the standings?",
        "where are both clubs in the Premier League table?",
        "where are both clubs in  the table?  ",
    ],
)
def test_mobile_next_opponent_phrasing(lab, suffix):
    api, _, _ = lab
    a = ask(api, "Who do Arsenal play next, and " + suffix)
    assert a["status"] == "answered"
    assert a["refs"] == ask(api, NEXT)["refs"] and len(a["refs"]) == 3


def test_next_opponent_unknown_qualifier(lab):
    api, _, _ = lab
    a = ask(api, "Who do Arsenal play next in the Champions League?")
    assert a["status"] == "clarification_needed" and a["refs"] == []


def test_next_opponent_and_gap_in_table(lab):
    api, data, _ = lab
    question = (
        "Who are Arsenal playing next,   and how far apart are they in the table?"
    )
    standings = data[fd.RESOURCES["standings"]]["standings"][0]["table"]
    standings[2].update(position=8, points=18)
    api["sync_league"]("p")
    answer = ask(api, question)
    assert answer["status"] == "answered" and "7 places and 11 points" in answer["text"]
    assert answer["refs"] == ask(api, NEXT)["refs"] and len(answer["refs"]) == 3
    standings[2].update(position=2, points=29)
    api["sync_league"]("p")
    assert "1 place and 0 points" in ask(api, question)["text"]


def test_frozen_briefing_questions(lab):
    import hashlib
    from pathlib import Path

    api, _, _ = lab
    corpus = (Path(__file__).parent / "data" / "briefing_eval.tsv").read_bytes()
    assert (
        hashlib.sha256(corpus).hexdigest()
        == "310cb13f043dea0c3f917257056116fc85973d02c2758a6d552b817e4616792f"
    )
    previous = ask(api, "Who do Arsenal play next?")["context"]
    expected_rows = {
        "next": [13],
        "standings": [13, U["id"], A["id"]],
        "form": [11, 10],
        "meeting": [11],
    }
    failures = []
    for case in corpus.decode().splitlines():
        operation, question = case.split("\t")
        a = api["ask"](
            "p",
            Question(
                question=question,
                context=previous if operation == "standings" else None,
            ),
        )
        expected = {
            "next": "Chelsea United v Arsenal",
            "standings": "2 places and 2 points",
            "form": "4 points from 2 finished matches",
            "meeting": "Arsenal 2–0 Chelsea",
        }
        rows = [api["source"]("p", key)["original"] for key in a["refs"]]
        row_ids = [row["id"] if "id" in row else row["team"]["id"] for row in rows]
        if (
            a["status"] != "answered"
            or a.get("briefing", {}).get("operations") != (operation,)
            or expected[operation] not in a["text"]
            or row_ids != expected_rows[operation]
        ):
            failures.append((operation, question, a["text"]))
    assert len(failures) <= 4, failures
    print("Frozen evaluation misses:", failures)


def test_briefing_turns_keep_evidence_and_clear_the_old_pair(lab):
    api, data, _ = lab

    def follow(q, previous):
        return api["ask"]("p", Question(question=q, context=previous["context"]))

    first = ask(api, "Who's next for Arsenal?")
    second = follow("How far apart are they?", first)
    assert second["refs"] == ask(api, NEXT)["refs"]
    assert second["context"]["opponent"] == U["id"]
    uncertain = follow("Their form?", second)
    assert [c["label"] for c in uncertain["choices"]] == [
        "Arsenal",
        "Chelsea United",
        "Both",
    ]
    for choice in uncertain["choices"]:
        picked = follow(choice["question"], uncertain)
        assert "form" in picked["briefing"]["operations"]
        assert {picked["context"]["focus"], picked["context"]["opponent"]} == {
            A["id"],
            U["id"],
        }
    meeting = follow("What about their last meeting?", second)
    assert "0 of 1" in meeting["text"]  # Chelsea United is distinct from Chelsea
    for q in (
        "Who’s next for Arsenal against Barcelona?",
        "Their last meeting on 2025-03-16?",
        "How far apart are they in the Champions League?",
        "His last meeting?",
    ):
        refused = follow(q, first)
        assert refused["status"] != "answered" and not refused["refs"]
    switched = follow("Who’s next for Chelsea?", first)
    assert (
        switched["context"]["focus"] == C["id"]
        and switched["context"]["opponent"] is None
    )
    data[fd.RESOURCES["standings"]]["standings"][0]["table"][0]["points"] = 45
    api["sync_league"]("p")
    assert follow("Compare standings", first)["refs"] == second["refs"]
    assert api["source"]("p", second["refs"][-1])["original"]["points"] == 29
    assert ask(api, NEXT)["refs"] != second["refs"]


def test_briefing_partial_and_fact_citations(lab):
    api, data, _ = lab
    table = data[fd.RESOURCES["standings"]]["standings"][0]["table"]
    table.pop()
    api["sync_league"]("p")
    result = ask(api, NEXT)
    assert result["status"] == "insufficient_evidence"
    facts = result["briefing"]["facts"]
    assert [f["label"] for f in facts] == ["Fixture", "Arsenal"]
    assert any("Chelsea United" in item for item in result["briefing"]["missing"])
    for fact in facts:
        assert all(api["source"]("p", key)["original"] for key in fact["refs"])


def test_gap_fact_can_be_recomputed_from_saved_rows(lab):
    api, _, _ = lab
    a = ask(api, NEXT)
    gap = next(f for f in a["briefing"]["facts"] if f["label"] == "Gap")
    left, right = [api["source"]("p", key)["original"] for key in gap["refs"]]
    assert gap["data"] == {
        k: abs(left[field] - right[field])
        for k, field in [("places", "position"), ("points", "points")]
    }
