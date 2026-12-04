# Wikipedia ingestion for Football-AI

The canonical repository is /root/kg-rag/Football-ai. Baseline 90113dd contains the offline Python pack, databases, original React app, and backup of the original Wikipedia football parser in files/legacy. Work in this checkout only. The working backend is files/pipeline/kg_rag_pipeline/pack_server.py. Use pack_store.journal for project-local transactions. Answering questions must work offline. A new league must require no source or frontend edits.

## Deliverable

Implement the backend and React pack panel for Add league → choose competition and season → import → review exceptions. Support PL, PD, SA, DEDC or the football-data.org Eredivisie code DED as verified against the provider. Accept season start year. Use football_data.fetch(path, envfile) for an explicit user-initiated roster import. Verify competition and season against the result. Preserve season membership and stable provider IDs. Support partial progress on interruption, retries, repeated runs, refreshing revisions, reversing individual batches, and per-project isolation. Expose accepted saved knowledge for other callers with a documented Python helper. Retain published snapshots/corrections on refresh failures.

Use public English Wikipedia MediaWiki API for repeatable reads and pinned revisions. ProfessionalWiki MediaWiki MCP Server is an optional research client; avoid credentials in the UI. Track article title, QID, revision, section, attribution, passage and permanent link. Resolve club aliases conservatively, queue ambiguous entities and subjective or conflicting claims, publish supported unambiguous claims. Include structured identity, people, moments and rivalries. Preserve references to official club/league evidence when available. Read the original parser before deciding what to reuse. Seed deterministic network-free automated tests plus a real-network smoke if available. Report limitations accurately.

## Integration boundary

Own new files league_import.py and related importer modules/tests and src/pack/LeagueImport.tsx. Export register_league_import(app, workspace, envfile, fetch_resource) and default React component LeagueImport accepting {project:string}. The lead will edit pack_server.py, src/pack/main.tsx, shared README and package static assets. Tell the lead the saved data contract for the fan chat and how to verify the importer. Use the Python venv path recorded inside /tmp/football-restore-latest (append /.venv/bin/python). Build/test in this repo. Leave commits and final packaging to the lead.
