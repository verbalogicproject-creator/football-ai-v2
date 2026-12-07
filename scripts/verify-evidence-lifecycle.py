"""Offline lifecycle qualification through Football-AI's HTTP and wiki-source's research APIs.

Run with the Football-AI research QA interpreter. All snapshots and journals are temporary.
The scores, publication revisions and clock below are deliberately synthetic test inputs.
"""

from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(APP / "files/pipeline"),
    str(APP / "files/pipeline/tests"),
    str(APP.parent / "wiki-source/scripts"),
]
from test_league_import import ASGIClient
from kg_rag_pipeline import fan_voice, football_data, grounded_voice, matchday
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install
from reader import passages
from research import research

API = "/api/projects/lifecycle"
CLUB = "PL-2026-63"
TITLE = "Fulham FC"
QUESTION = "What was the score when Fulham hosted Test XI on 1 May?"
MOOD = "How do you feel today?"


def request(client, path, payload=None):
    response = (
        client.get(API + path)
        if payload is None
        else client.post(API + path, json=payload)
    )
    if response.status_code != 200:
        raise ValueError(f"{path}: {response.status_code} {response.text}")
    return response.json()


def chat(client, question, thread=None):
    payload = dict(club_id=CLUB, message=question, timezone="UTC")
    if thread:
        payload["conversation_id"] = thread
    return request(client, "/fans/chat", payload)


def sole_source(client, answer):
    refs = [r["ref"] for r in answer["sources"]]
    if len(refs) != 1:
        raise AssertionError(
            f"Expected exactly one citation: {answer['response']} ({refs})"
        )
    return request(client, "/source/" + refs[0])


class Feed:
    def __init__(self):
        self.clock = "2026-12-05T12:00:00Z"
        self.elapsed = 0
        group = matchday.PROGRAMME["PL"]
        original = next(
            m
            for m in group["feeds"]["matches"]["data"]["matches"]
            if m["homeTeam"]["id"] == 63
        )
        self.fixture = deepcopy(original)
        self.fixture.update(utcDate="2026-12-05T08:00:00Z", status="FINISHED")
        self.fixture["score"].update(
            winner="HOME_TEAM", fullTime={"home": 2, "away": 0}
        )
        self.matches = dict(group["feeds"]["matches"]["data"], matches=[self.fixture])
        self.standings = group["feeds"]["standings"]["data"]

    def correct(self):
        self.fixture["score"].update(
            winner="AWAY_TEAM", fullTime={"home": 0, "away": 1}
        )
        self.clock = "2026-12-05T12:20:00Z"
        self.elapsed += 1200

    def fetch(self, path, envfile):
        if path == "competitions/PL/matches?season=2026":
            return deepcopy(self.matches)
        if path == "competitions/PL/standings?season=2026":
            return deepcopy(self.standings)
        raise AssertionError(f"Unexpected provider access: {path}")


def snapshot(root, feed):
    install("football", root)
    return ASGIClient(create_app(root, fetch_resource=feed.fetch))


def check_fixtures(current, clean, feed):
    first = chat(current, MOOD)
    initial = sole_source(current, first)
    assert first["persona"]["mood"] == "pleased" and "2–0" in first["response"]
    assert first["persona"]["sources"] == [initial["ref"]]
    feed.correct()
    started = perf_counter()
    corrected = chat(current, MOOD, first["conversation_id"])
    correction_ms = round((perf_counter() - started) * 1000, 2)
    rebuilt = chat(clean, MOOD)
    latest, reference = sole_source(current, corrected), sole_source(clean, rebuilt)
    assert corrected["persona"]["mood"] == rebuilt["persona"]["mood"] == "disappointed"
    assert (
        corrected["response"] == rebuilt["response"] and "0–1" in corrected["response"]
    )
    assert corrected["persona"]["sources"] == [latest["ref"]]
    assert latest["original"] == reference["original"] == feed.fixture
    assert initial["ref"] != latest["ref"]
    old = request(current, "/source/" + initial["ref"])
    assert old == initial and old["original"]["score"]["fullTime"] == {
        "home": 2,
        "away": 0,
    }
    turns = request(current, "/fans/" + CLUB + "/latest-conversation")["turns"]
    assert [t["response"] for t in turns] == [first["response"], corrected["response"]]
    assert (
        turns[0]["persona"] == first["persona"]
        and turns[0]["sources"] == first["sources"]
    )
    return {
        "before": first["response"],
        "after": corrected["response"],
        "moods": [first["mood"], corrected["mood"]],
        "clean_rebuild_equal": True,
        "correction_through_chat_ms": correction_ms,
        "historical_source_reopened": initial["ref"],
    }


def wiki_edition(cache, revision, score, edition=None, checked=None):
    meta = dict(
        title=TITLE,
        pageid=12345,
        entity="Q98765",
        language="en",
        revision=revision,
        url=f"https://en.wikipedia.org/wiki/Special:PermanentLink/{revision}",
        attribution="Wikipedia contributors (synthetic fixture)",
        checked=checked or f"2026-12-0{revision-100}T12:00:00Z",
    )
    html = (
        "<h2>Results</h2><table><tr><th>Date</th><th>Home</th><th>Away</th><th>Score</th></tr>"
        f"<tr><td>1 May</td><td>Fulham</td><td>Test XI</td><td>{score}</td></tr></table>"
    )
    return research(
        cache,
        TITLE,
        "club",
        edition=edition or str(revision),
        max_pages=1,
        read=lambda _: (meta, passages(html)),
    )


def publish(client, bundle):
    route = "/wiki-bundles"
    scope = request(
        client,
        route + "/resolve-club",
        dict(
            competition="PL",
            season=2026,
            club_id=63,
            subject=bundle["subject"],
            confirm_subject=True,
        ),
    )
    return request(client, route, dict(bundle, destination=scope["destination"]))


def check_wiki(current, clean, cache):
    old = wiki_edition(cache, 101, "1-0")
    new = wiki_edition(cache, 102, "2-0")
    late_copy = wiki_edition(cache, 101, "1-0", "archived-copy", "2026-12-04T12:00:00Z")
    assert len({old["job_id"], new["job_id"], late_copy["job_id"]}) == 3
    publish(current, old)
    before = chat(current, QUESTION)
    first = sole_source(current, before)
    assert before["response"] == "1-0" and first["citation"]["revision"] == 101
    # An independently exported copy of the older revision arrives last.
    started = perf_counter()
    publish(current, new)
    update_ms = round((perf_counter() - started) * 1000, 2)
    publish(current, new)
    publish(current, late_copy)
    publish(clean, new)
    after = chat(current, QUESTION, before["conversation_id"])
    rebuilt = chat(clean, QUESTION)
    assert after["response"] == rebuilt["response"] == "2-0", after["response"]
    latest, reference = sole_source(current, after), sole_source(clean, rebuilt)
    assert latest["citation"] == reference["citation"]
    assert latest["citation"]["revision"] == 102
    assert latest["citation"]["passage"] == "1 May | Fulham | Test XI | 2-0"
    origin = latest["citation"]["origin_group"]
    assert origin == first["citation"]["origin_group"] == "wikipedia:en:12345"
    assert request(current, "/source/" + first["ref"]) == first
    turns = request(current, "/fans/" + CLUB + "/latest-conversation")["turns"]
    assert [t["response"] for t in turns] == ["1-0", "2-0"]
    current_claims = request(current, "/wiki-bundles/knowledge")
    matching = [
        c
        for membership in current_claims
        for c in membership["claims"]
        if c.get("question") == QUESTION
    ]
    assert [(c["value"], c["source"]["origin_group"]) for c in matching] == [
        ("2-0", origin)
    ]
    return {
        "before": before["response"],
        "after": after["response"],
        "revisions": [101, 102],
        "source_origin": origin,
        "clean_rebuild_equal": True,
        "active_claims": len(matching),
        "import_update_ms": update_ms,
        "historical_source_reopened": first["ref"],
    }


def main():
    feed = Feed()
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp)
        stack.enter_context(patch.object(football_data, "utc", lambda: feed.clock))
        stack.enter_context(
            patch.object(
                matchday, "time", SimpleNamespace(monotonic=lambda: feed.elapsed)
            )
        )
        stack.enter_context(patch.object(fan_voice, "credential", return_value=None))
        stack.enter_context(
            patch.object(grounded_voice, "configured", return_value=None)
        )
        current = snapshot(root / "updated", feed)
        clean = snapshot(root / "rebuilt", feed)
        print(
            json.dumps(
                {"fixture": check_fixtures(current, clean, feed)}, ensure_ascii=True
            )
        )
        print(
            json.dumps(
                {"wiki": check_wiki(current, clean, root / "wiki")}, ensure_ascii=True
            )
        )


if __name__ == "__main__":
    main()
