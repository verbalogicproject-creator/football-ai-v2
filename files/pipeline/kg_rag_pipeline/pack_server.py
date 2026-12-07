"""Loopback pack service. Every project read replays its committed journal."""

import csv
import json
import os
import threading
from . import football_data as fd
from . import club_bulletins, matchday, supporter_history
from .fan_graph import enrich_graph
from .league_import import register_league_import
from .fan import register_fans, legacy_source
from .wiki_bundles import club_question, knowledge_evidence, project_knowledge, register_wiki_bundles
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .football import FIELDS, answer, fixtures, graph, parse_csv, score
from .pack_store import append, history, journal
from .verification_review import register_verification_review


class BriefingContext(BaseModel):
    project: str
    focus: int
    opponent: int | None = None
    fixture: int | None = None
    season: int
    pending: str | None = None
    versions: dict[str, int]


class Question(BaseModel):
    context: BriefingContext | None = None
    question: str = Field(min_length=1)
    selected: str | None = None
    stream: bool = False


class Review(BaseModel):
    local: str
    provider: str
    decision: str = Field(pattern="^(same|distinct)$")


class Import(BaseModel):
    csv: str
    commit: bool = False


class Correction(BaseModel):
    question: str | None = None
    selected: str | None = None
    ref: str
    field: str = Field(pattern="^ft_(home|away)$")
    value: int = Field(ge=0)
    reason: str = Field(min_length=1)
    evidence: str = Field(min_length=1)


def replay(base, events):
    rows = {k: dict(r) for k, r in base.items()}
    drafts = {}
    for e in events:
        n = e["seq"]
        if e["kind"] == "import":
            for i, item in enumerate(e["records"]):
                rows[f"csv-{n}-{i}"] = dict(
                    item["row"], csv_line=item["line"], original=item["original"]
                )
        elif e["kind"] == "draft":
            drafts[n] = dict(e, status="draft")
        else:
            draft = drafts[e["draft"]]
            promoted = e["kind"] == "promote"
            draft["status"] = "active" if promoted else "reversed"
            rows[draft["ref"]][draft["field"]] = (
                draft["value"] if promoted else draft["before"]
            )
    return rows, drafts


def create_app(workspace, fetch_resource=fd.fetch):
    pack = workspace / "football"
    base = fixtures(pack)
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    graph(base)
    app = FastAPI(docs_url=None, redoc_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 4173)],
        allow_methods=["GET", "POST"], allow_headers=["Content-Type", "ngrok-skip-browser-warning"],
    )
    prefix = "/api/projects/{project}"
    envfile = Path(
        os.environ.get("FOOTBALL_DATA_ENV_FILE", workspace.resolve().parent / ".env")
    )
    syncing = threading.Lock()

    def materialize(db, context=None):
        local, drafts = replay(base, history(db))
        fd.initialize(db)
        feeds = fd.current(db)
        if context:
            for name in ("matches", "standings"):
                version = context.versions.get(name)
                if version is None:
                    feeds.pop(name, None)
                    continue
                if feeds.get(name, {}).get("version") == version:
                    continue
                saved = db.execute(
                    "select data,fetched from feed_versions where resource=? and id=?",
                    (name, version),
                ).fetchone()
                if not saved:
                    raise ValueError(
                        "This briefing snapshot is unavailable. Start a new conversation."
                    )
                season, records = fd.unpack(name, json.loads(saved[0]))
                feeds[name] = dict(
                    version=version, checked=saved[1], season=season, rows=records
                )
        rows, links, conflicts = fd.reconcile(
            local,
            feeds,
            {
                (mid, k): d
                for mid, k, d in db.execute(
                    "select match_id,local_ref,decision from feed_reviews"
                )
            },
        )
        return rows, drafts, feeds, links, conflicts

    def sync(project, resources):
        with journal(workspace, project, True) as db:
            fd.initialize(db)
        if not syncing.acquire(blocking=False):
            raise HTTPException(409, "A sync is already running.")
        report = {}
        try:
            for name, path in resources.items():
                try:
                    data = fetch_resource(path, envfile)
                    with journal(workspace, project, True) as db:
                        fd.store(db, name, data, fd.utc())
                    report[name] = "Updated"
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    IndexError,
                    StopIteration,
                ) as exc:
                    message = (
                        str(exc)
                        if isinstance(exc, ValueError)
                        else "Unexpected provider record."
                    )
                    with journal(workspace, project, True) as db:
                        fd.failed(db, name, message)
                    report[name] = message
        finally:
            syncing.release()
        return report

    @app.post(prefix + "/overlaps")
    def review_overlap(project: str, body: Review):
        with journal(workspace, project, True) as db:
            _, _, _, _, conflicts = materialize(db)
            match = next(
                (
                    c
                    for c in conflicts
                    if c["local"] == body.local and c["provider"] == body.provider
                ),
                None,
            )
            if not match:
                raise HTTPException(409, "Fixture overlap changed. Reload the project.")
            db.execute(
                "insert or replace into feed_reviews values(?,?,?)",
                (match["matchId"], body.local, body.decision),
            )
        return {"decision": body.decision}

    @app.post(prefix + "/sync")
    def sync_league(project: str):
        return sync(project, fd.RESOURCES)

    @app.post(prefix + "/matches/{mid}/details")
    def match_details(project: str, mid: int):
        with journal(workspace, project) as db:
            fd.initialize(db)
            feeds = fd.current(db)
            if mid not in feeds.get("matches", {}).get("rows", {}):
                raise HTTPException(404, "Sync the fixture first.")
        return sync(project, {"detail-" + str(mid): "matches/" + str(mid)})

    @app.exception_handler(ValueError)
    async def invalid(_, exc):
        return Response(
            json.dumps({"detail": str(exc)}), 400, media_type="application/json"
        )

    @app.get(prefix + "/matches/{mid}/saved-details")
    def saved_details(project: str, mid: int):
        with journal(workspace, project) as db:
            fd.initialize(db)
            snapshot = fd.current(db).get("detail-" + str(mid))
            return dict(ref=fd.ref(snapshot, mid) if snapshot else None)

    @app.get(prefix)
    def state(project: str):
        with journal(workspace, project) as db:
            rows, drafts, feeds, links, conflicts = materialize(db)
            dates = [r["match_date"] for r in rows.values()]
            return dict(
                pack=manifest,
                feedStatus={
                    name: dict(
                        **status,
                        season=feeds.get(name, {}).get("season", {}).get("startDate"),
                        records=len(feeds.get(name, {}).get("rows", {})),
                    )
                    for name, status in fd.status(db).items() if not name.startswith("matchday-")
                },
                conflicts=conflicts,
                coverage=dict(count=len(rows), first=min(dates), last=max(dates)),
                graph=enrich_graph(graph(rows), project_knowledge(db)),
                drafts=list(drafts.values()),
            )

    @app.post(prefix + "/ask")
    def ask(project: str, body: Question):
        with journal(workspace, project) as db:
            context = (
                body.context
                if body.context and body.context.project == project
                else None
            )
            rows, _, feeds, links, conflicts = materialize(db, context)
            result = (
                fd.query(
                    body.question,
                    feeds,
                    rows,
                    links,
                    conflicts,
                    context.model_dump() if context else None,
                )
                if feeds
                else None
            )
            if result is None and body.selected is None:
                result = club_question(db, body.question)
            if result is None:
                finished = {
                    k: r
                    for k, r in rows.items()
                    if r.get("status", "FINISHED") == "FINISHED"
                }
                result = answer(finished, body.question, body.selected)
            if result.get("context"):
                result["context"]["project"] = project
            result["labels"] = {}
            related = {k: mid for mid, k in links.items()}
            for key in list(result["refs"]):
                if key in related:
                    source_ref = fd.ref(feeds["matches"], related[key])
                    if source_ref not in result["refs"]:
                        result["refs"].append(source_ref)
            for key in result["refs"]:
                if key in rows:
                    r = rows[key]
                    label = f"{r['match_date']} · {r['home_team']} v {r['away_team']}"
                elif key.startswith(("wiki-", "fd-squad-")):
                    evidence = knowledge_evidence(db, key)
                    citation = evidence["source"] if evidence else None
                    label = f"{citation['title']} · {citation['section']}" if citation else key
                else:
                    source = fd.evidence(db, key)
                    record = source["original"] if source else {}
                    entity = (
                        record.get("player")
                        or record.get("team")
                        or record.get("scorer")
                        or {}
                    )
                    label = (
                        (source["table"] + " · " + entity.get("name", "record"))
                        if source
                        else key
                    )
                result["labels"][key] = label
        if body.stream:
            return StreamingResponse(
                iter(
                    [
                        json.dumps({"text": result["text"]}) + "\n",
                        json.dumps(result) + "\n",
                    ]
                ),
                media_type="application/x-ndjson",
            )
        return result

    @app.get(prefix + "/source/{ref}")
    def source(project: str, ref: str):
        with journal(workspace, project) as db:
            rows, drafts = replay(base, history(db))
            if ref.startswith(("wiki-", "fd-squad-", "history-")):
                evidence = supporter_history.evidence(db, ref) if ref.startswith("history-") else knowledge_evidence(db, ref)
                table = "football-data.org / seasonal squad" if ref.startswith("fd-squad-") else "Wikipedia"
                if not evidence:
                    raise HTTPException(404, "Unknown source reference")
                table = evidence["source"].get("publisher", table)
                source = dict(ref=ref, table=table, provider=True, original=evidence, effective=evidence,
                              citation=evidence["source"], corrections=[])
                if ref.startswith("history-"):
                    bulletins = club_bulletins.source_status(db, ref, fd.utc())
                    if bulletins:
                        source["bulletins"] = bulletins
                return source
            if ref in matchday.SQUAD_ROWS:
                record = matchday.SQUAD_ROWS[ref]
                return dict(ref=ref, table="football-data.org / season squad", original=record,
                            effective=record, provider=True, corrections=[])
            if ref in matchday.ROSTER_SOURCES:
                record = matchday.ROSTER_SOURCES[ref]
                return dict(ref=ref, table="football-data.org / season roster",
                            effective=record["original"], provider=True, corrections=[], **record)
            if ref in matchday.SOURCES:
                claim = matchday.SOURCES[ref]
                return dict(ref=ref, table="Wikipedia", original=claim, effective=claim,
                            citation=claim["source"], provider=True, corrections=[])
            legacy = legacy_source(ref)
            if legacy:
                table, record = legacy
                return dict(ref=ref, table=table, original=record, effective=record, provider=True, corrections=[])
            if ref.startswith("fd-"):
                fd.initialize(db)
                source = fd.evidence(db, ref)
                if source:
                    return source
            if ref not in rows:
                raise HTTPException(404, "Unknown source")
            row = rows[ref]
            return dict(
                ref=ref,
                table="match_history" if ref in base else "imported CSV",
                original=base.get(ref, row.get("original")),
                effective=row,
                corrections=[
                    d
                    for d in drafts.values()
                    if d["ref"] == ref and d["status"] == "active"
                ],
            )

    @app.get("/api/template.csv")
    def template():
        return Response(
            ",".join(FIELDS) + "\r\n",
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=matches.csv"},
        )

    @app.post(prefix + "/imports")
    def imports(project: str, body: Import):
        with journal(workspace, project, body.commit) as db:
            rows, _ = replay(base, history(db))
            try:
                records = parse_csv(body.csv, rows)
            except csv.Error as exc:
                raise ValueError(str(exc)) from exc
            if body.commit:
                append(db, "import", dict(records=records))
            return records

    @app.post(prefix + "/drafts")
    def draft(project: str, body: Correction):
        with journal(workspace, project, True) as db:
            events = history(db)
            rows, _ = replay(base, events)
            if body.ref not in rows:
                raise ValueError("Unknown fixture")
            row = rows[body.ref]
            if (
                not body.reason.strip()
                or not body.evidence.strip()
                or row[body.field] == body.value
            ):
                raise ValueError(
                    "Provide a changed score, reason, and supporting evidence."
                )
            change = dict(
                **body.model_dump(),
                before=row[body.field],
                previous=score(row),
                preview=score(dict(row, **{body.field: body.value})),
                revision=len(events),
            )
            if body.question:
                changed_rows = dict(rows)
                changed_rows[body.ref] = dict(row, **{body.field: body.value})
                before = answer(rows, body.question, body.selected)
                if before["status"] == "answered" and body.ref in before["refs"]:
                    change["previous"] = before["text"]
                    change["preview"] = answer(
                        changed_rows, body.question, body.selected
                    )["text"]
            return append(db, "draft", change)

    @app.post(prefix + "/drafts/{number}/{action}")
    def apply(project: str, number: int, action: str):
        with journal(workspace, project, True) as db:
            events = history(db)
            rows, drafts = replay(base, events)
            d = drafts.get(number)
            if not d or (action, d["status"]) not in {
                ("promote", "draft"),
                ("reverse", "active"),
            }:
                raise HTTPException(409, "Change is no longer eligible")
            later = [
                drafts[e["draft"]]
                for e in events
                if e["kind"] in ("promote", "reverse")
                and e["seq"] > number
                and e["draft"] != number
            ]
            expected = d["before"] if action == "promote" else d["value"]
            if action == "promote" and d.get("question"):
                current = answer(rows, d["question"], d.get("selected"))
                if current["status"] != "answered" or current["text"] != d["previous"]:
                    raise HTTPException(
                        409, "The answer changed since preview. Review it again."
                    )
            if rows[d["ref"]][d["field"]] != expected or any(
                x["ref"] == d["ref"]
                and (
                    action == "promote"
                    or x["field"] == d["field"]
                    and x["status"] == "active"
                )
                for x in later
            ):
                raise HTTPException(
                    409, "Score changed since preview. Review the latest source."
                )
            return append(db, action, dict(draft=number))

    register_league_import(app, workspace, envfile, fetch_resource)
    publish_research = register_wiki_bundles(app, workspace, envfile, fetch_resource)
    register_fans(app, workspace, materialize, project_knowledge, envfile, fetch_resource, publish_research)
    if os.environ.get("FOOTBALL_PACK_VERIFY") == "1":
        register_verification_review(app, workspace)
    ui = Path(__file__).parent / "pack_ui"
    if ui.is_dir():
        app.mount("/pack", StaticFiles(directory=ui, html=True), name="pack")
    fan_ui = Path(__file__).parent / "fan_ui"
    if fan_ui.is_dir():
        @app.get("/chat")
        @app.get("/la-liga-chat")
        @app.get("/predictor")
        def chat_entry():
            return FileResponse(fan_ui / "index.html")
        app.mount("/", StaticFiles(directory=fan_ui, html=True), name="fan")
    return app


def serve(workspace, port):
    import uvicorn

    if not (workspace / "football" / "manifest.json").is_file():
        raise SystemExit("Install the football pack into this workspace first.")
    uvicorn.run(create_app(workspace), host="127.0.0.1", port=port)
