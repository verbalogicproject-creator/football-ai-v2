"""Season membership, shared provider observations and cited matchday context."""

import gzip
import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import football_data as fd
from .pack_store import journal

with gzip.open(Path(__file__).parent / "packs/football/matchday.json.gz", "rt") as file:
    PROGRAMME = json.load(file)
with gzip.open(
    Path(__file__).parent / "packs/football/supporter-squads.json.gz", "rt"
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

    def __init__(self, workspace, envfile, fetch):
        self.workspace, self.envfile, self.fetch = workspace, envfile, fetch
        self.cache = {}
        self.locks = {code: threading.Lock() for code in PROGRAMME}

    def prepare(self, project, code):
        group = PROGRAMME[code]
        with self.locks[code]:
            for kind, baseline in group["feeds"].items():
                key = f"matchday-{code}-{group['year']}-{kind}"
                with journal(self.workspace, project, True) as db:
                    fd.initialize(db)
                    state = fd.status(db).get(key)
                    if not state or not state["checked"]:
                        fd.store(db, key, baseline["data"], baseline["checked"])
                        state = dict(checked=baseline["checked"])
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


def match_context(
    db, member, entries, timezone, now=None, *, question="", previous=None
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
    named = [
        c
        for c in group["clubs"]
        if c["id"] != team_id
        and any(
            re.search(r"\b" + re.escape(alias) + r"\b", question, re.I)
            for alias in (c["name"], c["short"])
        )
    ]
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
    return dict(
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
        observations={
            kind: dict(
                checked=f["checked"],
                error=f["error"],
                stale=now - instant(f["checked"]) > timedelta(seconds=TTL),
            )
            for kind, f in feeds.items()
        },
    )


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
