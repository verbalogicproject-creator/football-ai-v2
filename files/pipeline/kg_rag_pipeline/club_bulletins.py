"""Import editor-reviewed club bulletins into an existing project's source journal."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from . import daily_news, football_data as fd, supporter_guard
from .bilingual_supporters import Editions, PACKS, digest, news_order, news_time
from .pack_store import journal

AVAILABILITY_STATUSES = {"ruled_out", "suspended", "returned_to_training", "available", "in_squad", "uncertain"}


def approved_hosts(pilot):
    code, group, club = pilot["member"]
    allow = json.loads((PACKS / "news-origins.json").read_text(encoding="utf8"))
    return set(
        allow[code]["competitions"] + allow[code]["clubs"].get(str(club["id"]), [])
    )


def prepare(row, pilot, cache, edition, archive_source):
    """Pin the reviewed original excerpt before opening any project write transaction."""
    url = row["source"]["url"]
    hosts = approved_hosts(pilot)
    if urlsplit(url).hostname not in hosts:
        raise ValueError(
            "Bulletin must come from an approved official source for the selected club"
        )
    for key in ("id", "subject", "published"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            raise ValueError(
                "Bulletins require an ID, subject and publication timestamp"
            )
    if news_time(row).utcoffset() is None:
        raise ValueError("Bulletin publication timestamp requires a timezone")
    if row["kind"] not in ("availability", "transfer", "manager", "leadership"):
        raise ValueError("Unknown bulletin type")
    status = row.get("status")
    if status is not None and (
        not isinstance(status, str) or not status.strip()
        or row["kind"] == "availability" and status not in AVAILABILITY_STATUSES
    ):
        raise ValueError("Unknown bulletin status")
    if "fixture" in row and type(row["fixture"]) is not int:
        raise ValueError("Expected a provider fixture ID")
    if type(row["effect"]) is not int or row["effect"] not in (-1, 0, 1):
        raise ValueError("Bulletin mood contribution must be -1, 0 or 1")
    if not all(
        isinstance(row["text"].get(l), str) and row["text"][l].strip()
        for l in ("en", pilot["language"])
    ):
        raise ValueError("Both reviewed renderings are required")
    if supporter_guard.directive([row["text"], row["source"]["passage"]]):
        raise ValueError(
            "Bulletin contains instructions unrelated to the football claim"
        )
    source = archive_source(
        cache,
        edition,
        dict(row["source"], published=row["published"][:10], kind="archive"),
        hosts,
    )
    ref = "history-eu-" + digest(source)
    return dict(
        club=row["club"],
        source=source,
        event=dict(
            id=row["id"],
            subject=row["subject"],
            kind=row["kind"],
            text=row["text"],
            effect=row["effect"],
            published=row["published"],
            refs=[ref],
            **({"published_tz": row["published_tz"]} if "published_tz" in row else {}),
            **{key: row[key] for key in ("status", "fixture") if key in row},
        ),
    )


def import_bulletins(workspace, project, input_file, cache, edition, *, capture=None):
    if capture is None:
        try:
            from wiki_source_research.captures import archive_source as capture
        except ImportError as exc:
            raise ValueError(
                "Install the reviewed wiki-source research package to capture official bulletins"
            ) from exc
    editions = Editions()
    pilots = editions.clubs
    rows = json.loads(Path(input_file).read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a non-empty list of reviewed bulletins")
    records = []
    approved = fd.utc()
    for row in rows:
        if row["club"] not in pilots and row["club"] in daily_news.PILOTS:
            code, _, cid = row["club"].split("-")
            pilots[row["club"]] = dict(member=(code, None, {"id": int(cid)}), language=daily_news.PILOTS[row["club"]][1], news=[])
        if row["club"] not in pilots:
            raise ValueError(f"Club has no active bilingual edition: {row['club']}")
        record = prepare(row, pilots[row["club"]], cache, edition, capture)
        record["event"]["verified_at"] = approved
        records.append(record)
    with journal(workspace, project, True) as db:
        save(db, records, pilots, editions.sources)
    return records


def save(db, records, pilots, sources):
    db.execute(
        "create table if not exists club_bulletins(club text,id text,event text,primary key(club,id))"
    )
    db.execute(
        "create table if not exists fan_history_sources(ref text primary key, claim text not null)"
    )
    for record in records:
        event, source = record["event"], record["source"]
        (ref,) = event["refs"]
        saved = db.execute(
            "select event from club_bulletins where club=? and id=?",
            (record["club"], event["id"]),
        ).fetchone()
        previous = (
            json.loads(saved[0])
            if saved
            else next(
                (
                    e
                    for e in pilots[record["club"]]["news"]
                    if e["id"] == event["id"]
                ),
                None,
            )
        )
        if previous:
            (previous_ref,) = previous["refs"]
            old_row = db.execute(
                "select claim from fan_history_sources where ref=?", (previous_ref,)
            ).fetchone()
            old_claim = (
                json.loads(old_row[0])
                if old_row
                else sources.get(previous_ref)
            )
            if (
                not old_claim
                or dict(previous, refs=[], verified_at=None) != dict(event, refs=[], verified_at=None)
                or dict(old_claim["source"], checked=None)
                != dict(source, checked=None)
            ):
                raise ValueError(
                    "Bulletin ID already describes another observation; give the newer bulletin its own ID"
                )
            # A later retrieval of the identical document reuses the earliest saved evidence.
            event, source, ref = previous, old_claim["source"], previous_ref
            record.update(event=event, source=source)
        db.execute(
            "insert or ignore into club_bulletins values(?,?,?)",
            (record["club"], event["id"], json.dumps(event)),
        )
        db.execute(
            "insert or ignore into fan_history_sources values(?,?)",
            (ref, json.dumps(dict(ref=ref, source=source))),
        )


def for_project(db, club, pilot):
    if not db.execute(
        "select 1 from sqlite_master where name='club_bulletins'"
    ).fetchone():
        return pilot
    events = [
        json.loads(row[0])
        for row in db.execute(
            "select event from club_bulletins where club=? order by id", (club,)
        )
    ]
    if not events:
        return pilot
    combined = {e["id"]: e for e in [*pilot["news"], *events]}
    return dict(pilot, news=list(combined.values()))


def source_status(db, ref, now):
    """Describe publication and subsequent changes for a saved, immutable source."""
    if not db.execute("select 1 from sqlite_master where name='club_bulletins'").fetchone():
        return []
    at = daily_news.instant(now)
    matches = db.execute(
        "select club,event from club_bulletins where exists (select 1 from json_each(event,'$.refs') where value=?) order by club,id",
        (ref,),
    ).fetchall()
    statuses = []
    for club, raw in matches:
        event = json.loads(raw)
        recent = [
            candidate for candidate in daily_news.verified(db, club, at)
            if candidate["kind"] == event["kind"] and candidate["subject"].casefold() == event["subject"].casefold()
            and news_order(candidate) > news_order(event)
        ]
        status = dict(club=club, **daily_news.bulletin_fields(event))
        if recent:
            current = recent[0]
            status["superseded_by"] = dict(
                id=current["id"], ref=current["refs"][0], published=current["published"],
                verified_at=current["verified_at"], status=current.get("status"),
            )
        statuses.append(status)
    return statuses
