"""Offline fan replies from recovered identities, graph relationships and match receipts."""

import json
import os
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
from . import fan_research, supporter_guard, grounded_voice, supporter_archive, voice_slot
from .football import score
from .pack_store import journal

LIBRARY = json.loads((Path(__file__).parent / "packs/football/fans.json").read_text(encoding="utf-8"))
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
    research: bool = False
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
            return dict(response=note, facts=[dict(text=note, refs=[])], mood=mood, opponent=opponent, state_sources=refs if finished else [])
    if not opponent and upcoming:
        opponent = upcoming[1]
    for kind, pattern, field in [("moments", "moment|history|historic", "title"), ("legends", "legend|hero", "name")]:
        if re.search(pattern, text):
            stories = [v for v in LIBRARY[kind] if canonical(v["club"]) == name]
            for item in stories[:3]:
                say(f"{item[field]}: {item.get('story') or item.get('significance') or item.get('achievements')}", f"{kind}-{item['id']}")
            if not stories:
                say("I need a sourced club story for that question.")
            return dict(response=" ".join(f["text"] for f in facts), facts=facts, mood=mood, opponent=opponent, state_sources=refs if finished else [])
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
    return dict(response=" ".join(f["text"] for f in facts), facts=facts, mood=mood, opponent=opponent, state_sources=refs if finished else [])


def register_fans(app, workspace, materialize, imported, envfile, fetch_resource=fd.fetch, publish_research=None):
    from . import bilingual_supporters, club_bulletins, supporter_history, season_supporters, daily_news, match_forecast, predictor, supporter_library

    prefix = "/api/projects/{project}/fans"

    editions = bilingual_supporters.Editions()
    editions.register_sources()
    library = supporter_library.configured()
    snapshots = matchday.Snapshots(workspace, envfile, fetch_resource, matchday.PROGRAMME | editions.groups)

    @app.get(prefix + "/{club_id}/research-questions")
    def research_questions(project: str,club_id: str):
        if club_id in editions.clubs:
            return bilingual_supporters.suggestions(editions.clubs[club_id])
        if club_id in season_supporters.CLUBS:
            return season_supporters.suggestions(season_supporters.CLUBS[club_id])
        member=matchday.membership(club_id)
        if not member:
            return []
        with journal(workspace,project) as db:
            records=[c for e in imported(db) if e["club"]["id"]==member[2]["id"] for c in e["claims"]]
        records.extend(fan_research.STORIES.get(member[2]["id"],[]))
        records.extend(fan_research.CLAIMS.get(member[2]["id"],[]))
        return list(dict.fromkeys(c["question"] for c in records if c.get("question") and not c.get("required_focus")))

    @app.get(prefix + "/rosters")
    def rosters(project: str):
        with journal(workspace, project):
            return editions.roster(matchday.roster()) + season_supporters.LEAGUES

    predictor.register(app, workspace, envfile, snapshots, editions, rosters)

    @app.get(prefix + "/{club_id}/matchday")
    def opening(project: str, club_id: str, timezone: str = "UTC"):
        if club_id in season_supporters.CLUBS:
            season_member = season_supporters.CLUBS[club_id]
            context = season_supporters.context(season_member)
            return dict(context=context, opening=season_supporters.opening(season_member, context))
        bilingual = editions.clubs.get(club_id)
        member = bilingual["member"] if bilingual else matchday.membership(club_id)
        if not member:
            raise HTTPException(404, "Unknown season membership")
        snapshots.prepare(project, member[0])
        with journal(workspace, project, True) as db:
            context = matchday.match_context(db, member, imported(db), timezone)
            now = fd.utc()
            context["news"] = daily_news.snapshot(db, club_id, now)
            context["forecast"] = match_forecast.issue(db, club_id, context, now)
            context["forecast_history"] = match_forecast.history(db, club_id)
            if bilingual:
                bilingual = club_bulletins.for_project(db, club_id, bilingual)
        if bilingual:
            bilingual_supporters.club_notes(bilingual, context)
        return dict(context=context, opening=matchday.greeting(context))

    @app.get(prefix + "/{club_id}/forecasts/{key}")
    def forecast_receipt(project: str, club_id: str, key: str):
        with journal(workspace, project, True) as db:
            receipt = match_forecast.receipt(db, club_id, key)
        if not receipt:
            raise HTTPException(404, "Unknown forecast receipt")
        code = club_id.split("-", 1)[0]
        if code in snapshots.groups and matchday.instant(fd.utc()) >= matchday.instant(receipt["fixture"]["kickoff"]):
            snapshots.prepare(project, code)
        with journal(workspace, project, True) as db:
            match_forecast.reconcile(db, club_id, fd.utc())
            return match_forecast.receipt(db, club_id, key)

    @app.get(prefix + "/{club_id}/forecasts/{key}/view")
    def forecast_view(project: str, club_id: str, key: str):
        from html import escape
        from fastapi.responses import HTMLResponse
        f = forecast_receipt(project, club_id, key)
        game = f["fixture"]
        title = escape(game["home"] + " v " + game["away"])
        result = f["result"]
        status = "Awaiting a confirmed result"
        if result:
            if result["state"] == "finished":
                status = f"Full time {result['score']['home']}–{result['score']['away']}"
            else:
                status = {"rescheduled": "Fixture rescheduled", "cancelled": "Fixture cancelled"}[result["state"]]
        def link(text, ref):
            from urllib.parse import quote
            return '<a href="/api/projects/' + quote(project,safe="") + '/source/' + quote(ref,safe="") + '">' + escape(text) + '</a>'
        claims = [link(e["text"]["en"] + " · " + e["published"], e["refs"][0]) for e in f["inputs"]["facts"]]
        if f["inputs"]["standing"]:
            s = f["inputs"]["standing"]
            claims.append(link(s["text"],s["refs"][0]))
        return HTMLResponse('<meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>'+title+
                            '</title><main><h1>'+title+'</h1><p>'+link(game["kickoff"],game["ref"])+'</p><p>'+
                            escape(match_forecast.label(f))+'</p><p>'+escape(f["model"])+' · Results through '+escape(f["trained_through"])+'</p>'+
                            ''.join('<p>'+claim+'</p>' for claim in claims)+'<p>'+(link(status,result["ref"]) if result else status)+'</p></main>')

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
        body.message = supporter_guard.clean(body.message)
        if not body.message:
            raise HTTPException(422, "Enter a supporter question.")
        redirected = supporter_guard.directive(body.message)
        pilot = season_supporters.CLUBS.get(body.club_id)
        profile = library.profiles.get(body.club_id) if library and pilot else None
        bilingual = editions.clubs.get(body.club_id)
        member = bilingual["member"] if bilingual else matchday.membership(body.club_id)
        if member:
            snapshots.prepare(project, member[0], refresh=not redirected)
        context = None
        preview_facts = None
        with journal(workspace, project, True) as db:
            rows, _, feeds, links, conflicts = materialize(db)
            name = clubs(feeds).get((body.club_id or "").replace("-", "_"))
            entries = imported(db)
            if bilingual:
                bilingual = club_bulletins.for_project(db, body.club_id, bilingual)
            entry = next((e for e in entries if member_id(e) == body.club_id), None)
            if member or pilot:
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
            if pilot:
                context = season_supporters.context(pilot)
                a = dict(mood="neutral")
            elif member:
                context = matchday.match_context(db, member, entries, body.timezone, question=body.message, previous=previous, outlook=bool(bilingual))
                if bilingual:
                    bilingual_supporters.club_notes(bilingual, context)
                now = fd.utc()
                if not redirected and re.fullmatch(r"(?:what (?:has )?changed since yesterday|what.s new today|cosa è cambiato da ieri|wat is er sinds gisteren veranderd)[?.! ]*", body.message, re.I):
                    lang = bilingual_supporters.language(body.message, bilingual["language"], {}) if bilingual else "en"
                    updates = daily_news.snapshot(db, body.club_id, now, lang)
                    if updates:
                        gaps = {"en":"No newly verified update in the past 24 hours.", "it":"Nessun aggiornamento verificato nelle ultime 24 ore.", "nl":"Geen nieuw geverifieerd bericht in de afgelopen 24 uur."}
                        preview_facts = updates["changes"] or [matchday.fact(gaps.get(lang, gaps["en"]))]
                        if updates["checked"]:
                            preview_facts = [*preview_facts, matchday.fact(updates["checked"])]
                if not redirected and preview_facts is None and not bilingual and body.club_id in daily_news.PILOTS:
                    preview_facts = daily_news.english_bulletin_answer(db, body.club_id, body.message, context)
                if not redirected and re.fullmatch(r"(?:what are (?:our|the) (?:odds|chances)(?: (?:for|in) (?:the |our )?next (?:match|game))?|forecast(?: for (?:our|the) next match)?|previsioni per la prossima partita|winstkansen voor de volgende wedstrijd)[?.! ]*", body.message, re.I):
                    forecast = match_forecast.issue(db, body.club_id, context, now)
                    if forecast:
                        lang = bilingual_supporters.language(body.message, bilingual["language"], {}) if bilingual else "en"
                        preview_facts = [matchday.fact(match_forecast.label(forecast, lang), forecast["fixture"]["ref"])]
                        context["forecast"] = forecast
                    else:
                        preview_facts = matchday.greeting(context)
                a = matchday.response(context, body.message, previous)
                if entry and re.search(r"legend|player|squad|hero|history|landmark", body.message, re.I):
                    a = imported_reply(entry, body.message)
            else:
                a = imported_reply(entry, body.message) if entry else respond(name, body.message, feeds, rows, links, conflicts, previous)
            db.execute("create table if not exists fan_turns(id integer primary key,thread text,question text,response text)")
            history = list(reversed(db.execute("select question,response from fan_turns where thread=? order by id desc limit ?", (thread, 30 if profile else 6)).fetchall()))
            revision = db.execute("select max(id) from fan_turns where thread=?", (thread,)).fetchone()[0]
            previous_discussion = {}
            if revision and any(c[1] == "receipt" for c in db.execute("pragma table_info(fan_turns)")):
                saved = db.execute("select receipt from fan_turns where id=?", (revision,)).fetchone()[0]
                previous_discussion = json.loads(saved).get("discussion", {}) if saved else {}
        # Never hold a project journal lock while waiting on an external service.
        display = entry["club"]["name"] if entry else name
        casual = None
        if pilot:
            display = pilot[1]["name"]
        if redirected:
            response = "I'm here to talk about our football. What would you like to know about the club?"
            if pilot and re.search("[א-ת]",body.message):
                response = "בואו נדבר על הכדורגל של המועדון שלנו."
            a = dict(response=response, facts=[matchday.fact(response)], opponent=previous,
                     mood=a["mood"], state_sources=a.get("state_sources", []), discussion=previous_discussion)
        elif preview_facts is not None:
            a = dict(response=" ".join(f["text"] for f in preview_facts), facts=preview_facts, mood="neutral", opponent=previous, discussion=previous_discussion)
        elif bilingual:
            a = bilingual_supporters.answer(bilingual, body.message, previous_discussion, context)
        elif pilot:
            if not body.research:
                casual = season_supporters.casual_answer(body.message, previous_discussion)
            a = casual or season_supporters.answer(pilot, body.message, previous_discussion)
            if profile and casual is None and not body.research and not a["facts"][0]["refs"]:
                story = library.answer(*pilot, body.message, previous_discussion)
                if story:
                    a = story
            if casual is None and not a["facts"][0]["refs"]:
                cache_key=(name,body.message.casefold(),previous_discussion.get("research_focus",""))
                with journal(workspace,project,True) as db:
                    db.execute("create table if not exists season_answers(club text, question text, focus text, answer text, primary key(club,question,focus))")
                    cached=db.execute("select answer from season_answers where club=? and question=? and focus=?",cache_key).fetchone()
                if cached:
                    a=json.loads(cached[0])
                elif body.research:
                    extra_refs = library.references(body.club_id) if profile else ()
                    found=season_supporters.researched_answer(pilot,body.message,previous_discussion,
                                                              fan_voice.credential(envfile), extra_refs)
                    if found:
                        with journal(workspace,project,True) as db:
                            db.execute("insert or ignore into season_answers values(?,?,?,?)",(*cache_key,json.dumps(found)))
                            a=json.loads(db.execute("select answer from season_answers where club=? and question=? and focus=?",cache_key).fetchone()[0])

        elif member and supporter_guard.CURRENT_MOOD.fullmatch(body.message.replace("’", "'")):
            state = supporter_guard.matchday_state(context)
            if state["source"]:
                fixture = matchday.fixture_claim(context["featured"])
                feeling = {"pleased": "I'm pleased with that.", "disappointed": "That one stings.",
                           "neutral": "I've got mixed feelings about the draw."}[state["mood"]]
                facts = [dict(text=feeling, refs=[], opinion=True), fixture]
            else:
                facts = [matchday.fact("I'm waiting for a confirmed result for us today.")]
            a = dict(response=" ".join(f["text"] for f in facts), facts=facts,
                     mood=state["mood"], discussion=previous_discussion, opponent=previous)
        elif member or entry:
            club = member[2] if member else entry["club"]
            display = canonical(club.get("short") or club["name"])
            premier = bool(member and member[0] == "PL")
            pick = fan_research.answer(body.message,club,[entry] if entry else [],previous_discussion,english_league=premier)
            if body.research and not pick:
                if not member:
                    raise HTTPException(422,"Select a verified season membership for research.")
                try:
                    bundle = fan_research.live(workspace,project,member,body.message,
                                               previous_discussion.get("research_focus",""),envfile,publish_research)
                except (ValueError, OSError) as exc:
                    raise HTTPException(503,"Research could not finish. Check the server's research package, club mapping and provider availability.") from exc
                with journal(workspace,project) as db:
                    scoped = [e for e in imported(db) if member_id(e) == body.club_id]
                    pick = fan_research.answer(body.message,club,scoped,previous_discussion,english_league=premier)
                if not pick:
                    reason = next((g["reason"] for g in bundle["gaps"]), "No published passage answers this question in this project.")
                    pick = dict(response=reason,facts=[matchday.fact(reason)],mood="neutral",opponent=None,
                                discussion=previous_discussion)
            if not pick and premier and club["id"] in (62,64):
                pick = supporter_archive.answer(display,body.message,rows,previous_discussion)
            if not pick:
                pick = supporter_history.reply(body.message, club, entries, previous_discussion)
            if not pick and previous_discussion.get("research_focus") and re.search(r"\b(they|them|that team|he|she)\b", body.message,re.I):
                reason = "I need another source for that detail about " + previous_discussion["research_focus"] + "."
                pick = dict(response=reason,facts=[matchday.fact(reason)],mood="neutral",opponent=None,discussion=previous_discussion)
            if member and pick is None:
                pick = matchday.player_opinion(body.message, history, body.club_id, member[2]["short"], LIBRARY["legends"],
                                              entry["claims"] if entry else ())
            if (not pick and premier and fan_research.retrieval_mode() in {"fields","raw"}
                    and re.search(r"\b(?:founded|founder|formation|nicknam\w*|history|historical|"
                                  r"used to|originally|first ever|legendary|century|(?:18|19)\d\d)\b", body.message, re.I)):
                text = "I need another source for that detail about our history."
                pick = dict(response=text, facts=[matchday.fact(text)], mood="neutral", opponent=None,
                            discussion={}, evidence=dict(outcome="missing", unresolved=body.message, passages=[]))
            if pick:
                a = pick
        if profile:
            continuity = {k: v for k, v in previous_discussion.items() if k.startswith("library_")}
            a["discussion"] = dict(continuity, **a.get("discussion", {}))
        state_refs = a.pop("state_sources", [])
        if member and not bilingual:
            state = supporter_guard.matchday_state(context)
            a["mood"] = state["mood"]
            state_refs = [state["source"]] if state["source"] else []
        elif not state_refs:
            a["mood"] = "neutral"
        a["persona"] = dict(club_id=name, mood=a["mood"], sources=state_refs,
                            decision="redirected" if redirected else "answered")
        if bilingual:
            a["persona"]["inputs"] = a.pop("inputs", [])
        if member and not bilingual and state_refs:
            a["persona"]["match_time"] = context["featured"]["kickoff"]
            a["persona"]["observed_at"] = context["observations"]["matches"]["checked"]
        voice = grounded_voice.configured(project) if member and member[0]=="PL" else None
        if redirected or preview_facts is not None:
            a["mode"] = "offline"
        elif pilot:
            unmatched = a.pop("unmatched", False)
            memory = supporter_library.memory(body.message, history) if profile else []
            if casual is not None or (unmatched and not body.research):
                a = fan_voice.converse(
                    fan_voice.credential(envfile), display, body.message, history, a,
                    social=casual is not None, profile=profile, memory=memory,
                )
            elif any(f["refs"] for f in a["facts"]):
                a = fan_voice.render(
                    fan_voice.credential(envfile), display, profile or LIBRARY["profiles"].get(display, {}),
                    body.message, history[-6:], a, call=fan_voice.generate, keep_facts=True, memory=memory,
                    answer_language="he" if re.search("[א-ת]", body.message + a["response"]) else "en",
                )
            else:
                a.update(mode="offline", persona=dict(a["persona"], voice_status="protected_gap"))
        elif bilingual:
            if os.getenv("FOOTBALL_BILINGUAL_LUNA") == "1":
                a = fan_voice.render(
                    fan_voice.credential(envfile), display, LIBRARY["profiles"].get(display, {}),
                    body.message, history, a, keep_facts=True,
                )
            else:
                a["mode"] = "offline"
        elif voice:
            researched = any(ref in fan_research.EVIDENCE for fact in a["facts"] for ref in fact["refs"])
            social = bool(not researched and history and supporter_archive.SOCIAL.fullmatch(body.message))
            archived = None if researched or social or body.research else supporter_archive.answer(display,body.message,rows,previous_discussion)
            if archived:
                a.update(response=archived["response"],facts=archived["facts"],discussion=archived["discussion"],opponent=archived["opponent"])
            elif social:
                a.update(discussion=previous_discussion,opponent=previous)
            model,call = voice
            if voice_slot.unresolved(a) and not social:
                a.update(mode="offline", persona=dict(a["persona"], voice_provider=model, voice_status="protected_gap"))
            elif model != fan_voice.MODEL and a.get("evidence") and fan_research.retrieval_mode() in {"fields","raw"}:
                a = voice_slot.render(model,call,None,display,body.message,a,history,social=social)
            else:
                a = grounded_voice.render(model,call,fan_voice.credential(envfile) if model==fan_voice.MODEL else None,
                                          display,body.message,history,a,social=social)
        elif voice_slot.unresolved(a):
            a.update(mode="offline", persona=dict(a["persona"], voice_status="protected_gap"))
        else:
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
            supporter_history.preserve_sources(db, [*refs, *state_refs], a.pop("bulletin_source", None))
            sources = [dict(ref=k, url=f"/api/projects/{project}/source/{k}") for k in refs]
            receipt = json.dumps(dict(mode=a["mode"], facts=a["facts"], sources=sources, opponent=a["opponent"],
                                      discussion=a.get("discussion", {}), persona=a["persona"], evidence=a.get("evidence"),
                                      context=context))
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
