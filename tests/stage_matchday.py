"""Restrict a disposable reference project's fixture feed to one real saved Milan derby."""

import sys
from pathlib import Path
from kg_rag_pipeline import football_data as fd, matchday
from kg_rag_pipeline.pack_store import journal

workspace, project, stage = sys.argv[1:]
group = matchday.PROGRAMME["SA"]
rows = group["feeds"]["matches"]["data"]["matches"]
game = next(m for m in rows if m["id"] == {"pre": 558408, "ft": 558548}[stage])
with journal(Path(workspace), project, True) as db:
    fd.initialize(db)
    fd.store(
        db,
        "matchday-SA-2026-matches",
        dict(competition={"code": "SA"}, matches=[game]),
        "2026-12-04T16:00:00Z",
    )
