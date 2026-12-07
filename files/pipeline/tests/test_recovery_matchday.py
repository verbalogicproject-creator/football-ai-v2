import json
from datetime import timedelta
from pathlib import Path
import runpy
import shutil
import pytest
from kg_rag_pipeline import bilingual_supporters as eu, daily_news, football_data as fd
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install, journal
from test_league_import import ASGIClient

ROOT=Path(__file__).resolve().parents[3]


def app(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace"
    install("football",workspace)
    monkeypatch.setattr(fd,"utc",lambda:"2026-12-06T23:00:00Z")
    def offline(*args):raise OSError("offline")
    return ASGIClient(create_app(workspace,fetch_resource=offline)),workspace


def test_title_match_cup_and_language(tmp_path,monkeypatch):
    directory=tmp_path/"candidate"
    shutil.copytree(eu.PACKS,directory)
    src=ROOT/"release/europe/staging/worker-wave/DED/edition.json"
    shutil.copyfile(src,directory/"bilingual-DED.json")
    editions=eu.Editions(directory)
    monkeypatch.setattr(eu,"Editions",lambda:editions)
    client,ws=app(tmp_path,monkeypatch)
    api="/api/projects/fixture/fans/chat"
    body={"club_id":"DED-2026-666","message":"Who did Twente beat to win the title?"}
    answer=client.post(api,json=body).json()
    assert "NAC Breda 0–2 FC Twente" in answer["response"]
    for cited in answer["sources"]:
        assert client.get(cited["url"]).status_code==200
    assert answer["discussion"]["historical_match"]["season"]=="2009/2010"
    # Recreate the application and its dependencies over the existing project journal.
    def offline(*args):
        raise OSError("offline")
    client=ASGIClient(create_app(ws,fetch_resource=offline))
    body["conversation_id"]=answer["conversation_id"]
    for q,expected in (("In het Nederlands","Eredivisietitel"),("En in de beker?","halve finale")):
        reply=client.post(api,json=dict(body,message=q)).json()
        assert expected in reply["response"] and reply["conversation_id"]==body["conversation_id"]


def test_scoped_alternatives_replay_with_the_expected_sources(tmp_path, monkeypatch):
    monkeypatch.setenv("FOOTBALL_PREVIEW_EDITIONS", str(ROOT/"release/europe/staging/soccer-recovery"))
    client,_ = app(tmp_path, monkeypatch)
    api = "/api/projects/fixture/fans/chat"
    exam = json.loads((ROOT/"release/evolved-fresh-clubs.json").read_bytes())
    for case in (item for item in exam["cases"] if not item["passed"]):
        result = client.post(api,json={"club_id":case["club"],"message":case["question"]})
        assert result.status_code == 200
        reply = result.json()
        assert reply["discussion"]["language"] == case["expected_language"]
        assert all(term.casefold() in reply["response"].casefold() for term in case["expected_terms"]), reply["response"]
        reopened = [client.get(item["url"]) for item in reply["sources"]]
        assert reopened and all(item.status_code == 200 for item in reopened)
        citations = [item.json()["citation"] for item in reopened]
        assert any(item["revision"] == case["expected_revision"] and
                   item["passage"] == case["expected_passage"] for item in citations)
    wrong_year = client.post(api,json={"club_id":"DED-2026-666",
        "message":"Klopt het dat Twente in 1984 de beker tegen PSV won, of was PEC Zwolle de tegenstander?"}).json()
    assert wrong_year["discussion"]["language"] == "nl"
    assert not wrong_year["sources"] and "1977" not in wrong_year["response"]


def test_forecast_preview_chat_result_and_postponement(tmp_path,monkeypatch):
    from kg_rag_pipeline import match_forecast as forecasts
    client,ws=app(tmp_path,monkeypatch)
    club="PL-2026-64"
    path=f"/api/projects/trial/fans/{club}"
    ctx=client.get(path+"/matchday").json()["context"]
    forecast=ctx["forecast"]
    assert forecast and sum(forecast["probabilities"])==pytest.approx(1)
    assert ctx["forecast_history"] == [forecast]
    assert forecast["fixture"]["kickoff"]>forecast["issued"] and forecast["performance"]["n"]==380
    answer=client.post("/api/projects/trial/fans/chat",json={
        "club_id":club,"message":"What are our chances?","conversation_id":"forecast-review"
    }).json()
    assert answer["conversation_id"] == "forecast-review"
    assert "draw" in answer["response"] and forecast["id"]==answer["context"]["forecast"]["id"]
    with journal(ws,"trial",True) as db:
        private=json.loads(db.execute("select snapshot from match_forecasts where id=?",(forecast["id"],)).fetchone()[0])
        assert sum(private["dixon_coles_trial"])==pytest.approx(1) and "dixon_coles_trial" not in forecast
        assert forecasts.issue(db,club,dict(ctx,next=dict(ctx["next"],state="Postponed")),fd.utc()) is None
        assert forecasts.issue(db,club,ctx,ctx["next"]["kickoff"]) is None
        name="matchday-PL-2026-matches"
        (raw,)=db.execute("select v.data from feed_state s join feed_versions v on v.id=s.version where s.resource=?",(name,)).fetchone()
        data=json.loads(raw)
        match=next(m for m in data["matches"] if m["id"]==forecast["fixture"]["id"])
        # A scheduled refresh and a different viewer time zone must keep the first issuance.
        fd.store(db, name, data, "2026-12-06T23:05:00Z")
    monkeypatch.setattr(fd, "utc", lambda: "2026-12-06T23:06:00Z")
    refreshed = client.get(path+"/matchday?timezone=Pacific/Auckland").json()["context"]
    assert refreshed["forecast"] == forecast
    assert refreshed["forecast_history"] == [forecast]

    def receipt():
        return client.get(path+"/forecasts/"+forecast["id"]).json()

    def provider_update(status, score, checked):
        match.update(status=status, score=dict(match["score"], fullTime=score))
        with journal(ws, "trial", True) as db:
            fd.store(db, name, data, checked)
        monkeypatch.setattr(fd, "utc", lambda: checked)

    match["homeTeam"], match["awayTeam"] = match["awayTeam"], match["homeTeam"]
    provider_update("TIMED", {"home": None, "away": None}, "2026-12-06T23:07:00Z")
    changed_pair = client.get(path+"/matchday").json()["context"]
    assert changed_pair["forecast"] is None and changed_pair["forecast_history"] == [forecast]
    match["homeTeam"], match["awayTeam"] = match["awayTeam"], match["homeTeam"]
    provider_update("FINISHED", {"home": 1, "away": 1}, "2026-12-06T23:08:00Z")
    assert receipt()["result"] is None  # A future fixture cannot settle early.
    final_observed = "2026-12-31T23:00:00Z"
    provider_update("IN_PLAY", {"home": 1, "away": 1}, final_observed)
    assert receipt()["result"] is None
    match["homeTeam"], match["awayTeam"] = match["awayTeam"], match["homeTeam"]
    provider_update("FINISHED", {"home": 1, "away": 1}, final_observed)
    assert receipt()["result"] is None  # A reused ID does not prove a different match.
    match["homeTeam"], match["awayTeam"] = match["awayTeam"], match["homeTeam"]
    provider_update("FINISHED", {"home": 1, "away": 1}, final_observed)
    replay=client.get(path+"/forecasts/"+forecast["id"]).json()
    assert replay["result"]["score"]=={"home":1,"away":1}
    before_ref = replay["result"]["ref"]
    provider_update("FINISHED", {"home": 2, "away": 2}, "2026-12-31T23:05:00Z")
    current = receipt()
    assert current["result"]["score"] == {"home": 2, "away": 2}
    assert current["result"]["ref"] != before_ref
    for ref, score in [(before_ref, 1), (current["result"]["ref"], 2)]:
        reopened = client.get(f"/api/projects/trial/source/{ref}").json()
        assert reopened["matchId"] == forecast["fixture"]["id"]
        assert reopened["original"]["score"]["fullTime"] == {"home": score, "away": score}
    assert "Full time 2–2" in client.get(path+"/forecasts/"+forecast["id"]+"/view").text
    assert current in client.get(path+"/matchday").json()["context"]["forecast_history"]
    def offline(*args):
        raise OSError("offline")
    client = ASGIClient(create_app(ws, fetch_resource=offline))
    assert receipt() == current
    replay_thread = client.get(path+"/latest-conversation").json()
    assert replay_thread["turns"][0]["context"]["forecast"] == forecast
    with journal(ws,"trial") as db:
        report=runpy.run_path(str(ROOT/"scripts/score-forecast-receipts.py"))["evaluate"](db)
        bucket=next(iter(report.values()))
        assert bucket["dixon_coles"]["n"]==bucket["results_on_dixon_coles"]["n"]==1
    assert dict(replay,result=None)==forecast and client.get("/api/projects/other/fans/"+club+"/forecasts/"+forecast["id"]).status_code==404
    assert client.get("/api/projects/other/fans/"+club+"/latest-conversation").json()["turns"] == []
    other = client.post("/api/projects/other/fans/chat", json={
        "club_id": club, "message": "Who do you support?", "conversation_id": replay_thread["conversation_id"],
    }).json()
    assert other["conversation_id"] == replay_thread["conversation_id"]
    foreign = client.get("/api/projects/other/fans/"+club+"/latest-conversation").json()
    assert [turn["question"] for turn in foreign["turns"]] == ["Who do you support?"]
    assert client.get(path+"/latest-conversation").json() == replay_thread


@pytest.mark.parametrize(("status", "expected"), [("POSTPONED", "rescheduled"), ("CANCELLED", "cancelled")])
def test_forecast_fixture_changes_remain_separate_from_a_full_time_score(tmp_path, monkeypatch, status, expected):
    club = "PL-2026-64"
    path = f"/api/projects/demo/fans/{club}"
    client, ws = app(tmp_path, monkeypatch)
    issued = client.get(path+"/matchday").json()["context"]["forecast"]
    feed = "matchday-PL-2026-matches"
    checked = "2026-12-06T23:10:00Z"
    with journal(ws, "demo", True) as db:
        (snapshot,) = db.execute("select v.data from feed_state s join feed_versions v on v.id=s.version where s.resource=?",(feed,)).fetchone()
        data = json.loads(snapshot)
        game = next(row for row in data["matches"] if row["id"] == issued["fixture"]["id"])
        game["status"] = status
        fd.store(db, feed, data, checked)
    monkeypatch.setattr(fd, "utc", lambda: checked)
    history = client.get(path+"/matchday").json()["context"]["forecast_history"]
    listed = next(row for row in history if row["id"] == issued["id"])
    result = listed["result"]
    assert result["state"] == expected and "score" not in result
    assert client.get("/api/projects/demo/source/"+result["ref"]).json()["original"]["status"] == status
    if status == "POSTPONED":
        rescheduled = fd.utc()
        new_kickoff = daily_news.instant(issued["fixture"]["kickoff"]) + timedelta(minutes=15)
        game.update(status="TIMED", utcDate=new_kickoff.isoformat().replace("+00:00", "Z"))
        with journal(ws, "demo", True) as db:
            fd.store(db, feed, data, rescheduled)
        fresh = client.get(path+"/matchday").json()["context"]
        assert fresh["forecast"]["id"] != issued["id"]
        assert fresh["forecast"]["fixture"]["id"] == issued["fixture"]["id"]
        assert fresh["forecast"]["result"] is None
        assert {row["id"] for row in fresh["forecast_history"]} == {issued["id"], fresh["forecast"]["id"]}


@pytest.mark.parametrize("club",["PL-2026-64","SA-2026-103"])
def test_daily_review_replay_and_outage(tmp_path,monkeypatch,club):
    from wiki_source_research.primary import primary_source
    from hashlib import sha256
    from wiki_source_research.dated_claims import reopen
    if club == "SA-2026-103":
        monkeypatch.setenv("FOOTBALL_PREVIEW_EDITIONS", str(ROOT / "release/europe/staging/soccer-recovery"))
    client,ws=app(tmp_path,monkeypatch)
    worker=runpy.run_path(str(ROOT/"scripts/daily-football-research.py"))
    name,lang,base=daily_news.PILOTS[club]
    url=base.rstrip("/")+"/bulletin"
    at=["2026-12-06T07:00:00Z"]
    monkeypatch.setattr(fd,"utc",lambda:at[0])
    text=["A. Player is unavailable through injury."]
    def fetch(_):
        return "<h1>Team news</h1><time datetime='2026-12-06T06:15:00Z'></time><p>"+text[0]+"</p>"
    def scan(fetcher=fetch):
        return daily_news.discover(ws,"demo",club,fetcher,lambda *_:[url])
    def capture(cache,edition,record,hosts):
        doc=fetch(url)
        src=primary_source(dict(record,checked=at[0]),record["passage"],doc)
        src.update(document_sha256=sha256(doc.encode()).hexdigest(),revision="edition",language=lang)
        return src
    def fresh(*args):return reopen(*args,capture=capture)
    def approve(state,event_id):
        lead,=worker["pending"](ws,"demo")
        row=dict(club=club,id=event_id,subject="A. Player",kind="availability",status=state,effect=0,
                     published="2026-12-06T06:15:00Z" if event_id == "a" else at[0],
                     text={"en":text[0],lang:text[0]},source=dict(url=url,passage=text[0],publisher=name,language=lang,title="Team news"))
        return worker["review"](ws,"demo",lead["key"],row,tmp_path,fresh)
    assert scan()["new_leads"]==1 and approve("ruled_out","a")=="a"
    article_day_question = "What did the team news bulletin report on 2026-12-06?"
    assert scan()["new_leads"]==0 and worker["pending"](ws,"demo")==[]
    at[0]="2026-12-06T12:00:00Z"
    text[0]="A. Player is now available for selection."
    assert scan()["new_leads"]==1 and approve("available","b")=="b"
    opening = client.get(f"/api/projects/demo/fans/{club}/matchday").json()["context"]
    [change] = opening["news"]["changes"]
    assert change["status"] == "available" and change["verified_at"] == at[0]
    at[0]="2026-12-07T12:00:01Z"
    def unavailable(_):raise OSError("publisher unavailable")
    assert scan(unavailable)["errors"]
    with journal(ws,"demo") as db:
        history=daily_news.verified(db,club,daily_news.instant(at[0]))
        assert history[0]["supersedes"]=="a"
        assert [e["id"] for e in daily_news.verified(db,club,daily_news.instant("2026-12-06T10:00:00Z"))]==["a"]
        stale=daily_news.snapshot(db,club,at[0])
        assert stale["checked"]=="2026-12-06T12:00:00Z" and stale["error"] and stale["changes"]==[]
    for e in history:
        assert client.get("/api/projects/demo/source/"+e["refs"][0]).status_code==200
        assert client.get("/api/projects/other/source/"+e["refs"][0]).status_code==404
    latest, original = history
    reopened = client.get("/api/projects/demo/source/"+original["refs"][0]).json()
    [bulletin] = reopened["bulletins"]
    assert bulletin["status"] == "ruled_out" and bulletin["verified_at"] == "2026-12-06T07:00:00Z"
    assert bulletin["superseded_by"]["ref"] == latest["refs"][0]
    assert reopened["citation"]["passage"] == "A. Player is unavailable through injury."
    if club == "PL-2026-64":
        reply = client.post("/api/projects/demo/fans/chat", json={"club_id":club,"message":article_day_question}).json()
        assert {item["ref"] for item in reply["sources"]} == {e["refs"][0] for e in history}
    else:
        # A saved bulletin published before the request was still unavailable before editorial approval.
        at[0] = "2026-12-06T06:45:00Z"
        body = {"club_id":club,"message":article_day_question}
        reply = client.post("/api/projects/demo/fans/chat", json=body).json()
        assert "unavailable through injury" not in reply["response"]
        [register] = reply["sources"]
        report = client.get(register["url"]).json()["citation"]
        assert report["publisher"] == "Supporter bulletin register"
        assert original["refs"][0] not in report["passage"]
        assert client.get("/api/projects/other/source/"+register["ref"]).status_code == 404

        def offline(*args):
            raise OSError("offline")
        restored = ASGIClient(create_app(ws, fetch_resource=offline))
        assert restored.get(register["url"]).json()["citation"] == report
