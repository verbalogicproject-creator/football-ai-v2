"""Manual football-data.org v4 reads and versioned project snapshots."""

from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
import re
import threading
import time
import unicodedata
from collections import deque

RESOURCES = {
    "matches": "competitions/PL/matches",
    "standings": "competitions/PL/standings",
    "scorers": "competitions/PL/scorers?limit=100",
}
_requests = deque()
_lock = threading.Lock()
_retry_at = 0.0


def utc():
    return (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )


def token(envfile):
    key = os.environ.get("FOOTBALL_DATA_API")
    if not key and envfile.is_file():
        for line in envfile.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "FOOTBALL_DATA_API":
                key = value.strip().strip("'\x22")
                break
    if not key:
        raise ValueError("Configure FOOTBALL_DATA_API on the local server.")
    return key


def fetch(path, envfile):
    global _retry_at
    key = token(envfile)
    with _lock:
        now = time.monotonic()
        while _requests and _requests[0] <= now - 60:
            _requests.popleft()
        if now < _retry_at or len(_requests) >= 10:
            raise ValueError("Request limit reached. Try again after one minute.")
        _requests.append(now)
    conn = http.client.HTTPSConnection("api.football-data.org", timeout=12)
    try:
        headers = {"X-Auth-Token": key}
        if path.startswith("matches/"):
            headers.update(
                {
                    f"X-Unfold-{name}": "true"
                    for name in ("Goals", "Bookings", "Subs", "Lineups")
                }
            )
        conn.request("GET", "/v4/" + path, headers=headers)
        response = conn.getresponse()
        if response.status == 429:
            with _lock:
                delay = response.getheader("Retry-After", "60")
                _retry_at = time.monotonic() + (int(delay) if delay.isdigit() else 60)
        if response.status != 200:
            raise ValueError(f"football-data.org returned HTTP {response.status}.")
        payload = response.read()
        if key.encode() in payload:
            raise ValueError("Unexpected provider response.")
        return json.loads(payload)
    except (OSError, http.client.HTTPException, json.JSONDecodeError):
        raise ValueError("Could not read the football-data.org response.") from None
    finally:
        conn.close()


def initialize(db):
    db.execute(
        "create table if not exists feed_reviews(match_id integer, local_ref text, decision text, primary key(match_id,local_ref))"
    )
    db.execute(
        "create table if not exists feed_versions(id integer primary key, resource text, digest text, data text, fetched text, unique(resource,digest))"
    )
    db.execute(
        "create table if not exists feed_state(resource text primary key, version integer, checked text, error text)"
    )


def unpack(resource, data):
    scoped = re.fullmatch(r"matchday-(PL|SA|PD|DED)-(\d{4})-(matches|standings)", resource)
    if scoped:
        resource = scoped[3]
    if data["competition"]["code"] != (scoped[1] if scoped else "PL"):
        raise ValueError("Unexpected competition")
    if resource.startswith("detail-"):
        if int(resource.split("-")[1]) != data["id"]:
            raise ValueError("Wrong match")
        records = [data]
    elif resource == "standings":
        records = next(
            group["table"] for group in data["standings"] if group["type"] == "TOTAL"
        )
    else:
        records = data[resource]
    season = data.get("season") or (
        records[0]["season"] if resource == "matches" and records else {}
    )
    if scoped and season.get("startDate", "")[:4] != scoped[2]:
        raise ValueError("Unexpected matchday season")
    if not season.get("id"):
        raise ValueError("Missing season")
    if not isinstance(records, list):
        raise ValueError("Invalid record list")
    indexed = {}
    for row in records:
        if resource == "standings":
            identity = row["team"]["id"]
            int(row["position"])
            int(row["points"])
        elif resource == "scorers":
            identity = row["player"]["id"]
            int(row["goals"])
            str(row["player"]["name"])
            int(row["team"]["id"])
        else:
            identity = row["id"]
            datetime.fromisoformat(row["utcDate"].replace("Z", "+00:00"))
            for side in ("homeTeam", "awayTeam"):
                int(row[side]["id"])
                str(row[side]["name"])
            if row["season"]["id"] != season["id"]:
                raise ValueError("Mixed seasons")
            if row["status"] == "FINISHED":
                for side in ("home", "away"):
                    int(row["score"]["fullTime"][side])
        if identity in indexed:
            raise ValueError("Ambiguous provider record")
        indexed[identity] = row
    return season, indexed


def store(db, resource, data, checked):
    unpack(resource, data)
    content = json.dumps(data, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(content.encode()).hexdigest()
    db.execute(
        "insert or ignore into feed_versions(resource,digest,data,fetched) values(?,?,?,?)",
        (resource, digest, content, checked),
    )
    version = db.execute(
        "select id from feed_versions where resource=? and digest=?", (resource, digest)
    ).fetchone()[0]
    db.execute(
        "insert or replace into feed_state values(?,?,?,null)",
        (resource, version, checked),
    )


def failed(db, resource, error):
    db.execute(
        "insert into feed_state(resource,error) values(?,?) on conflict(resource) do update set error=excluded.error",
        (resource, error),
    )


def status(db):
    return {
        r: dict(checked=t, error=e)
        for r, t, e in db.execute("select resource,checked,error from feed_state")
    }


def current(db):
    result = {}
    for name, v, checked, raw in db.execute(
        "select s.resource,v.id,s.checked,v.data from feed_state s join feed_versions v on v.id=s.version where s.resource not like 'matchday-%'"
    ):
        season, rows = unpack(name, json.loads(raw))
        result[name] = dict(version=v, checked=checked, season=season, rows=rows)
    return result


def ref(feed, identity):
    return f"fd-{feed['version']}-{identity}"


def evidence(db, key):
    match = re.fullmatch(r"fd-(\d+)-(\d+)(?:-goal-(\d+))?", key)
    if not match:
        return None
    version, identity = map(int, match.groups()[:2])
    entry = db.execute(
        "select resource,data,fetched from feed_versions where id=?", (version,)
    ).fetchone()
    if not entry:
        return None
    name, raw, fetched = entry
    season, rows = unpack(name, json.loads(raw))
    if identity not in rows:
        return None
    row = rows[identity]
    event = match[3]
    if event is not None:
        goals = row.get("goals") or []
        if not name.startswith("detail-") or int(event) >= len(goals):
            return None
        row = goals[int(event)]
    return dict(
        ref=key,
        table="football-data.org / " + name + (" / goal event" if event else ""),
        provider=True,
        fetched=fetched,
        season=season.get("startDate"),
        original=row,
        matchId=identity if name == "matches" or name.startswith("detail-") or name.endswith("-matches") else None,
        effective=row,
        corrections=[],
    )


def club_name(team):
    return team.get("shortName") or team["name"]


def aliases(team):
    return {
        v.casefold()
        for v in (team.get("shortName"), team.get("name"), team.get("tla"))
        if v
    }


def fixture(row):
    scores = row["score"]["fullTime"]
    if row["status"] in {"TIMED", "SCHEDULED", "POSTPONED", "CANCELLED"}:
        scores = {"home": None, "away": None}
    return dict(
        home_team=club_name(row["homeTeam"]),
        away_team=club_name(row["awayTeam"]),
        match_date=row["utcDate"][:10],
        ft_home=scores["home"],
        ft_away=scores["away"],
        status=row["status"],
        division="E0",
    )


def reconcile(rows, feeds, reviews=None):
    """Return graph/query rows, local links and unresolved overlaps."""
    result = dict(rows)
    links = {}
    conflicts = []
    matches = feeds.get("matches")
    if not matches:
        return result, links, conflicts
    by_date = {}
    for key, r in rows.items():
        by_date.setdefault(r["match_date"], []).append((key, r))
    for mid, m in matches["rows"].items():
        r = fixture(m)
        key = ref(matches, mid)
        overlap = [
            (k, v)
            for k, v in by_date.get(r["match_date"], [])
            if v["home_team"].casefold() in aliases(m["homeTeam"])
            and v["away_team"].casefold() in aliases(m["awayTeam"])
        ]
        overlap = [
            (k, v) for k, v in overlap if (reviews or {}).get((mid, k)) != "distinct"
        ]
        if overlap:
            k, v = overlap[0]
            if len(overlap) == 1 and (
                (reviews or {}).get((mid, k)) == "same"
                or (
                    v.get("division") == "E0"
                    and v.get("match_time")
                    and m["utcDate"][11:16] == v["match_time"][:5]
                )
            ):
                links[mid] = k
            else:
                conflicts.append(dict(local=k, provider=key, matchId=mid))
            continue
        result[key] = r
    return result, links, conflicts


def query(question, feeds, rows, links, conflicts, previous=None):
    """Resolve supported club/player questions against the saved resource versions."""
    from . import briefing

    q = (
        unicodedata.normalize("NFKC", question)
        .casefold()
        .replace("’", "'")
        .replace("–", "-")
    )
    q = " ".join(q.split()).strip(" ?.!")
    matches = feeds.get("matches", {})
    table = feeds.get("standings", {})
    scorers = feeds.get("scorers", {})
    clubs = {}
    teams = {}
    for m in matches.get("rows", {}).values():
        for side in ("homeTeam", "awayTeam"):
            team = m[side]
            teams[team["id"]] = team
            for alias in aliases(team):
                clubs.setdefault(alias, set()).add(team["id"])
    ids = []
    ambiguous = False

    def resolve(match):
        nonlocal ambiguous
        candidates = clubs[match[0]]
        ambiguous |= len(candidates) != 1
        ids.extend(sorted(candidates))
        return "@club"

    if clubs:
        names = "|".join(re.escape(a) for a in sorted(clubs, key=len, reverse=True))
        q = re.sub(r"(?<!\w)(?:" + names + r")(?!\w)", resolve, q)

    def response(text, refs=(), ok=False):
        return dict(
            status="answered" if ok else "insufficient_evidence",
            text=text,
            refs=list(dict.fromkeys(refs)),
        )

    def same_season(a, b):
        return a and b and a["season"]["id"] == b["season"]["id"]

    refs = []

    def cite(feed, mid):
        refs.append(ref(feed, mid))
        if feed is matches and mid in links:
            refs.append(links[mid])

    def effective(m):
        return rows[links[m["id"]]] if m["id"] in links else fixture(m)

    def matchline(m):
        r = effective(m)
        score = (
            f"{r['ft_home']}–{r['ft_away']}"
            if r["ft_home"] is not None and r["ft_away"] is not None
            else "v"
        )
        return f"{m['utcDate']} · {r['home_team']} {score} {r['away_team']} · {m['status']}"

    leader_query = re.fullmatch(
        r"(?:who (?:leads|tops) the (?:premier league )?(?:scoring table|scorer leaderboard)(?:,? and by how many goals)?|who is the (?:premier league )?(?:top|leading) scor[ea]r)",
        q,
    )
    goal_query = re.fullmatch(
        r"did the (?:premier )?league's (?:leading|top) scorer score in (?:their|his) club's last match",
        q,
    )
    if leader_query or goal_query:
        players = sorted(scorers.get("rows", {}).values(), key=lambda p: -p["goals"])
        if not players:
            return response("Sync the Premier League scorer leaderboard first.")
        leaders = [p for p in players if p["goals"] == players[0]["goals"]]
        for p in leaders:
            cite(scorers, p["player"]["id"])
        names = ", ".join(p["player"]["name"] for p in leaders)
        if leader_query:
            text = f"{names}: {players[0]['goals']} goals"
            if len(leaders) > 1:
                text += " · tied for first"
            elif len(players) > 1:
                challenger = players[1]
                cite(scorers, challenger["player"]["id"])
                text += f" · {players[0]['goals'] - challenger['goals']} ahead of {challenger['player']['name']}"
            else:
                text += " · runner-up unavailable"
            return response(
                text + " · leaderboard checked " + scorers["checked"], refs, True
            )
        if len(leaders) != 1:
            return response(
                "Joint leaders: "
                + names
                + ". A single leading scorer cannot be selected.",
                refs,
            )
        if not same_season(matches, scorers):
            return response("Matching season fixtures are missing.", refs)
        ids = [leaders[0]["team"]["id"]]
    latest = re.fullmatch(
        r"(?:what (?:was|is) @club's (?:latest|last) result|(?:latest|last) result for @club)",
        q,
    )
    live = re.fullmatch(
        r"(?:what is @club's (?:live|current) score|(?:live|current) score for @club)",
        q,
    )
    detail_query = re.fullmatch(
        r"(who started for|which substitutions did|which bookings did) @club (?:in|have in|make in|receive in) their last match",
        q,
    )
    if not any((latest, live, goal_query, detail_query)):
        intent = briefing.interpret(q, len(set(ids)), previous)
        if intent is None:
            return None
        if ambiguous:
            return briefing.clarify("Which club do you mean? Please use its full name.")
        return briefing.run(intent, ids, teams, feeds, rows, links, conflicts, previous)
    if len(set(ids)) != 1:
        return response("The club could not be uniquely identified.")
    blocked = {c["matchId"] for c in conflicts}
    relevant = [
        m
        for m in matches.get("rows", {}).values()
        if set(ids) <= {m["homeTeam"]["id"], m["awayTeam"]["id"]}
    ]
    if any(m["id"] in blocked for m in relevant):
        return response(
            "Review overlapping local and provider fixtures before using this club summary."
        )
    finished = sorted(
        (m for m in relevant if m["status"] == "FINISHED"),
        key=lambda m: m["utcDate"],
        reverse=True,
    )
    stamp = " · fixtures checked " + matches.get("checked", "")
    if live:
        options = [m for m in relevant if m["status"] in {"IN_PLAY", "PAUSED", "LIVE"}]
        if not options:
            return response("No matching fixture in the saved schedule." + stamp)
        m = options[0]
        cite(matches, m["id"])
        return response(matchline(m) + stamp, refs, True)
    if not finished:
        return response("No finished match in the synced season.", refs)
    m = finished[0]
    cite(matches, m["id"])
    if latest:
        return response(matchline(m) + stamp, refs, True)
    detail = feeds.get("detail-" + str(m["id"]))
    if not detail:
        return response(
            f"Fetch match details for {matchline(m)}. The leaderboard does not identify individual goals.",
            refs,
        )
    d = detail["rows"][m["id"]]
    cite(detail, m["id"])
    if (
        d["status"] != "FINISHED"
        or (effective(m)["ft_home"], effective(m)["ft_away"])
        != (m["score"]["fullTime"]["home"], m["score"]["fullTime"]["away"])
        or d["score"] != m["score"]
        or d["utcDate"] != m["utcDate"]
    ):
        return response(
            "Match details disagree with the saved fixture. Refresh both sources.", refs
        )
    if detail_query:
        side = next(
            side for side in ("homeTeam", "awayTeam") if d[side]["id"] == ids[0]
        )
        kind = detail_query[1]
        if kind == "who started for":
            players = d[side].get("lineup")
            if not players:
                return response("Starting lineup unavailable.", refs)
            return response(", ".join(p["name"] for p in players), refs, True)
        is_sub = kind == "which substitutions did"
        field = "substitutions" if is_sub else "bookings"
        events = d.get(field)
        if not events:
            return response(f"No verified {field} data in the saved match.", refs)
        lines = []
        for e in events:
            if (e.get("team") or {}).get("id") == ids[0]:
                description = (
                    (e["playerOut"]["name"] + " → " + e["playerIn"]["name"])
                    if is_sub
                    else e["player"]["name"] + " · " + e["card"]
                )
                lines.append(str(e["minute"]) + "′ " + description)
        return response(
            "; ".join(lines) or f"No {field} for the club in the reported events.",
            refs,
            True,
        )
    goals = d.get("goals")
    if not isinstance(goals, list):
        return response("Match details omit goal events.", refs)
    for index, g in enumerate(goals):
        if (
            (g.get("scorer") or {}).get("id") == leaders[0]["player"]["id"]
            and g.get("type") not in {"OWN", "OWN_GOAL"}
            and (g.get("team") or {}).get("id") == ids[0]
        ):
            return response(
                f"Yes. {names} scored in minute {g.get('minute')} of {matchline(m)}.",
                refs + [ref(detail, m["id"]) + f"-goal-{index}"],
                True,
            )
    score = m["score"]["fullTime"]
    complete = all(
        sum((g.get("team") or {}).get("id") == m[side]["id"] for g in goals) == score[k]
        for side, k in [("homeTeam", "home"), ("awayTeam", "away")]
    )
    if not complete or any(not (g.get("scorer") or {}).get("id") for g in goals):
        return response(
            "The goal events are incomplete. The scorer cannot be verified.", refs
        )
    return response(
        f"No. The recorded goals for {matchline(m)} do not credit {names}.", refs, True
    )
