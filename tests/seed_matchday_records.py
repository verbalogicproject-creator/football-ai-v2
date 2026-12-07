"""Add two reviewed bulletins or replay a provider result in a disposable workspace."""

import json
from pathlib import Path
import sys

from kg_rag_pipeline import club_bulletins, football_data as fd
from kg_rag_pipeline.pack_store import journal


workspace, project, action, *arguments = sys.argv[1:]
club = "PL-2026-64"

with journal(Path(workspace), project, True) as db:
    if action == "bulletins":
        records = []
        for bulletin_id, day, status, text in (
            ("reference-first", "2026-12-05", "ruled_out", "A. Player was ruled out."),
            ("reference-return", "2026-12-06", "available", "A. Player returned to full training."),
        ):
            event = {
                "id": bulletin_id,
                "subject": "A. Player",
                "kind": "availability",
                "status": status,
                "effect": 0,
                "text": {"en": text},
                "published": day + "T09:00:00Z",
                "verified_at": day + "T09:30:00Z",
                "refs": ["history-" + bulletin_id],
            }
            source = {
                "title": "Reference club bulletin",
                "publisher": "Liverpool FC",
                "passage": text,
                "language": "en",
                "published": day,
                "checked": day + "T09:12:00Z",
                "revision": bulletin_id,
            }
            records.append({"club": club, "event": event, "source": source})
        club_bulletins.save(db, records, {club: {"news": []}}, {})
    elif action == "settle":
        receipt_id, = arguments
        resource = "matchday-PL-2026-matches"
        fixture, = db.execute(
            "select fixture from match_forecasts where club=? and id=?", (club, receipt_id)
        ).fetchone()
        raw, = db.execute(
            """select v.data from feed_state s join feed_versions v on v.id=s.version
               where s.resource=?""",
            (resource,),
        ).fetchone()
        data = json.loads(raw)
        game = next(game for game in data["matches"] if game["id"] == fixture)
        game.update(status="FINISHED", score=dict(game["score"], fullTime={"home": 1, "away": 1}))
        fd.store(db, resource, data, "2026-12-31T23:00:00Z")
    else:
        raise ValueError(f"Unexpected staging action {action}")
