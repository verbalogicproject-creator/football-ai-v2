import asyncio
import json
import os
from copy import deepcopy
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from kg_rag_pipeline.football_data import fetch
from kg_rag_pipeline.league_import import (
    accepted_league_knowledge,
    league_evidence,
    register_league_import,
    roster_from,
)
from kg_rag_pipeline.league_wikipedia import Wikipedia, WikipediaError, resolve
from kg_rag_pipeline.pack_store import journal

PROVIDER = {
    "competition": {"id": 2003, "code": "DED", "name": "Eredivisie", "type": "LEAGUE"},
    "season": {"id": 30, "startDate": "2024-08-01", "endDate": "2025-05-01"},
    "filters": {"season": 2024},
    "count": 2,
    "teams": [
        {
            "id": 12,
            "name": "Alton FC",
            "shortName": "Alton",
            "website": "https://club.example",
        },
        {"id": 15, "name": "Birch FC", "shortName": "Birch"},
    ],
}


def article(name, short, stadium, rival):
    return f"""
    <table class="infobox vcard">
      <tr><th>Full name</th><td>{name}</td></tr>
      <tr><th>Ground</th><td>{stadium}<sup><a href="#cite_note-ground">[1]</a></sup></td></tr>
      <tr><th>Founded</th><td>1890 (134 years ago)</td></tr>
      <tr><th>Head coach</th><td><a href="/wiki/Kim_Coach">Kim Coach</a></td></tr>
    </table>
    <div class="mw-heading"><h2 id="History">History</h2></div>
    <p>In 2000, {short} won the National Cup for the first time.</p>
    <p>In 2022, Nearby won a final against {short} at North Ground.</p>
    <p>In 2001, {short} won its greatest match in the National Cup.</p>
    <h2><span id="Rivalries">Rivalries</span></h2>
    <p>The club has a long-standing rivalry with <a href="/wiki/{rival}_F.C.">{rival}</a> in the region.</p>
    <p>The club is believed to have a rivalry with <a href="/wiki/Unknown_F.C.">Unknown</a> dating back to 1990.</p>
    <ol><li id="cite_note-ground"><a href="https://club.example/stadium">Official club ground</a>
    <a href="https://club.example.other.example/fake">Unrelated domain</a></li></ol>
    """


class FakeWikipedia(Wikipedia):
    def __init__(self):
        self.calls = []
        self.broken = set()
        self.ambiguous = False
        self.latest = {1: 101, 2: 201, 3: 301}
        self.pages_by_id = {
            1: ("Alton F.C.", "Q11"),
            2: ("Birch F.C.", "Q22"),
            3: ("Alton (fictional alternate)", "Q33"),
        }
        self.html = {
            101: article("Alton Football Club", "Alton", "North Ground", "Birch"),
            102: article("Alton Football Club", "Alton", "South Ground", "Birch"),
            201: article("Birch Football Club", "Birch", "Birch Ground", "Alton"),
            301: article("Alton Football Club", "Alton", "Third Ground", "Birch"),
        }

    def request(self, **params):
        self.calls.append(params)
        if params["action"] == "parse":
            rev = params["oldid"]
            identity = rev // 100
            if identity in self.broken:
                raise WikipediaError("Test Wikipedia request failed.")
            return {"parse": {"pageid": identity, "revid": rev, "text": self.html[rev]}}
        assert (
            "rvlimit" not in params
        )  # This is invalid when titles contains multiple pages.
        if "pageids" in params:
            ids = [int(value) for value in params["pageids"].split("|")]
        else:
            ids = (
                ([1, 3] if self.ambiguous else [1])
                if "Alton" in params["titles"]
                else [2]
            )
        return {
            "query": {
                "pages": [
                    {
                        "ns": 0,
                        "pageid": i,
                        "title": self.pages_by_id[i][0],
                        "pageprops": {"wikibase_item": self.pages_by_id[i][1]},
                        "revisions": [
                            {
                                "revid": self.latest[i],
                                "timestamp": "2025-07-01T00:00:00Z",
                            }
                        ],
                    }
                    for i in ids
                ]
            }
        }


class Provider:
    def __init__(self, data=None):
        self.data = deepcopy(data or PROVIDER)
        self.calls = []
        self.error = None

    def __call__(self, path, envfile):
        self.calls.append((path, envfile))
        if self.error:
            raise ValueError(self.error)
        return self.data


class ASGIResponse:
    def __init__(self, messages):
        self.status_code = messages[0]["status"]
        self.text = b"".join(
            message.get("body", b"") for message in messages[1:]
        ).decode()

    def json(self):
        return json.loads(self.text)


class ASGIClient:
    def __init__(self, app):
        self.app = app

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, *, json):
        return self.request("POST", path, json)

    def request(self, method, path, body=None):
        messages = []
        path, _, query = path.partition("?")

        async def receive():
            return {
                "type": "http.request",
                "body": json.dumps(body).encode() if body is not None else b"",
            }

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "method": method,
            "path": path,
            "query_string": query.encode(),
            "headers": [(b"content-type", b"application/json")],
        }
        asyncio.run(self.app(scope, receive, send))
        return ASGIResponse(messages)


def server(tmp_path, provider, wiki):
    app = FastAPI()

    @app.exception_handler(ValueError)
    async def invalid(_, error):
        return JSONResponse({"detail": str(error)}, 400)

    register_league_import(app, tmp_path, tmp_path / ".env", provider, wikipedia=wiki)
    return ASGIClient(app)


def post(client, path, **body):
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def stadium(workspace, project="clubhouse"):
    return next(
        c
        for row in accepted_league_knowledge(workspace, project)
        if row["club"]["id"] == 12
        for c in row["claims"]
        if c["predicate"] == "stadium"
    )


def test_import_restarts_and_answers_offline_with_pinned_receipts(tmp_path):
    provider, wiki = Provider(), FakeWikipedia()
    client = server(tmp_path, provider, wiki)
    root = "/api/projects/clubhouse/league-imports"
    assert client.get(root).json()["batches"] == []
    assert not provider.calls and not wiki.calls
    batch = post(client, root, competition="DED", season=2024)
    assert batch["pending"] == 2 and batch["season"] == {
        "id": 30,
        "year": 2024,
        "start": "2024-08-01",
        "end": "2025-05-01",
    }
    assert provider.calls == [("competitions/DED/teams?season=2024", tmp_path / ".env")]
    assert post(client, root, competition="DED", season=2024)["id"] == batch["id"]
    assert len(provider.calls) == 1
    path = root + "/" + str(batch["id"])
    checked_once = post(client, path + "/advance")
    assert checked_once["pending"] == 1 and checked_once["fetched"] == 1

    restarted = server(tmp_path, provider, wiki)
    assert restarted.get(path).json() == checked_once
    completed = post(restarted, path + "/advance")
    assert completed["fetched"] == 2 and completed["pending"] == 0
    assert [call["oldid"] for call in wiki.calls if call["action"] == "parse"] == [
        101,
        201,
    ]
    assert accepted_league_knowledge(tmp_path, "other_project") == []
    assert (
        restarted.get("/api/projects/other_project/league-imports").json()["batches"]
        == []
    )
    wiki.broken = {1, 2}
    provider.error = "offline"
    saved = accepted_league_knowledge(tmp_path, "clubhouse")
    assert [(r["club"]["id"], r["article"]["qid"]) for r in saved] == [
        (12, "Q11"),
        (15, "Q22"),
    ]
    alton = saved[0]
    assert {c["kind"] for c in alton["claims"]} == {
        "identity",
        "people",
        "moment",
        "rivalry",
    }
    assert (
        next(c for c in alton["claims"] if c["kind"] == "rivalry")["related"][
            "provider_id"
        ]
        == 15
    )
    assert len([c for c in alton["claims"] if c["kind"] == "moment"]) == 1
    assert (
        next(c for c in alton["claims"] if c["kind"] == "people")["related"]["title"]
        == "Kim Coach"
    )
    assert all("Unknown" not in c["text"] for c in alton["claims"])
    assert len(completed["clubs"][0]["issues"]) == 2
    ground = stadium(tmp_path)
    assert ground["source"]["official_refs"] == ["https://club.example/stadium"]
    assert (
        ground["source"]["url"].endswith("/101")
        and ground["source"]["passage"] == "Ground North Ground"
    )
    with journal(tmp_path, "clubhouse") as db:
        assert league_evidence(db, ground["ref"]) == ground
    assert len(provider.calls) == 1 and len(wiki.calls) == 4


def test_failures_refresh_review_and_reversal_preserve_journal_history(tmp_path):
    provider, wiki = Provider(), FakeWikipedia()
    client = server(tmp_path, provider, wiki)
    root = "/api/projects/clubhouse/league-imports"
    first = post(client, root, competition="DED", season=2024)
    one = root + "/" + str(first["id"])
    wiki.broken = {2}
    post(client, one + "/advance")
    failed = post(client, one + "/advance")
    assert failed["failed"] == 1 and failed["clubs"][1]["article"] is None
    assert stadium(tmp_path)["value"] == "North Ground"
    wiki.broken.clear()
    assert post(client, one + "/retry")["pending"] == 1
    settled = post(client, one + "/advance")
    assert settled["failed"] == 0 and settled["fetched"] == 2

    provider.error = "provider unavailable"
    assert (
        client.post(
            root, json={"competition": "DED", "season": 2024, "refresh": True}
        ).status_code
        == 400
    )
    assert len(client.get(root).json()["batches"]) == 1
    provider.error = None
    updated = post(client, root, competition="DED", season=2024, refresh=True)
    two = root + "/" + str(updated["id"])
    wiki.latest[1] = 102
    revisited = post(client, two + "/advance")
    pending = next(
        item for item in revisited["clubs"][0]["issues"] if item.get("options")
    )
    assert stadium(tmp_path)["value"] == "North Ground"
    south = next(
        option for option in pending["options"] if option["value"] == "South Ground"
    )
    assert (
        client.post(
            two + f"/reviews/12/{pending['id']}", json={"selection": "invented"}
        ).status_code
        == 400
    )
    reviewed = post(
        client, two + f"/reviews/12/{pending['id']}", selection=south["ref"]
    )
    assert all(item["id"] != pending["id"] for item in reviewed["clubs"][0]["issues"])
    assert stadium(tmp_path)["value"] == "South Ground"
    post(client, two + "/advance")

    latest = post(client, root, competition="DED", season=2024, refresh=True)
    three = root + "/" + str(latest["id"])
    wiki.broken = {1}
    assert post(client, three + "/advance")["failed"] == 1
    assert stadium(tmp_path)["value"] == "South Ground"
    post(client, three + "/reverse")
    assert stadium(tmp_path)["value"] == "South Ground"
    post(client, two + "/reverse")
    assert stadium(tmp_path)["value"] == "North Ground"
    with journal(tmp_path, "clubhouse") as db:
        assert league_evidence(db, south["ref"]) == south
    post(client, one + "/reverse")
    assert accepted_league_knowledge(tmp_path, "clubhouse") == []


def test_ambiguous_article_requires_explicit_identity_review(tmp_path):
    provider, wiki = Provider(), FakeWikipedia()
    wiki.ambiguous = True
    client = server(tmp_path, provider, wiki)
    root = "/api/projects/clubhouse/league-imports"
    batch = post(client, root, competition="DED", season=2024)
    path = root + "/" + str(batch["id"])
    ambiguous = post(client, path + "/advance")
    alton = ambiguous["clubs"][0]
    assert alton["article"] is None and alton["claims"] == []
    issue = alton["issues"][0]
    assert {candidate["qid"] for candidate in issue["candidates"]} == {"Q11", "Q33"}
    assert (
        post(client, path + f"/reviews/12/{issue['id']}", selection="Q11")["pending"]
        == 2
    )
    confirmed = post(client, path + "/advance")
    assert confirmed["clubs"][0]["article"]["qid"] == "Q11"
    assert wiki.calls[-2]["pageids"] == "1"
    post(client, path + "/advance")
    refreshed = post(client, root, competition="DED", season=2024, refresh=True)
    assert (
        post(client, root + f"/{refreshed['id']}/advance")["clubs"][0]["article"]["qid"]
        == "Q11"
    )


@pytest.mark.parametrize("change", ["competition", "season", "duplicate", "empty"])
def test_rejects_wrong_or_incomplete_provider_roster_without_writing(tmp_path, change):
    provider = Provider()
    if change == "competition":
        provider.data["competition"]["code"] = "PL"
    elif change == "season":
        provider.data["season"]["startDate"] = "2023-08-01"
    elif change == "duplicate":
        provider.data["teams"][1]["id"] = provider.data["teams"][0]["id"]
    else:
        provider.data["teams"] = []
    wiki = FakeWikipedia()
    client = server(tmp_path, provider, wiki)
    root = "/api/projects/clubhouse/league-imports"
    assert (
        client.post(root, json={"competition": "DED", "season": 2024}).status_code
        == 400
    )
    assert accepted_league_knowledge(tmp_path, "clubhouse") == []
    assert wiki.calls == []


def test_new_league_uses_provider_code_and_seasons_remain_separate(tmp_path):
    provider = Provider()
    provider.data["competition"].update(code="BL1", name="Bundesliga", id=2002)
    client = server(tmp_path, provider, FakeWikipedia())
    root = "/api/projects/clubhouse/league-imports"
    first = post(client, root, competition="bl1", season=2024)
    provider.data["season"].update(id=29, startDate="2023-08-02", endDate="2024-05-01")
    provider.data["filters"]["season"] = 2023
    second = post(client, root, competition="BL1", season=2023)
    assert first["id"] != second["id"]
    assert {
        r["season"]["year"] for r in accepted_league_knowledge(tmp_path, "clubhouse")
    } == {2023, 2024}
    assert provider.calls[0][0] == "competitions/BL1/teams?season=2024"


@pytest.mark.skipif(
    os.getenv("FOOTBALL_LEAGUE_LIVE_SMOKE") != "1",
    reason="requires an opted-in provider token and public Wikipedia",
)
def test_live_eredivisie_roster_and_pinned_ajax():
    path = "competitions/DED/teams?season=2025"
    envfile = Path(os.getenv("FOOTBALL_DATA_ENV_FILE", ".env"))
    season = roster_from(fetch(path, envfile), "DED", 2025, path)
    assert season["season"]["year"] == 2025
    ajax = next(club for club in season["clubs"] if club["short_name"] == "Ajax")
    wiki = Wikipedia()
    result = resolve(wiki, ajax, season["clubs"], "DED")
    assert result["article"]["qid"] and result["article"]["revision"]
    assert {item["kind"] for item in result["claims"]} >= {"identity", "people"}
    assert all(
        item["source"]["revision"] == result["article"]["revision"]
        for item in result["claims"]
    )


def test_unlinked_rivals_in_saved_passages_use_unique_season_identities():
    from kg_rag_pipeline.league_import import resolve_rival_passage, rivalry_names

    milan = {"id": 98, "name": "AC Milan", "aliases": ["AC Milan", "Milan"]}
    inter = {"id": 108, "name": "FC Internazionale Milano", "aliases": ["FC Internazionale Milano"]}
    names = rivalry_names([milan, inter], {})
    def resolve_sentence(text):
        source = dict(passage=text, section="Club rivalries", revision=123)
        issue = dict(proposal=dict(predicate="rivalry_passage", ref="saved", source=source))
        return resolve_rival_passage(issue, milan, names)[0]

    for text in (
        "The club has a long-standing rivalry with Inter, with whom they contest the derby.",
        "Following the aftermath of the Calciopoli, local rivals Internazionale dominated Serie A.",
        "Milan also has a rivalry with Inter.",
        "Milan’s main rivalry is with its neighbour club, Inter Milan.",
        "Having a strong local rivalry, Milan and Inter contest the Derby della Madonnina.",
    ):
        [relationship] = resolve_sentence(text)
        assert relationship["related"]["provider_id"] == 108
        assert relationship["ref"] == "saved"
        assert relationship["source"]["passage"] == text
    assert not resolve_sentence("Another club has a long-standing rivalry with Inter.")
    assert not resolve_sentence("The club has no rivalry with Inter.")
    names["inter"][999] = dict(inter, id=999)
    assert not resolve_sentence("The club has a rivalry with Inter.")


def test_saved_rival_list_keeps_known_edge_after_reviewing_unmatched_names(tmp_path):
    provider, wiki = Provider(), FakeWikipedia()
    wiki.html[101] += "<h2>Rivalries</h2><p>Other rivalries: Birch, Unlisted Athletic, Unknown United.</p>"
    client = server(tmp_path, provider, wiki)
    root = "/api/projects/clubhouse/league-imports"
    batch = post(client, root, competition="DED", season=2024)
    step = root + f"/{batch['id']}"
    state = post(client, step + "/advance")
    alton = next(c for c in state["clubs"] if c["club"]["id"] == 12)
    remaining = next(i for i in alton["issues"] if "Still to identify" in i["reason"])
    assert "Unlisted Athletic" in remaining["reason"]
    ref = remaining["proposal"]["ref"]
    assert any(c["ref"] == ref and c["related"]["provider_id"] == 15 for c in alton["claims"])
    post(client, step + f"/reviews/12/{remaining['id']}", selection="dismiss")
    again = client.get(step).json()
    alton = next(c for c in again["clubs"] if c["club"]["id"] == 12)
    assert remaining["id"] not in {i["id"] for i in alton["issues"]}
    assert ref in {c["ref"] for c in alton["claims"]}
