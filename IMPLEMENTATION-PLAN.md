# Football-AI implementation plan

## Phase 0 — One canonical recovery baseline

Use this existing Football-ai Git repository. Keep the original React project at the root. Collect first-party code, datasets, SQL, research, parser sources and a consistent offline workspace under files. Index origin and SHA-256, pin external dependencies, exclude credentials, commit locally, and restore into a fresh clone. The acceptance check builds both React entry points, installs the Python pack, answers a saved fixture question and opens the source row. Preserve subsequent prototypes on a separate branch until their acceptance tests pass.

## Phase 1 — Recover fan behavior

Inventory original routes, data, tests and frontend consumers. Reconcile club identities, the analyst persona and season rosters. Trace the recent-form and match-result mood paths separately, including table context, rivalry, authored language and conversation memory. Replay Liverpool and Everton discussing one derby; inspect the same fixture through both fan perspectives. Label reconstructed rules and missing modules.

### Conversational fan voice

Use gpt-6-luna with medium reasoning for fan chat. The project supplies retrieved evidence, club voice, mood and recent turns. Apply the recovered regional Z-axis separately from club vocabulary. Liverpool and Everton share Scouse, while their loyalties and expressions stay club-specific. Use neutral English where the mapping is unknown. Luna contributes personal reactions and selects cited facts. Validate its reaction and assemble the factual part from stored rows. Keep direct Ask offline and fall back to the saved fan response on provider failure. Test a live conversation, a follow-up, incorrect citations and offline behavior.

## Phase 2 — Reusable league ingestion

Add league, choose season, import, review exceptions. Use stable provider IDs, Wikidata identities and Wikipedia revision-pinned passages for club identity, people, great moments and rivalries. Publish directly supported unambiguous facts; route conflicts and subjective claims to review. Preserve attribution, refresh history, corrections, retry progress, and batch undo. Use the recovered archive, official-source references and StatsBomb where coverage permits. Sol owns the importer in parallel; its handoff is in Sol-wikipedia-mcp-context.md.

## Phase 3 — React Flow KG-RAG visualization

Extend the existing Explore tab. Start from a club, filter labeled relationships and follow a rival, match, legend, or moment. Select an edge to open its exact evidence row or Wikipedia revision and passage. From an answer, open a graph of the question, retrieved claims and cited sources. Keep the graph scoped to the selected project. Verify keyboard navigation, phone layout and refreshed or reversed imports.

## Phase 4 — Prove portability and restore

Independently vary the previous result, standings and opponent. Compare both clubs, inspect citations, and replay a saved conversation. A second person should be able to import La Liga, follow a rivalry in the graph and answer a new question without code edits. Reuse that workflow for Serie A and the Eredivisie. Test duplicate and interrupted imports, conflict review, correction, undo, export and clean-clone restore.

## Release handoff

| Work | Implemented | Remaining evidence or human check |
| --- | --- | --- |
| Canonical restore | Baseline 90113dd, input inventory, locked dependencies, Python pack, both React entry points. | The complete original backend source still has gaps listed in files/research/recovery.md. |
| Fan behavior | Recovered club identities and regional language, season-derived club selection, two derby perspectives, project conversation replay, optional Luna medium. | Evaluate voice quality in conversation. Clubs without an authored regional mapping use neutral English. A historical standings-to-mood weighting remains unverified. |
| League and Wikipedia | Season membership, pinned Wikipedia passages, resumable league imports, resolved bundle identities, per-claim review, reversals and project citations. Standalone wiki-source 0.1.0 has its own Git history and exports version 1 bundles. | Confirm a second person can do the import. Optional MCP discovery is documented. The standard MediaWiki reader is the validated acquisition path. No StatsBomb feed is integrated in this release. |
| Explore | React Flow club relationships and question-to-source graphs, with keyboard-accessible evidence and follow buttons. | Check readability on the user's phone with a full-size project. |
| Portability | Automated project isolation, independent result/table/opponent changes, Python/browser tests and standalone non-football export. | Run MANUAL-TESTING.md for the second-person customization and league expansion trials. |
