"""Offline fan replies from recovered identities, graph relationships and match receipts."""

import json
import re
from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

from . import football_data as fd
from . import fan_voice, matchday
from .football import score
from .pack_store import journal

LIBRARY = json.loads((Path(__file__).parent / "packs/football/fans.json").read_text())
NAMES = {"Man City": "Manchester City", "Man United": "Manchester United",
         "Brighton Hove": "Brighton", "Brighton & Hove Albion": "Brighton",
         "Tottenham Hotspur": "Tottenham", "Nottingham": "Nottingham Forest",
         "Newcastle": "Newcastle United", "AFC Bournemouth": "Bournemouth",
         "Wolverhampton Wanderers": "Wolverhampton", "West Ham United": "West Ham"}


def canonical(name):
    return NAMES.get(name, name)


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", canonical(name).lower()).strip("_")


class FanQuestion(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    timezone: str = Field(default="UTC", max_length=80)
    club_id: str | None = None
    conversation_id: str | None = Field(default=None, max_length=80)


def clubs(feeds):
    result = {slug(n): n for n in LIBRARY["profiles"]}
    for game in feeds.get("matches", {}).get("rows", {}).values():
        for side in ("homeTeam", "awayTeam"):
            name = canonical(fd.club_name(game[side]))
            result[slug(name)] = name
    return result


def legacy_source(key):
    for item in LIBRARY["rivals"]:
        if key == f"derby-{item['id']}":
            return "soccer_ai_architecture_kg.db / kg_nodes", item
    for item in LIBRARY["profiles"].values():
        if key == f"identity-{item['id']}":
            return "soccer_ai.db / club_identity", item
    for kind in ("legends", "moments"):
        for item in LIBRARY[kind]:
            if key == f"{kind}-{item['id']}":
                return "soccer_ai.db / club_" + kind, item
    return None


def respond(name, question, feeds, rows, links, conflicts, previous=None):
    facts = []

    def say(text, *refs):
        facts.append(dict(text=text, refs=list(refs)))

    text = question.casefold()
    profile = LIBRARY["profiles"].get(name, {})
    roster = clubs(feeds)
    mentioned = [n for n in roster.values() if n != name and
                 re.search(r"\b" + re.escape(n.casefold()) + r"\b", text)]
    opponents = list(dict.fromkeys(mentioned))
    if len(opponents) > 1:
        return dict(response="Which opponent do you want to talk about?", facts=[], mood="unknown", opponent=None)
    opponent = next(iter(opponents), None)
    if not opponent and previous and re.search(r"\b(they|them|that derby|that match)\b", text):
        opponent = previous
    fixtures = feeds.get("matches", {})
    games = []
    for m in fixtures.get("rows", {}).values():
        home, away = [canonical(fd.club_name(m[s])) for s in ("homeTeam", "awayTeam")]
        if name in (home, away):
            games.append((m, away if name == home else home, name == home))
    games.sort(key=lambda item: item[0]["utcDate"])
    finished = [g for g in games if g[0]["status"] == "FINISHED"][-5:]
    blocked = {c["matchId"] for c in conflicts}
    mood = "unknown"
    refs, points, form = [], 0, []
    for m, _, home in finished:
        if m["id"] in blocked:
            finished = []
            break
        local = links.get(m["id"])
        row = rows[local] if local else fd.fixture(m)
        delta = (row["ft_home"] - row["ft_away"]) * (1 if home else -1)
        points += 3 if delta > 0 else int(delta == 0)
        form.append("W" if delta > 0 else "D" if delta == 0 else "L")
        refs.append(fd.ref(fixtures, m["id"]))
        if local:
            refs.append(local)
    if finished:
        # 5 * X avoids floating point drift at the documented tier boundaries.
        total = 3 * len(form)
        scaled = 5 * (2 * points - total)
        mood = next((label for threshold, label in [(3,"euphoric"),(1,"confident"),(-1,"neutral"),(-3,"anxious")]
                     if scaled > threshold * total), "frustrated")
    rivalries = [r for r in LIBRARY["rivals"] if name in [canonical(n) for n in r["teams"]]]
    upcoming = next((g for g in games if g[0]["status"] in ("TIMED","SCHEDULED")
                     and g[0]["utcDate"] >= fd.utc() and (not opponent or g[1] == opponent)), None)
    weekdays = re.findall(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", text)
    if weekdays:
        saved_day = date.fromisoformat(upcoming[0]["utcDate"][:10]).strftime("%A").lower() if upcoming else None
        if set(weekdays) != {saved_day}:
            note = f"Which fixture do you mean by {weekdays[0].title()}?"
            return dict(response=note, facts=[dict(text=note, refs=[])], mood=mood, opponent=opponent)
    if not opponent and upcoming:
        opponent = upcoming[1]
    for kind, pattern, field in [("moments", "moment|history|historic", "title"), ("legends", "legend|hero", "name")]:
        if re.search(pattern, text):
            stories = [v for v in LIBRARY[kind] if canonical(v["club"]) == name]
            for item in stories[:3]:
                say(f"{item[field]}: {item.get('story') or item.get('significance') or item.get('achievements')}", f"{kind}-{item['id']}")
            if not stories:
                say("I need a sourced club story for that question.")
            return dict(response=" ".join(f["text"] for f in facts), facts=facts, mood=mood, opponent=opponent)
    relevance = re.search(r"nervous|excited|confident|worried|sunday|saturday|feel|mood|derby|rival|form|next|stand|table|last|result|match|fixture|position|season|who are (we|you)", text)
    if not relevance and not mentioned:
        say("Ask me about our form, table position, next opponent or a rivalry.")
    else:
        if profile:
            say(f"We’re {profile['nickname'].split(',')[0]}.", f"identity-{profile['id']}")
        if finished:
            say(f"I’m {mood} about our form. We took {points} points from {len(form)} matches ({'–'.join(form)}).", *refs)
            last = finished[-1][0]
            row = rows[links[last["id"]]] if last["id"] in links else fd.fixture(last)
            say("Our last result was " + score(row) + ".", fd.ref(fixtures, last["id"]), *([links[last["id"]]] if last["id"] in links else []))
        else:
            say("I need verified recent results to judge our form.")
        if upcoming:
            m, other, home = upcoming
            venue = "at home" if home else "away"
            say(f"We play {other} {venue} on {m['utcDate'][:10]}.", fd.ref(fixtures, m["id"]))
        elif re.search(r"next|fixture", text):
            say("I have no upcoming fixture for that pairing in the saved schedule.")
        table = feeds.get("standings", {})
        standing = next((r for r in table.get("rows", {}).values() if canonical(fd.club_name(r["team"])) == name), None)
        if standing and table.get("season", {}).get("id") == fixtures.get("season", {}).get("id"):
            if standing["position"] == 1:
                say("We’re leading the table.", fd.ref(table, standing["team"]["id"]))
            say(f"We’re in position {standing['position']} on {standing['points']} points.",
                fd.ref(table, standing["team"]["id"]))
        elif re.search(r"table|position|stand", text):
            say("I need a standings row for our season.")
        for rivalry in rivalries:
            pair = [canonical(n) for n in rivalry["teams"]]
            if opponent in pair or ("rival" in text and not mentioned):
                other = next(n for n in pair if n != name)
                say(f"The {rivalry['name']} against {other} means more to us.", f"derby-{rivalry['id']}")
    return dict(response=" ".join(f["text"] for f in facts), facts=facts, mood=mood, opponent=opponent)


def register_fans(app, workspace, materialize, imported, envfile, fetch_resource=fd.fetch):
    from . import supporter_history

    prefix = "/api/projects/{project}/fans"

    snapshots = matchday.Snapshots(workspace, envfile, fetch_resource)

    @app.get(prefix + "/rosters")
    def rosters(project: str):
        with journal(workspace, project):
            return matchday.roster()

    @app.get(prefix + "/{club_id}/matchday")
    def opening(project: str, club_id: str, timezone: str = "UTC"):
        member = matchday.membership(club_id)
        if not member:
            raise HTTPException(404, "Unknown season membership")
        snapshots.prepare(project, member[0])
        with journal(workspace, project) as db:
            context = matchday.match_context(db, member, imported(db), timezone)
        return dict(context=context, opening=matchday.greeting(context))

    def member_id(entry):
        return f"{entry['competition']['code']}-{entry['season']['year']}-{entry['club']['id']}"

    def imported_reply(entry, message):
        q = message.casefold()
        topics = next((topics for topics, pattern in (
            ({"landmark", "landmarks"}, r"\blandmarks?\b"),
            ({"stadium", "ground", "home_ground"}, r"\b(stadium|ground|venue)\b"),
            ({"worst_moments"}, r"\b(worst|low point|disaster)\b"),
            ({"great_moments", "moments"}, r"\b(greatest|best|high point)\b"),
            ({"heroes", "legends"}, r"\b(heroes|legends?|club icons?)\b"),
        ) if re.search(pattern, q)), set())
        wants = next((kind for kind, pattern in (
            ("rivalry", r"rival|derb"), ("moment", r"moment|history|historic"),
            ("people", r"person|legend|hero|player|coach|manager|squad"),
            ("identity", r"identity|name|founded|stadium|ground|venue|landmark"),
        ) if re.search(pattern, q)), None)
        live = re.search(r"next|table|position|standings|last result|mood|form", q)
        squad = re.search(r"\bsquad\b|\bwho plays\b|\bcurrent players\b", q)
        if squad:
            year = re.search(r"\b(?:19|20)\d{2}\b", q)
            current = re.search(r"\b(current|now|today)\b", q)
            season = entry["season"]
            dated = season.get("start") and season.get("end") and season["start"] <= fd.utc()[:10] <= season["end"]
            selected = [c for c in entry["claims"] if c["predicate"] == "squad_member"] if (
                (not year or int(year[0]) == season["year"]) and (not current or dated)
            ) else []
        elif live:
            selected = []
        else:
            claims = [c for c in entry["claims"] if c["predicate"] != "squad_member"]
            selected = [c for c in claims if c.get("topic") in topics or c["predicate"] in topics]
            if not selected and (not topics or topics == {"heroes", "legends"}):
                selected = [c for c in claims if not wants or c["kind"] == wants]
            selected = selected[:3]
        facts = [dict(text=c["text"], refs=[c["ref"]]) for c in selected]
        return dict(response=" ".join(f["text"] for f in facts) or "I need more saved evidence for that question.",
                    facts=facts, mood="unknown", opponent=None)

    @app.get(prefix)
    def fan_list(project: str):
        with journal(workspace, project) as db:
            feeds = materialize(db)[2]
            return ([dict(id=k, name=v) for k, v in sorted(clubs(feeds).items())] +
                    [dict(id=member_id(e), name=f"{e['club']['name']} · {e['competition']['code']} {e['season']['year']}") for e in imported(db)])

    @app.get("/api/v1/clubs")
    def original_clubs():
        return dict(data=fan_list("default"))

    @app.get(prefix + "/{club_id}/latest-conversation")
    def replay(project: str, club_id: str):
        with journal(workspace, project) as db:
            empty = dict(conversation_id=None, turns=[])
            if not db.execute("select 1 from sqlite_master where name='fan_turns'").fetchone():
                return empty
            name = clubs(materialize(db)[2]).get(club_id.replace("-", "_"), club_id)
            latest = db.execute(
                "select t.thread from fan_turns t join fan_threads h on h.id=t.thread "
                "where h.club=? order by t.id desc limit 1", (name,)
            ).fetchone()
            if not latest:
                return empty
            turns = []
            has_receipts = any(col[1] == "receipt" for col in db.execute("pragma table_info(fan_turns)"))
            receipt = "receipt" if has_receipts else "null"
            for q, response, saved in db.execute(
                f"select question,response,{receipt} from fan_turns where thread=? order by id", latest
            ):
                turn = json.loads(saved) if saved else dict(mode="saved", facts=[dict(text=response, refs=[])])
                turns.append(dict(question=q, response=response, **turn))
            return dict(conversation_id=latest[0], turns=turns)

    @app.post(prefix + "/chat")
    def fan_chat(project: str, body: FanQuestion):
        member = matchday.membership(body.club_id)
        if member:
            snapshots.prepare(project, member[0])
        context = None
        with journal(workspace, project, True) as db:
            rows, _, feeds, links, conflicts = materialize(db)
            name = clubs(feeds).get((body.club_id or "").replace("-", "_"))
            entries = imported(db)
            entry = next((e for e in entries if member_id(e) == body.club_id), None)
            if member:
                name = body.club_id
            elif entry:
                name = member_id(entry)
            if not name:
                raise HTTPException(400, "Select a club first.")
            db.execute("create table if not exists fan_threads(id text primary key,club text,opponent text)")
            thread = body.conversation_id or uuid4().hex
            last = db.execute("select club,opponent from fan_threads where id=?", (thread,)).fetchone()
            if last and last[0] != name:
                thread, last = uuid4().hex, None
            previous = last[1] if last else None
            if member:
                context = matchday.match_context(db, member, entries, body.timezone, question=body.message, previous=previous)
                a = matchday.response(context, body.message, previous)
                if entry and re.search(r"legend|player|squad|hero|history|landmark", body.message, re.I):
                    a = imported_reply(entry, body.message)
            else:
                a = imported_reply(entry, body.message) if entry else respond(name, body.message, feeds, rows, links, conflicts, previous)
            db.execute("create table if not exists fan_turns(id integer primary key,thread text,question text,response text)")
            history = list(reversed(db.execute("select question,response from fan_turns where thread=? order by id desc limit 6", (thread,)).fetchall()))
            revision = db.execute("select max(id) from fan_turns where thread=?", (thread,)).fetchone()[0]
            previous_discussion = {}
            if revision and any(c[1] == "receipt" for c in db.execute("pragma table_info(fan_turns)")):
                saved = db.execute("select receipt from fan_turns where id=?", (revision,)).fetchone()[0]
                previous_discussion = json.loads(saved).get("discussion", {}) if saved else {}
        # Never hold a project journal lock while waiting on an external service.
        display = entry["club"]["name"] if entry else name
        if member or entry:
            club = member[2] if member else entry["club"]
            display = canonical(club.get("short") or club["name"])
            pick = supporter_history.reply(body.message, club, entries, previous_discussion)
            if member and pick is None:
                pick = matchday.player_opinion(body.message, history, body.club_id, member[2]["short"], LIBRARY["legends"],
                                              entry["claims"] if entry else ())
            if pick:
                a = pick
        a = fan_voice.render(fan_voice.credential(envfile), display, LIBRARY["profiles"].get(display, {}),
                             body.message, history, a, context=None if "discussion" in a else context)
        with journal(workspace, project, True) as db:
            latest = db.execute("select max(id) from fan_turns where thread=?", (thread,)).fetchone()[0]
            if latest != revision:
                raise HTTPException(409, "Conversation changed. Please ask again.")
            db.execute("insert or replace into fan_threads values(?,?,?)", (thread,name,a["opponent"]))
            if not any(col[1] == "receipt" for col in db.execute("pragma table_info(fan_turns)")):
                db.execute("alter table fan_turns add column receipt text")
            refs = list(dict.fromkeys(k for fact in a["facts"] for k in fact["refs"]))
            supporter_history.preserve_sources(db, refs)
            sources = [dict(ref=k, url=f"/api/projects/{project}/source/{k}") for k in refs]
            receipt = json.dumps(dict(mode=a["mode"], facts=a["facts"], sources=sources, opponent=a["opponent"],
                                      discussion=a.get("discussion", {})))
            db.execute("insert into fan_turns(thread,question,response,receipt) values(?,?,?,?)",
                       (thread,body.message,a["response"],receipt))
        return dict(**a, conversation_id=thread, sources=sources, context=context)

    @app.post(prefix + "/chat/stream")
    def fan_stream(project: str, body: FanQuestion):
        answer = fan_chat(project, body)
        def events():
            claims = answer["facts"] or [matchday.fact(answer["response"])]
            for index, claim in enumerate(claims):
                chunk = dict(type="claim", text=(" " if index else "") + claim["text"],
                             claim=claim, conversation_id=answer["conversation_id"], mode=answer["mode"])
                yield "data: " + json.dumps(chunk) + "\n\n"
            yield "data: " + json.dumps(dict(answer, type="turn", text="")) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(events(), media_type="text/event-stream")

    @app.get("/api/v1/leagues")
    def original_leagues():
        with journal(workspace, "default") as db:
            feeds = materialize(db)[2]
            teams = {slug(canonical(fd.club_name(m[side]))):canonical(fd.club_name(m[side]))
                     for m in feeds.get("matches", {}).get("rows", {}).values() for side in ("homeTeam","awayTeam")}
            groups = {"PL": [dict(id=k, display_name=v) for k,v in sorted((teams or clubs(feeds)).items())]}
            for e in imported(db):
                groups.setdefault(f"{e['competition']['code']} {e['season']['year']}", []).append(dict(id=member_id(e),display_name=e["club"]["name"]))
            return dict(data=[dict(league_id=k,display_name="Premier League" if k=="PL" else k,
                        competition_code=k,sport="football",country="",club_count=len(v),clubs=v) for k,v in groups.items()])

    @app.get("/api/v1/fan/{club}/mood")
    def original_mood(club: str):
        with journal(workspace, "default") as db:
            rows, _, feeds, links, conflicts = materialize(db)
            name = clubs(feeds).get(club.replace("-", "_"))
            if not name:
                raise HTTPException(404, "Unknown club")
            result = respond(name, "our mood", feeds, rows, links, conflicts)
            return dict(mood=dict(current_mood=result["mood"], mood_reason=result["response"]))

    @app.post("/api/v1/chat")
    def original_chat(body: FanQuestion):
        return fan_chat("default", body)

    @app.post("/api/v1/chat/stream")
    def original_stream(body: FanQuestion):
        return fan_stream("default", body)
