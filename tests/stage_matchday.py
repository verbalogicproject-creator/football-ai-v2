"""Restrict a disposable reference project's fixture feed to one real saved Milan derby."""

import sys
from pathlib import Path
from kg_rag_pipeline import football_data as fd, matchday
from kg_rag_pipeline.pack_store import journal

workspace, project, stage = sys.argv[1:]
group = matchday.PROGRAMME["SA"]
rows = group["feeds"]["matches"]["data"]["matches"]
game = next(m for m in rows if m["id"] == (558408 if stage == "pre" else 558548))
if stage == "today-ft":
    # A separate synthetic match on the fixed clock's local date exercises mood provenance.
    game = dict(game, id=9000001, utcDate="2026-12-04T12:00:00Z")
with journal(Path(workspace), project, True) as db:
    fd.initialize(db)
    fd.store(
        db,
        "matchday-SA-2026-matches",
        dict(competition={"code": "SA"}, matches=[game]),
        "2026-12-04T16:00:00Z",
    )
