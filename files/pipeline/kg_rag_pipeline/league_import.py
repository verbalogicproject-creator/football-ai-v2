"""Explicit league imports and offline knowledge in the project's pack journal."""

import json
import re
from contextlib import contextmanager
from datetime import date
from threading import Lock
from urllib.parse import quote

from . import football_data
from .league_wikipedia import (
    Wikipedia,
    SUBJECTIVE,
    claim,
    club_key,
    WikipediaError,
    exception,
    key,
    resolve,
    safe_url,
    token,
)
from .pack_store import journal

COMPETITIONS = {
    "PL": "Premier League",
    "PD": "La Liga",
    "SA": "Serie A",
    "DED": "Eredivisie",
}
SINGLE_VALUE = {
    "full_name",
    "founded",
    "stadium",
    "capacity",
    "manager",
    "head_coach",
    "chairperson",
    "president",
}


def initialize(db):
    db.execute("""create table if not exists league_batches (
        id integer primary key, code text not null, year integer not null,
        roster text not null, created text not null, reversed text
    )""")
    db.execute("""create table if not exists league_clubs (
        batch integer not null, club integer not null, status text not null,
        snapshot text, error text, primary key(batch, club)
    )""")
    db.execute("""create table if not exists league_reviews (
        batch integer not null, club integer not null, issue text not null,
        selection text not null, mapping text, primary key(batch, club, issue)
    )""")


def has_data(db):
    return (
        db.execute(
            "select 1 from sqlite_master where type='table' and name='league_batches'"
        ).fetchone()
        is not None
    )


def roster_from(data, code, year, path):
    try:
        competition = data["competition"]
        season = data["season"]
        teams = data["teams"]
        filters = data.get("filters") or {}
        if (
            competition["code"] != code
            or competition["type"] != "LEAGUE"
            or date.fromisoformat(season["startDate"]).year != year
            or str(filters.get("season", year)) != str(year)
        ):
            raise ValueError("The provider returned a different competition or season.")
        if any(
            type(value) is not int or value < 1
            for value in (competition["id"], season["id"])
        ):
            raise ValueError("The roster is missing stable competition or season IDs.")
        if (
            not isinstance(teams, list)
            or not teams
            or data.get("count", len(teams)) != len(teams)
        ):
            raise ValueError("The provider returned an incomplete roster.")
        clubs = {}
        for team in teams:
            provider_id, name = team["id"], team["name"]
            short = team.get("shortName") or name
            if type(provider_id) is not int or provider_id < 1 or provider_id in clubs:
                raise ValueError("The roster contains a missing or duplicate club ID.")
            if not all(
                isinstance(value, str) and value.strip() for value in (name, short)
            ):
                raise ValueError("The roster is missing a club name.")
            aliases = list(dict.fromkeys([name.strip(), short.strip()]))
            clubs[provider_id] = {
                "id": provider_id,
                "name": aliases[0],
                "short_name": short.strip(),
                "aliases": aliases,
                "website": safe_url(team.get("website")),
            }
        return {
            "competition": {
                "id": competition["id"],
                "code": code,
                "name": competition["name"],
            },
            "season": {
                "id": season["id"],
                "year": year,
                "start": season["startDate"],
                "end": season.get("endDate"),
            },
            "clubs": sorted(
                clubs.values(), key=lambda club: (club["name"].casefold(), club["id"])
            ),
            "provider_url": "https://api.football-data.org/v4/" + path,
        }
    except (AttributeError, KeyError, TypeError):
        raise ValueError("The provider returned an invalid league roster.") from None


def roster_rows(db, *, active=False, through=None):
    if not has_data(db):
        return []
    return db.execute(
        """select id,code,year,roster,created,reversed from league_batches
           where (?=0 or reversed is null) and (? is null or id <= ?) order by id""",
        (active, through, through),
    ).fetchall()


def latest_batch(db, code, year):
    if not has_data(db):
        return None
    return db.execute(
        "select id,roster from league_batches where code=? and year=? and reversed is null order by id desc limit 1",
        (code, year),
    ).fetchone()


def current_batch(db, batch):
    from fastapi import HTTPException

    if not has_data(db):
        raise HTTPException(404, "League import not found.")
    row = db.execute(
        "select code,year,roster,reversed from league_batches where id=?", (batch,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "League import not found.")
    if row[3] or latest_batch(db, row[0], row[1])[0] != batch:
        raise HTTPException(
            409, "Open the latest active import for this league and season."
        )
    return json.loads(row[2])


def batch_summary(row, counts):
    batch, _, _, saved, created, reversed_at = row
    roster = json.loads(saved)
    return {
        "id": batch,
        "competition": roster["competition"],
        "season": roster["season"],
        "provider_url": roster["provider_url"],
        "total": len(roster["clubs"]),
        "created": created,
        "reversed": reversed_at,
        "pending": counts.get("pending", 0),
        "failed": counts.get("error", 0),
        "fetched": counts.get("complete", 0),
        "unmapped": counts.get("review", 0),
    }


def summaries(db):
    rows = roster_rows(db)
    counts = {}
    if rows:
        for batch, status, total in db.execute(
            "select batch,status,count(*) from league_clubs group by batch,status"
        ):
            counts.setdefault(batch, {})[status] = total
    active = set()
    results = []
    for row in reversed(rows):
        selection = (row[1], row[2])
        current = row[5] is None and selection not in active
        if current:
            active.add(selection)
        results.append(
            dict(batch_summary(row, counts.get(row[0], {})), current=current)
        )
    return results


def reconcile_claims(newer, older, decisions):
    """Apply review decisions and hold earlier values while changes await review."""
    previous = {c["predicate"]: c for c in older if c["predicate"] in SINGLE_VALUE}
    proposed = {}
    accepted = []
    issues = []
    for item in newer:
        predicate = item["predicate"]
        if predicate in SINGLE_VALUE:
            proposed.setdefault(predicate, {}).setdefault(key(item["value"]), item)
        else:
            accepted.append(item)
    for predicate, alternatives in proposed.items():
        original = previous.get(predicate)
        different = original and key(original["value"]) not in alternatives
        if len(alternatives) == 1 and not different:
            value = next(iter(alternatives.values()))
            accepted.append(
                dict(value, reviewed=True)
                if original and original.get("reviewed")
                else value
            )
            continue
        options = list(alternatives.values())
        if original:
            options = [
                original,
                *(
                    item
                    for item in options
                    if key(item["value"]) != key(original["value"])
                ),
            ]
        issue = exception(
            "Conflicting values for " + predicate.replace("_", " ") + ".", options[-1]
        )
        issue.update(
            id=token("conflict", sorted(item["ref"] for item in options)),
            options=options,
        )
        selection = decisions.get(issue["id"])
        chosen = next((item for item in options if item["ref"] == selection), None)
        if chosen:
            accepted.append(dict(chosen, reviewed=True))
        elif original:
            accepted.append(original)
        if not chosen and selection != "dismiss":
            issues.append(issue)
    accepted.extend(
        item
        for predicate, item in previous.items()
        if predicate not in proposed and item.get("reviewed")
    )
    return accepted, issues


def rivalry_names(roster, articles):
    names = {}
    for club in roster:
        aliases = set(club["aliases"])
        if articles.get(club["id"]):
            aliases.add(articles[club["id"]]["title"])
        # English article title and Italian short form for the same provider club.
        if club["id"] == 108 and club["name"] == "FC Internazionale Milano":
            aliases.update(("Inter", "Inter Milan", "Internazionale"))
        for alias in aliases:
            for normalized in (key(alias), club_key(alias)):
                if normalized:
                    names.setdefault(normalized, {})[club["id"]] = club
    return names


def resolve_rival_passage(issue, club, names):
    proposal = issue.get("proposal")
    if not proposal or proposal["predicate"] != "rivalry_passage":
        return [], []
    source = proposal["source"]
    sentence = source["passage"]
    if SUBJECTIVE.search(sentence) or re.search(
        r"\b(?:not|never|no|denied|former|formerly|until|used to|once|ended|rumoured)\b",
        sentence, re.I,
    ):
        return [], []
    # Require ownership and an explicit relation. Looking up all club names in
    # a paragraph would turn opponents in incidental match accounts into rivals.
    owner = "|".join(re.escape(alias) for alias in club["aliases"])
    owned = re.match(
        rf"^(?:{owner}|the club)(?:['’]s)?\s+"
        r"(?:also )?(?:(?:has|have|maintains?)\s+)?(?:(?:a|an|the|long-standing|main|traditional|historical|"
        r"strong|local|historic|recent|more|keenly|fought)\s+)*rival(?:ry|ries|s?)\b",
        sentence, re.I,
    )
    section = "rival" in source["section"].casefold()
    contextual = section and re.match(
        r"^(?:(?:their|its|the|there is|another)\s+)(?:(?:a|also|main|traditional|important|"
        r"high-profile|most|strong)\s+)*rival(?:ry|ries|s?)\b", sentence, re.I
    )
    derby_pair = re.match(r"^Having (?:a |an )?(?:[\w-]+ )*rivalry, (.+?) and (.+?) contest (?:the |a )?derby\b", sentence, re.I)
    enumeration = section and re.match(r"^(?:Other |Traditional |Local )?rivalries:\s*(.+)", sentence, re.I)
    if derby_pair:
        pair = list(derby_pair.groups())
        owners = [label for label in pair if set(names.get(key(label), {})) == {club["id"]}]
        if len(owners) != 1:
            return [], []
        labels = [label for label in pair if label != owners[0]]
    elif enumeration:
        labels = re.split(r",\s*(?:and\s+)?|\s+and\s+", enumeration[1].rstrip("."))
    elif owned or contextual:
        tail = sentence[(owned or contextual).end():]
        target = re.match(r"\s+(?:(?:is|are)\s+)?(?:with\s+)?"
                          r"(?:(?:its neighbour|nearby|fellow \w+) club,?\s+)?(.+)", tail, re.I)
        if not target:
            return [], []
        label = re.split(r"\s+(?:is between|started at)\b|;|\.\s|,\s+(?:with whom|another|which|who|the club)\b", target[1], 1)[0].strip(" .")
        labels = re.split(r",\s*(?:and\s+)?|\s+and\s+", label)
    else:
        # An article can name the opponent after an introductory event clause.
        local = re.match(r"^Following the aftermath of the [^,]+, local rivals (.+?) dominated\b", sentence, re.I)
        if not local:
            return [], []
        labels = [local[1]]
    result = []
    missing = []
    for label in labels:
        matches = names.get(key(label), {})
        if len(matches) != 1 or club["id"] in matches:
            missing.append(label)
            continue
        rival = next(iter(matches.values()))
        item = claim(club, "rivalry", "rival", rival["name"], source,
                     {"provider_id": rival["id"], "title": label})
        # The immutable receipt for this passage predates the resolved edge.
        item["ref"] = proposal["ref"]
        result.append(item)
    return result, missing


def materialize(db, through=None, detail=False):
    """Replay active batches. Failed and unfinished clubs retain previous articles."""
    rows = roster_rows(db, active=True, through=through)
    if not rows:
        return {}, []
    snapshots = {
        (batch, club): (status, json.loads(raw) if raw else None, error)
        for batch, club, status, raw, error in db.execute(
            "select batch,club,status,snapshot,error from league_clubs"
        )
    }
    decisions = {}
    for batch, club, issue, selection in db.execute(
        "select batch,club,issue,selection from league_reviews"
    ):
        decisions.setdefault((batch, club), {})[issue] = selection
    published = {}
    earlier_decisions = {}
    details = []
    for batch, code, year, raw, _, _ in rows:
        roster = json.loads(raw)
        articles = {c["id"]: (snapshots[(batch, c["id"])][1] or {}).get("article")
                    for c in roster["clubs"]}
        names = rivalry_names(roster["clubs"], articles)
        previous = published.get((code, year), {})
        results = {}
        details = []
        for club in roster["clubs"]:
            identity = club["id"]
            saved = previous.get(identity, {})
            status, snapshot, error = snapshots[(batch, identity)]
            selected = earlier_decisions.setdefault((code, year, identity), {})
            selected.update(decisions.get((batch, identity), {}))
            article = (snapshot or {}).get("article") or saved.get("article")
            claims = saved.get("claims", [])
            issues = [
                i
                for i in (snapshot or {}).get("exceptions", [])
                if i["id"] not in selected
            ]
            if snapshot and snapshot["article"]:
                claims, conflicts = reconcile_claims(
                    snapshot["claims"], claims, selected
                )
                unresolved = []
                for issue in issues:
                    rivals, missing = resolve_rival_passage(issue, club, names)
                    if not rivals:
                        unresolved.append(dict(issue, reason="Still to identify in this passage: " + ", ".join(missing))
                                          if missing else issue)
                        continue
                    claims.extend(rivals)
                    if missing:
                        remainder = token("unresolved-rivals", issue["id"], missing)
                        if remainder not in selected:
                            unresolved.append(dict(
                                issue, id=remainder,
                                reason="Still to identify in this passage: " + ", ".join(missing),
                            ))
                issues = unresolved + conflicts
            results[identity] = {
                "club": club,
                "competition": roster["competition"],
                "season": roster["season"],
                "article": article,
                "claims": claims,
                "provider_url": roster["provider_url"],
            }
            if detail and batch == through:
                details.append(
                    dict(results[identity], status=status, error=error, issues=issues)
                )
        published[(code, year)] = results
    return published, details


def read_league_knowledge(db):
    """Return saved club memberships and accepted claims from an open project journal.

    Records carry competition {id, code, name}, season {id, year, start, end},
    club {id, name, short_name, aliases, website}, article metadata or None,
    provider_url, and claims. Each claim carries ref, kind, predicate, value,
    text, related (optional article title/provider ID), and source {title, qid,
    revision, section, attribution, passage, url, official_refs}. This only reads
    SQLite. A club with a saved provider membership can have zero accepted claims.
    """
    published, _ = materialize(db)
    return [record for clubs in published.values() for record in clubs.values()]


def accepted_league_knowledge(workspace, project):
    """Open the named project journal and read its accepted league knowledge offline."""
    with journal(workspace, project) as db:
        return read_league_knowledge(db)


def league_evidence(db, ref):
    """Look up a pinned evidence receipt, including older saved revisions."""
    match = re.fullmatch(r"wiki-(\d+)-(\d+)-[0-9a-f]{20}", ref)
    if not match or not has_data(db):
        return None
    for (raw,) in db.execute(
        "select snapshot from league_clubs where club=? and snapshot is not null",
        (int(match[1]),),
    ):
        snapshot = json.loads(raw)
        candidates = snapshot["claims"] + [
            i["proposal"] for i in snapshot["exceptions"] if i["proposal"]
        ]
        for item in candidates:
            if item["ref"] == ref:
                return item
    return None


def league_detail(db, batch):
    from fastapi import HTTPException

    rows = [r for r in roster_rows(db, through=batch) if r[0] == batch]
    if not rows:
        raise HTTPException(404, "League import not found.")
    _, clubs = materialize(db, through=batch, detail=True)
    counts = dict(
        db.execute(
            "select status,count(*) from league_clubs where batch=? group by status",
            (batch,),
        )
    )
    row = rows[0]
    current = row[5] is None and latest_batch(db, row[1], row[2])[0] == batch
    return dict(batch_summary(row, counts), clubs=clubs, current=current)


def register_league_import(app, workspace, envfile, fetch_resource, *, wikipedia=None):
    """Register opt-in pack imports before the frontend fallback route."""
    from fastapi import HTTPException
    from pydantic import BaseModel, Field

    class ImportRequest(BaseModel):
        competition: str = Field(min_length=2, max_length=4)
        season: int = Field(ge=1900, le=9999, strict=True)
        refresh: bool = False

    class ReviewRequest(BaseModel):
        selection: str = Field(min_length=1, max_length=120)

    client = wikipedia if wikipedia is not None else Wikipedia()
    prefix = "/api/projects/{project}/league-imports"
    working = set()
    guard = Lock()

    @contextmanager
    def exclusive(operation):
        with guard:
            if operation in working:
                raise HTTPException(409, "This league import is already running.")
            working.add(operation)
        try:
            yield
        finally:
            with guard:
                working.remove(operation)

    @app.get(prefix)
    def index(project: str):
        with journal(workspace, project) as db:
            return {
                "competitions": [
                    {"code": code, "name": name} for code, name in COMPETITIONS.items()
                ],
                "batches": summaries(db),
            }

    @app.post(prefix)
    def start(project: str, body: ImportRequest):
        code, year = body.competition.upper(), body.season
        if not re.fullmatch(r"[A-Z][A-Z0-9]{1,3}", code):
            raise ValueError("Use a valid football-data.org competition code.")
        with exclusive((project, code, year)):
            with journal(workspace, project) as db:
                previous = latest_batch(db, code, year)
                if previous and (
                    not body.refresh
                    or db.execute(
                        "select 1 from league_clubs where batch=? and status='pending'",
                        (previous[0],),
                    ).fetchone()
                ):
                    return league_detail(db, previous[0])
            path = f"competitions/{quote(code)}/teams?season={year}"
            # Calling this endpoint is the only provider roster read.
            roster = roster_from(fetch_resource(path, envfile), code, year, path)
            with journal(workspace, project, True) as db:
                initialize(db)
                latest = latest_batch(db, code, year)
                if latest != previous:
                    if latest and not body.refresh:
                        return league_detail(db, latest[0])
                    raise HTTPException(
                        409, "The league import changed. Reload the project."
                    )
                if latest:
                    saved = json.loads(latest[1])
                    if (
                        saved["competition"]["id"] != roster["competition"]["id"]
                        or saved["season"]["id"] != roster["season"]["id"]
                    ):
                        raise ValueError(
                            "Provider competition or season ID changed. The existing roster was retained."
                        )
                batch = db.execute(
                    "insert into league_batches(code,year,roster,created) values(?,?,?,?)",
                    (code, year, json.dumps(roster), football_data.utc()),
                ).lastrowid
                db.executemany(
                    "insert into league_clubs(batch,club,status) values(?,?,'pending')",
                    [(batch, member["id"]) for member in roster["clubs"]],
                )
                return league_detail(db, batch)

    @app.get(prefix + "/{batch}")
    def detail(project: str, batch: int):
        with journal(workspace, project) as db:
            return league_detail(db, batch)

    @app.post(prefix + "/{batch}/advance")
    def advance(project: str, batch: int):
        with exclusive((project, batch)):
            with journal(workspace, project) as db:
                roster = current_batch(db, batch)
                pending = {
                    r[0]
                    for r in db.execute(
                        "select club from league_clubs where batch=? and status='pending'",
                        (batch,),
                    )
                }
                club = next(
                    (member for member in roster["clubs"] if member["id"] in pending),
                    None,
                )
                if not club:
                    return league_detail(db, batch)
                selected = db.execute(
                    """select r.mapping from league_reviews r join league_batches b on b.id=r.batch
                    where b.reversed is null and b.code=? and b.year=? and b.id<=? and r.club=?
                    and r.mapping is not null order by b.id desc, r.rowid desc limit 1""",
                    (
                        roster["competition"]["code"],
                        roster["season"]["year"],
                        batch,
                        club["id"],
                    ),
                ).fetchone()
                _, records = materialize(db, through=batch, detail=True)
                previous = next(
                    record["article"]
                    for record in records
                    if record["club"]["id"] == club["id"]
                )
            try:
                snapshot = resolve(
                    client,
                    club,
                    roster["clubs"],
                    roster["competition"]["code"],
                    json.loads(selected[0]) if selected else None,
                    previous,
                )
                error = None
            except (WikipediaError, OSError) as exc:
                snapshot, error = (
                    None,
                    str(exc)
                    if isinstance(exc, WikipediaError)
                    else "Could not read English Wikipedia. Try again later.",
                )
            with journal(workspace, project, True) as db:
                current_batch(db, batch)
                if snapshot and snapshot["article"]:
                    # One English Wikipedia identity cannot represent two provider clubs.
                    conflict = next(
                        (
                            record
                            for record in read_league_knowledge(db)
                            if record["club"]["id"] != club["id"]
                            and record["article"]
                            and record["article"]["qid"] == snapshot["article"]["qid"]
                        ),
                        None,
                    )
                    if conflict:
                        issue = exception(
                            "This Wikipedia identity is already linked to "
                            + conflict["club"]["name"]
                            + "."
                        )
                        snapshot = {
                            "article": None,
                            "claims": [],
                            "exceptions": [issue],
                        }
                status = (
                    "error"
                    if error
                    else "complete"
                    if snapshot["article"]
                    else "review"
                )
                db.execute(
                    "update league_clubs set status=?,snapshot=?,error=? where batch=? and club=? and status='pending'",
                    (
                        status,
                        json.dumps(snapshot) if snapshot else None,
                        error,
                        batch,
                        club["id"],
                    ),
                )
                return league_detail(db, batch)

    @app.post(prefix + "/{batch}/retry")
    def retry(project: str, batch: int):
        with journal(workspace, project, True) as db:
            current_batch(db, batch)
            db.execute(
                "update league_clubs set status='pending', error=null where batch=? and status='error'",
                (batch,),
            )
            return league_detail(db, batch)

    @app.post(prefix + "/{batch}/reviews/{club}/{issue}")
    def review(project: str, batch: int, club: int, issue: str, body: ReviewRequest):
        with journal(workspace, project, True) as db:
            current_batch(db, batch)
            state = league_detail(db, batch)
            record = next(
                (record for record in state["clubs"] if record["club"]["id"] == club),
                None,
            )
            item = (
                next((item for item in record["issues"] if item["id"] == issue), None)
                if record
                else None
            )
            if not item:
                raise HTTPException(
                    409, "This exception has changed. Reload the import."
                )
            selection = body.selection
            mapping = next(
                (page for page in item["candidates"] if page["qid"] == selection), None
            )
            if (
                selection != "dismiss"
                and not mapping
                and not any(
                    candidate["ref"] == selection
                    for candidate in item.get("options", [])
                )
            ):
                raise ValueError("Choose one of the saved evidence options.")
            db.execute(
                "insert into league_reviews(batch,club,issue,selection,mapping) values(?,?,?,?,?)",
                (
                    batch,
                    club,
                    issue,
                    selection,
                    json.dumps(mapping) if mapping else None,
                ),
            )
            if mapping:
                db.execute(
                    "update league_clubs set status='pending', snapshot=null where batch=? and club=?",
                    (batch, club),
                )
            return league_detail(db, batch)

    @app.post(prefix + "/{batch}/reverse")
    def reverse(project: str, batch: int):
        with journal(workspace, project, True) as db:
            league_detail(db, batch)
            db.execute(
                "update league_batches set reversed=? where id=? and reversed is null",
                (football_data.utc(), batch),
            )
            return league_detail(db, batch)
