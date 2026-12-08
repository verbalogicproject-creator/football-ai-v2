"""Season membership, shared provider observations and cited matchday context."""

import gzip
import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import bilingual_intents, football_data as fd
from .pack_store import journal

with gzip.open(Path(__file__).parent / "packs/football/matchday.json.gz", "rt", encoding="utf-8") as file:
    PROGRAMME = json.load(file)
with gzip.open(
    Path(__file__).parent / "packs/football/supporter-squads.json.gz", "rt", encoding="utf-8"
) as file:
    SQUAD_ROWS = json.load(file)


def player_opinion(question, history, club_id, club, legends, season_claims=()):
    ranking = r"\b(best|greatest|favo[u]?rite|top|goat)\b"
    player = r"\b(player|players|footballer|footballers|goat)\b"
    topic = question.lower()
    if history and re.search(
        r"your (opinion|pick)|personally|who would you (pick|choose)", topic
    ):
        topic = history[-1][0].lower() + " " + topic
    current = re.search(r"current|right now|this season|today|at the moment", topic)
    ranked = re.search(ranking, topic) and (re.search(player, topic) or (current and "who" in topic))
    roster = re.search(r"our (?:current |season )?(?:players|squad)|who plays for us|who is in (?:the|our) squad", topic)
    if not ranked and not roster:
        return None
    if re.search(
        r"world|overall|all of football|premier league|serie a|across the league", topic
    ):
        return None
    for group in PROGRAMME.values():
        for team in group["clubs"]:
            if team["short"] != club and re.search(
                r"\b" + re.escape(team["short"]) + r"\b", topic, re.I
            ):
                return None
    options = [(x["name"], f"legends-{x['id']}") for x in legends if x["club"] == club]
    current = current or roster
    seasonal = [(c["value"], c["ref"]) for c in season_claims if c["predicate"] == "squad_member"]
    if not options and not current and re.search(r"\bever\b|all.time|\bgoat\b", topic):
        gap = fact(f"I need a documented contribution to pick an all-time {club} player.")
        return dict(response=gap["text"], facts=[gap], mood="neutral", opponent=None)
    if not options or current:
        options = seasonal or [
            (row["player"]["name"], ref)
            for ref, row in SQUAD_ROWS.items()
            if ref.startswith("supporter-" + club_id + "-")
        ]
    if not options:
        return None
    if roster and not ranked:
        facts = [fact(name + ("." if i == len(options) - 1 else ","), ref)
                 for i, (name, ref) in enumerate(options)]
        return dict(response=" ".join(f["text"] for f in facts), facts=facts, mood="neutral", opponent=None)
    name, ref = options[0]
    choice = fact(f"My {club} pick is {name}.", ref)
    result = dict(response=choice["text"], facts=[choice], mood="neutral", opponent=None)
    if current:
        result["discussion"] = dict(topic="player", player=dict(label=name, id=ref))
    return result


SOURCES = {
    c["ref"]: c
    for group in PROGRAMME.values()
    for club in group["clubs"]
    for c in club["claims"]
}
ROSTER_SOURCES = {
    f"roster-{code}-{group['year']}-{c['id']}-{group['roster_checked'][:10]}": dict(
        original=c["provider_fields"],
        fetched=group["roster_checked"],
        url=f"https://api.football-data.org/v4/competitions/{code}/teams?season={group['year']}",
    )
    for code, group in PROGRAMME.items()
    for c in group["clubs"]
}
TTL = 15 * 60


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def membership(club_id):
    for code, group in PROGRAMME.items():
        for club in group["clubs"]:
            if club_id == f"{code}-{group['year']}-{club['id']}":
                return code, group, club
    return None


def roster():
    return [
        dict(
            code=code,
            name=g["competition"],
            season=g["year"],
            clubs=[
                dict(
                    id=f"{code}-{g['year']}-{c['id']}",
                    **{
                        k: c[k]
                        for k in ("name", "short", "initials", "colors", "crest")
                    },
                )
                for c in g["clubs"]
            ],
        )
        for code, g in PROGRAMME.items()
    ]


class Snapshots:
    """Share network checks across visitors. Journal immutable rows inside each project."""

    def __init__(self, workspace, envfile, fetch, groups=None):
        self.workspace, self.envfile, self.fetch = workspace, envfile, fetch
        self.cache = {}
        self.groups = PROGRAMME if groups is None else groups
        self.locks = {code: threading.Lock() for code in self.groups}

    def prepare(self, project, code, *, refresh=True):
        group = self.groups[code]
        with self.locks[code]:
            for kind, baseline in group["feeds"].items():
                key = f"matchday-{code}-{group['year']}-{kind}"
                with journal(self.workspace, project, True) as db:
                    fd.initialize(db)
                    state = fd.status(db).get(key)
                    if not state or not state["checked"] or instant(baseline["checked"]) > instant(state["checked"]):
                        fd.store(db, key, baseline["data"], baseline["checked"])
                        state = dict(checked=baseline["checked"])
                if not refresh:
                    continue
                if (
                    instant(fd.utc()) - instant(state["checked"])
                ).total_seconds() < TTL:
                    continue
                cached = self.cache.get(key)
                if not cached or cached[0] <= time.monotonic():
                    try:
                        data = self.fetch(
                            f"competitions/{code}/{kind}?season={group['year']}",
                            self.envfile,
                        )
                        season, _ = fd.unpack(key, data)
                        if season["id"] != group["season"]:
                            raise ValueError("Provider season differs from the roster.")
                        cached = (time.monotonic() + TTL, data, fd.utc(), None)
                    except (
                        ValueError,
                        OSError,
                        KeyError,
                        TypeError,
                        StopIteration,
                        IndexError,
                    ):
                        cached = (
                            time.monotonic() + 60,
                            None,
                            None,
                            "Refresh unavailable",
                        )
                    self.cache[key] = cached
                _, data, checked, error = cached
                with journal(self.workspace, project, True) as db:
                    if error:
                        fd.failed(db, key, error)
                    elif checked >= state["checked"]:
                        fd.store(db, key, data, checked)


def fact(text, ref=None):
    return dict(text=text, refs=[ref] if ref else [])


def mentioned_serie_a_ids(group, text):
    """Resolve longest whole team names and unique aliases in this season's roster."""
    label_ids = {}
    for team in group["clubs"]:
        # A provider short name can end with a suffix or founding year.
        short = re.sub(r"(?:\s+(?:F\.?C\.?|(?:18|19|20)\d{2}))+$", "", team["short"], flags=re.I)
        for alias in (team["name"], team["short"], short, *group.get("fixture_aliases", {}).get(team["id"], ())):
            if alias:
                label_ids.setdefault(alias.casefold(), set()).add(team["id"])
    if not label_ids:
        return set()
    # The city in “Inter Milan” belongs to this name. It is not a second team.
    pattern = r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(label_ids, key=len, reverse=True))) + r")(?!\w)"
    matched = (label_ids[name] for name in re.findall(pattern, text.casefold()))
    return {next(iter(ids)) for ids in matched if len(ids) == 1}


def match_context(
    db, member, entries, timezone, now=None, *, question="", previous=None, outlook=False,
    include_fixtures=False
):
    code, group, club = member
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Unknown visitor time zone") from None
    now = instant(now or fd.utc()).astimezone(zone)
    feeds = {}
    for kind in ("matches", "standings"):
        key = f"matchday-{code}-{group['year']}-{kind}"
        version, raw, checked, error = db.execute(
            "select v.id,v.data,s.checked,s.error from feed_state s join feed_versions v on v.id=s.version where s.resource=?",
            (key,),
        ).fetchone()
        _, rows = fd.unpack(key, json.loads(raw))
        feeds[kind] = dict(rows=rows, version=version, checked=checked, error=error)
    matches, table = feeds["matches"], feeds["standings"]
    team_id = club["id"]
    games = sorted(
        (
            r
            for r in matches["rows"].values()
            if team_id in (r["homeTeam"]["id"], r["awayTeam"]["id"])
        ),
        key=lambda m: m["utcDate"],
    )

    def row(m):
        if m is None:
            return None
        home, away = m["homeTeam"], m["awayTeam"]
        kickoff = instant(m["utcDate"]).astimezone(zone)
        state = m["status"]
        if state == "FINISHED":
            state = "Full time"
        elif state in ("TIMED", "SCHEDULED", "IN_PLAY", "PAUSED", "LIVE"):
            state = "Result pending" if kickoff <= now else "Pre-match"
        else:
            state = state.replace("_", " ").title()
        return dict(
            id=m["id"], home_id=home["id"], away_id=away["id"],
            home=fd.club_name(home),
            away=fd.club_name(away),
            opponent=fd.club_name(away if home["id"] == team_id else home),
            at_home=home["id"] == team_id,
            kickoff=m["utcDate"],
            local_date=str(kickoff.date()),
            local_time=kickoff.strftime("%H:%M %Z"),
            venue=m.get("venue"),
            state=state,
            score=m["score"]["fullTime"] if state == "Full time" else None,
            ref=fd.ref(matches, m["id"]),
        )

    fixtures = [row(m) for m in games]
    today = [m for m in fixtures if m["local_date"] == str(now.date())]
    last = next(
        (
            m
            for m in reversed(fixtures)
            if m["state"] == "Full time" and instant(m["kickoff"]) <= now
        ),
        None,
    )
    next_match = next(
        (
            m
            for m in fixtures
            if instant(m["kickoff"]) > now
            and m["state"] in ("Pre-match", "Postponed", "Result pending")
        ),
        None,
    )
    pending = next(
        (
            m
            for m in reversed(fixtures)
            if m["state"] == "Result pending"
            and (not last or m["kickoff"] > last["kickoff"])
        ),
        None,
    )
    featured = next(iter(today), None) or pending or next_match or last
    # Resolve an explicitly named opponent or a follow-up inside this season.
    if code == "SA":
        ids = mentioned_serie_a_ids(group, question)
        named = [team for team in group["clubs"] if team["id"] != team_id and team["id"] in ids]
    else:
        named = [team for team in group["clubs"] if team["id"] != team_id and any(
            re.search(r"\b" + re.escape(label) + r"\b", question, re.I)
            for label in (team["short"], team["name"]) if label
        )]
    opponent = named[0]["short"] if len(named) == 1 else None
    if not opponent and re.search(
        r"\b(draw|them|they|still|a point|that match)\b", question, re.I
    ):
        opponent = previous
    pairing = [m for m in fixtures if m["opponent"] == opponent]
    previous_pair = next(
        (m for m in reversed(pairing) if m["state"] == "Full time"), None
    )
    upcoming_pair = next((m for m in pairing if instant(m["kickoff"]) >= now), None)
    discussed = (
        previous_pair
        if re.search(r"\blast\b|who won", question, re.I)
        else upcoming_pair or previous_pair
    )
    if not opponent and re.search(r"\blast\b|full.time|who won", question, re.I):
        discussed = last
    if not opponent and "next" in question.casefold():
        discussed = next_match
    standing = table["rows"].get(team_id)
    position = (
        fact(
            f"We’re in position {standing['position']} on {standing['points']} points.",
            fd.ref(table, team_id),
        )
        if standing
        else None
    )
    entry = next(
        (
            e
            for e in entries
            if e["competition"]["code"] == code
            and e["season"]["year"] == group["year"]
            and e["club"]["id"] == team_id
        ),
        None,
    )
    claims = entry["claims"] if entry else club["claims"]
    rivalries = [
        fact(c["text"], c["ref"])
        for c in claims
        if c["predicate"] in ("rival", "rival_of")
    ]
    if not rivalries and code == "SA" and not entry:
        for other in group["clubs"]:
            for c in other["claims"]:
                if (
                    c["predicate"] == "rival"
                    and (c.get("related") or {}).get("provider_id") == team_id
                ):
                    rivalries.append(fact(c["text"], c["ref"]))
    from .fan import LIBRARY, canonical

    if code == "PL":
        for r in LIBRARY["rivals"]:
            if canonical(club["short"]) in [canonical(n) for n in r["teams"]]:
                rivalries.append(
                    fact(f"The {r['name']} means more to us.", f"derby-{r['id']}")
                )
    focus = discussed or featured
    if focus:
        rivalries.sort(
            key=lambda claim: (
                focus["opponent"].casefold() not in claim["text"].casefold()
            )
        )
    roster_ref = (
        f"roster-{code}-{group['year']}-{team_id}-{group['roster_checked'][:10]}"
    )
    ground = next(
        (fact(c["text"], c["ref"]) for c in claims if c["predicate"] == "stadium"), None
    )
    if not ground and club.get("venue"):
        ground = fact(f"Our listed home ground is {club['venue']}.", roster_ref)
    context = dict(
        club=club["name"],
        short=club["short"],
        competition=group["competition"],
        season=group["year"],
        featured=featured,
        discussed=discussed,
        next=next_match,
        last=last,
        today=bool(today),
        timezone=timezone,
        standing=position,
        rivalries=rivalries,
        ground=ground,
        as_of=now.isoformat(),
        played_since=[
            game["utcDate"] for game in games
            if game["status"] in {"IN_PLAY", "PAUSED", "LIVE", "FINISHED"}
            and instant(game["utcDate"]) <= now
        ],
        observations={
            kind: dict(
                checked=f["checked"],
                error=f["error"],
                stale=now - instant(f["checked"]) > timedelta(seconds=TTL),
            )
            for kind, f in feeds.items()
        },
    )
    if include_fixtures:
        context["fixtures"] = fixtures
        context["team_id"] = team_id
    if outlook:
        if code == "SA" and len(named) > 1:
            context["ambiguous_pair"] = True
        if named:
            context["named_opponent"] = opponent
            context["named_result"] = previous_pair
        context["completed"] = [
            m for m in fixtures if m["state"] == "Full time" and instant(m["kickoff"]) <= now
        ][-5:]
        context["last_opponent_id"] = next(
            (game["awayTeam" if game["homeTeam"]["id"] == team_id else "homeTeam"]["id"]
             for game in reversed(games) if last and fd.ref(matches, game["id"]) == last["ref"]), None)
        if standing:
            context["table_row"] = {k: standing[k] for k in ("position", "points", "playedGames", "won", "draw", "lost", "goalDifference") if k in standing}
            neighbor_position = 2 if standing["position"] == 1 else standing["position"] - 1
            target = next((row for row in table["rows"].values()
                           if row["position"] == neighbor_position), None)
            if target:
                context["table_row"]["neighbor"] = dict(
                    points=target["points"], name=fd.club_name(target["team"]),
                    ref=fd.ref(table, target["team"]["id"]))
        day = bilingual_intents.observation_day(question, group["year"] if code == "SA" else None)
        # A result played on a date is a durable event. A later feed can verify it.
        # As-of questions still use only observations available by their cutoff below.
        query = question.casefold()
        direct_score = (
            code == "SA" and (bilingual_intents.italian_score_request(query)
                              or bilingual_intents.english_score_request(query)
                              or bilingual_intents.mentions(query, r"chi segn\w*|marcator\w*"))
            or code == "DED" and bilingual_intents.mentions(query, r"eindstand|uitslag|final score|full time")
        )
        if (direct_score and day and group["year"] <= day.year <= group["year"] + 1
                and not bilingual_intents.mentions(query, r"as of|through|by|standings|latest|most recent|alla data|fino|al momento|classifica|ultim\w*|più recent\w*|piu recent\w*|tot en met|laatste|ranglijst|coppa|derby|beker|champions|uefa")):
            played = [
                game for game in fixtures
                if game["local_date"] == str(day) and game["state"] == "Full time"
                and instant(game["kickoff"]) <= now
                and (not named or len(named) == 1 and game["opponent"] == opponent)
            ]
            context["dated_result"] = played[0] if len(played) == 1 else None
        if day and day <= now.date() and group["year"] <= day.year <= group["year"] + 1:
            cutoff = min(now, datetime.combine(day, datetime.max.time(), zone))
            kind = bilingual_intents.fixture_and_table(question.casefold())
            if not kind and bilingual_intents.result_request(question.casefold()):
                kind = "last"
            if kind in ("table", "last"):
                resource = f"matchday-{code}-{group['year']}-" + ("standings" if kind == "table" else "matches")
                snapshot = db.execute(
                    "select id,data,fetched from feed_versions where resource=? and julianday(fetched)<=julianday(?) "
                    "order by julianday(fetched) desc,id desc limit 1", (resource, cutoff.isoformat())
                ).fetchone()
                requested = context["dated_observation"] = dict(day=str(day), kind=kind)
                if snapshot:
                    version, raw, checked = snapshot
                    _, records = fd.unpack(resource, json.loads(raw))
                    requested["checked"] = checked
                    if kind == "table" and team_id in records:
                        standing_row = records[team_id]
                        requested["table"] = dict(standing_row)
                        requested["ref"] = fd.ref(dict(version=version), team_id)
                    elif kind == "last":
                        eligible = [game for game in records.values() if game["status"] == "FINISHED"
                                    and instant(game["utcDate"]) <= cutoff and team_id in (game["homeTeam"]["id"], game["awayTeam"]["id"])]
                        if named:
                            opponent_ids = {c["id"] for c in named}
                            eligible = [g for g in eligible if opponent_ids & {g["homeTeam"]["id"], g["awayTeam"]["id"]}]
                        relative = bilingual_intents.fixture_and_table(question.casefold()) == "last" or bilingual_intents.mentions(
                            question.casefold(), r"as of|by|through|fino|alla data|hasta|a fecha|tot en met|per"
                        )
                        if not relative:
                            eligible = [g for g in eligible if instant(g["utcDate"]).astimezone(zone).date() == day]
                        if eligible:
                            game = max(eligible, key=lambda g: (g["utcDate"], g["id"]))
                            requested["game"] = dict(row(game), ref=fd.ref(dict(version=version), game["id"]))
    return context



def fixture_claim(m):
    pairing = f"{m['home']} v {m['away']}"
    if m["score"] is not None:
        return fact(
            f"Full time: {m['home']} {m['score']['home']}–{m['score']['away']} {m['away']}.",
            m["ref"],
        )
    when = f"{m['local_date']} at {m['local_time']}"
    extra = (" at " + m["venue"]) if m["venue"] else ""
    if m["state"] == "Pre-match":
        return fact(
            f"We play {m['opponent']} {'at home' if m['at_home'] else 'away'} on {when}{extra}.",
            m["ref"],
        )
    return fact(f"{pairing} · {m['state']} ({when}).", m["ref"])


def greeting(context):
    m = context["featured"]
    if not m:
        return [fact("I’m waiting on our next fixture. Want to talk about the club?")]
    if m["score"]:
        margin = (m["score"]["home"] - m["score"]["away"]) * (1 if m["at_home"] else -1)
        reaction = (
            "I could get used to that feeling."
            if margin > 0
            else (
                "That one stings."
                if margin < 0
                else "I’ll be turning that draw over for a while."
            )
        )
    elif m["state"] == "Pre-match":
        reaction = (
            "I want all three points at home."
            if m["at_home"]
            else "I’d take a point on the road. Would you?"
        )
    elif m["state"] == "Result pending":
        reaction = "I’m still waiting for the confirmed result."
    else:
        reaction = "The fixture notice has my attention."
    return [fact(reaction), fixture_claim(m)]


def response(context, question, prior_opponent=None):
    q = question.casefold()
    m = context.get("discussed") or context["featured"]
    if not context.get("discussed") and re.search(r"\blast\b|full.time|who won", q):
        m = context["last"]
    elif not context.get("discussed") and "next" in q:
        m = context["next"]
    facts = []
    if re.search(r"today|tonight", q) and not context["today"]:
        facts.append(
            fact("There’s no game on our saved schedule today in your time zone.")
        )
    draw = bool(re.search(r"\bdraw\b|a point\b", q))
    if draw and prior_opponent and not context.get("discussed"):
        m = next(
            (
                g
                for g in (m, context["next"], context["last"])
                if g and g["opponent"] == prior_opponent
            ),
            None,
        )
    opponent = m["opponent"] if m else prior_opponent
    if draw and opponent:
        opinion = "I’d take a point" if m and not m["at_home"] else "I want the win"
        facts.append(dict(fact(f"Against {opponent}? {opinion}."), opinion=True))
    rivalry = re.search(r"derby|rival", q)
    standing = re.search(r"position|standings|table", q)
    if rivalry:
        rivals = context["rivalries"]
        if context.get("discussed"):
            name = context["discussed"]["opponent"]
            relevant = [r for r in rivals if name.casefold() in r["text"].casefold()]
            if relevant:
                rivals = relevant
        facts.extend(rivals[:3] or [fact("I need a saved rivalry passage for that.")])
    if standing:
        facts.append(
            context["standing"] or fact("I need a standings row for our season.")
        )
    if re.search(r"stadium|venue|ground", q) and context["ground"]:
        facts.append(context["ground"])
    if m and (not facts or not (rivalry or standing)):
        facts.append(fixture_claim(m))
    if not facts:
        facts.append(fact("I need a confirmed fixture for that."))
    return dict(
        response=" ".join(f["text"] for f in facts),
        facts=facts,
        mood="unknown",
        opponent=opponent,
    )
