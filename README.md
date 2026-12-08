# Football-AI v2

Pick a club and talk to its supporter. The programme offers the 2026–27 Premier League and Serie A rosters, Spanish and Dutch bilingual pilots, and the Israeli Premier League pilot. The matchday programme uses saved fixtures, confirmed results, standings and pinned club evidence. Select an underlined claim to open the underlying record. Returning to the same browser restores the club and draft. The server saves the conversation in its project.

Bournemouth, Liverpool and Everton supporters also remember club legends, cup ties and matchday traditions. Try “Who’s our greatest ever?” followed by “What made him special?” or “What do we sing?” followed by “When would I hear it?” [Stories, sources and coverage](release/supporter-history.md)

## Run locally

Use Python 3.12 and uv. The Python package includes the compiled supporter app and pack tools.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r files/requirements.lock ./files/pipeline
.venv/bin/kg-rag pack install football --workspace .runtime/match-workspace
.venv/bin/kg-rag serve --workspace .runtime/match-workspace --port 8027
```

Open [the supporter programme](http://127.0.0.1:8027/) or [the knowledge pack](http://127.0.0.1:8027/pack/). `/chat` opens the saved thread. `/la-liga-chat` opens the shared picker. Add `?project=trial` to either entry point for an isolated project. Ask, Explore, Leagues, CSV imports and reversible corrections live in the pack. To recover the original pack project with its additional saved Premier League observations, copy `files/workspace` to a new workspace directory and serve that copy.

Set `FOOTBALL_PACK_VERIFY=1` before starting the loopback server to show **Verification** in the knowledge pack. It reads a receipt for the selected project from `verification/<project>.json` beneath the served workspace. [Pack-verify's receipt command](../pack-verify/README.md#review-fixtures-and-receipts) creates this file. Receipts older than seven days or bound to a different installed manifest are marked stale. Review and reversals still use the existing Corrections view.

For live fan replies set `OPENAI_API_KEY` on the server. Set `FOOTBALL_DATA_API` for automatic matchday refresh. The server can also read these from a local file selected by `FOOTBALL_DATA_ENV_FILE`. Luna uses medium reasoning, recent club conversation history and the selected match context. The server validates the reaction and source choices before sending them. Replies returned by the local fallback display **Offline fan**. Either response mode saves the wording and source references for replay.

Set `FOOTBALL_BILINGUAL_LUNA=1` to add a live Luna reaction in bilingual supporter chat. The app keeps the complete reviewed answer and its citations alongside the reaction.

The release snapshot contains the 2026–27 football-data.org rosters, fixtures, standings and selected imported Wikipedia evidence. Match and table checks use a 15-minute cache shared across supporters of each league. Failed checks keep the last successful observation and retry after a minute. The visitor’s time zone determines the matchday. Only provider-confirmed full-time rows display a final score.

## Develop and verify

### Bilingual European pilot

Open the supporter picker and choose Milan or Genoa for Italian, Sevilla or Racing Santander for Spanish, or Ajax or Telstar for Dutch. Open **Club history questions** to see prompts in both languages. With Milan, try “Quale Maldini alzò la nostra prima Coppa dei Campioni?” followed by “Tell me more”. Open a highlighted answer to read its original passage.

The pilot uses the captured 2026–27 football-data.org season. Each source packet and answer key has a frozen digest. Full-league candidates, exam results and the NVIDIA comparison are recorded separately. [Research and release commands](release/europe/README.md) · [Model and client scorecard](release/europe/benchmark/README.md) · [Supporter session guide](release/europe/supporter-sessions.md)

### Research club history

On Python 3.11+ install the adjacent NLKE Workbench in the football server environment with `python -m pip install -e ../../nlke-workbench` from this checkout to enable the qualified English Premier League fallback. Exact reviewed questions run first. On a miss the server searches the original excerpts and their structural fields. Set `NLKE_EVIDENCE_FALLBACK=off` before starting the server to roll back, or `raw` to compare searching the excerpts alone. The other leagues keep their existing routes.

Run `python scripts/verify-evidence-lifecycle.py` from the research environment for the corrected fixture and wiki-revision replay. The workspace's pack-verify checkout contains the paired holdout results in `exams/README.md`.

All 20 clubs in the 2026–27 Premier League edition have six linked stories about identity, grounds, legends, rivalries, defining matches and turning points. Pick Fulham and ask “What happened that night we beat Juventus?”, then “How far did we get after that?” Select either answer to see the passage behind it. “Tell me about a club legend” followed by “Tell me more” works across the roster. [Per-club results, example conversations and reproducible pack build](release/enrichment/README.md)

The bundled Premier League edition answers questions offline for all 20 clubs in the 2026–27 roster. Open **Club history questions** in a supporter conversation to see examples for that club. With Manchester United, ask “Who were the Busby Babes?”, then “What did they win?” and “Who else was in that team?”. Select each answer to reopen its pinned passage.

For a question outside the edition, enter it and select **Research this**. Install the adjacent wiki-source checkout in the server environment with `python -m pip install ../wiki-source`. A successful lookup saves the cited answer in the active project for subsequent offline use. A search that finds insufficient evidence returns a gap. Wikipedia provides the default sources. Google discovery uses the server environment variables `GOOGLE_SEARCH_API_KEY` and `GOOGLE_SEARCH_ENGINE_ID`.

To build another edition from a saved season roster, run the league script from this directory. The same state directory resumes pinned reads. Supply a new `--edition` for a new snapshot or `--titles` for reviewed provider-ID-to-title mappings. Use `--club 66` to enrich only Manchester United in an existing complete release.

```sh
python scripts/research-league.py PL --edition 2026-27 --state .runtime/wiki-research --output files/pipeline/kg_rag_pipeline/packs/football/research-PL.json.gz
```

Each supporter turn saves the selected club, computed mood, source references and guard decision. For a season supporter, a confirmed result on the visitor's local matchday can change the mood. Select **Matchday mood** to open that fixture. Historical evidence stays available for the question and follow-ups. The guard screens retrieved passages and saved history before they reach the voice model, and the same checks apply to instant and streamed replies. [Persona architecture](https://github.com/verbalogicproject-creator/NLKE-4D-persona-secured-RAG-creation-architecture/tree/61ec0f533575788a08cadb952a3bf9395b60f896)

### Italian, Spanish and Dutch supporter pilots

Choose AC Milan, Genoa, Sevilla, Racing de Santander, Ajax or Telstar in the club picker. Enter one of the bilingual club history questions, then switch languages for the follow-up. For example, ask Milan “Which Maldini lifted our first European Cup?” and then “Dimmi di più”. Each answer links to its original passage. Asking about the club’s other names opens its reviewed Wikidata identity and provider roster. **Matchday mood** shows the result, recent form, table and any documented derby or current news that contributed to the supporter’s reaction.

For a specific historical detail, try “Who designed the Milanello mascot?” followed by “In italiano”. The offline reader searches the selected club’s archived sections, people, opponents and dates. The source sheet opens the full original passage, revision and attribution. A supported language switch retains the first citation and adds the corresponding passage. When the sources are ambiguous or lack a matching translation, the supporter says so. For league fixtures from 2008/09 through 2015/16, ask for an opponent and season, such as “What was Genoa’s home result against Inter in 2011/12?” The receipt includes the match date, teams, score, original SQLite match ID and dataset fingerprint. Clubs absent from that league extract return a coverage note. Rebuild both packaged archives from the pinned league and supplement captures with `python scripts/build-europe-archive.py`.

An editor can import reviewed bulletins into a running server project using the adjacent wiki-source research package. Each entry in the input JSON supplies the season-scoped club ID, stable bulletin ID, subject, publication time, event kind, mood contribution, two renderings and an exact excerpt from an approved official publisher. Reuse the same cache and edition to replay a captured source. Give a later bulletin, including a return to availability, its own ID and the same subject. Date-only publications also specify the publisher’s timezone. The importer uses the end of that local day for ordering.

```sh
kg-rag pack bulletin --workspace .runtime/match-workspace --project trial --input files/research/europe/club-bulletins.json --cache .runtime/europe-wiki --edition bulletins-2026-12-06
```

The next message in that project uses the new evidence. Availability reports expire at the next recorded match or newer bulletin. Transfers and management announcements contribute for seven days. A dated question can still reopen an expired report. Clubs without a current confirmed bulletin say so and calculate mood from the other cited inputs. The shipped December snapshot includes Milan’s leadership appointment, Racing’s medical bulletin and Ajax’s historical injury report. [Pilot sources, verification and release status](release/europe/README.md)

### Israeli Premier League pilot

Select Maccabi Haifa or Beitar Jerusalem. Ask “מתי זכינו באליפות הראשונה?” and follow up with “Who coached that side?”. The supporter uses the language of the latest question. Both clubs share the archived December 2 fixture. “Which of our scorers came off the bench?” resolves the selected club. The half-time question opens the conflicting summary and timeline records. Live league standings and fixture refresh are outside the pinned edition.

The season manifest supplies IFA team IDs, English and Hebrew article revisions and reviewed bilingual names. The compiler checks both Wikipedia pages against the same Wikidata identity. It extracts club infobox fields, history sections and first-title evidence, and indexes the official match capture. Run from Football-AI with the adjacent wiki-source package installed.

```sh
python scripts/build-season-pilot.py files/research/ifa/season.json --cache .runtime/ifa --output files/pipeline/kg_rag_pipeline/packs/football/season-ifa.json
```

Published passages use content-addressed references. Rebuilding from the same pins is repeatable. An explicit **Research this** request can use the configured model to find and verify a further answer in the club's pinned historical passages. Answers found this way are saved per project, supporter, question and focus. [Season manifest](files/research/ifa/season.json) · [Official fixture](https://www.football.org.il/en/leagues/games/game/?game_id=1120642&season_id=-1)

The 2026–27 qualification uses the IFA league 40, season 28 roster. Its source captures, private exams, grading and candidate packs live under `.runtime/ifa-qualification/2026-27/`. The qualification runner sends each turn through the supporter API, reopens the resulting citations and preserves conversations for language-switch checks. [IFA replay and preview commands](release/ifa-qualification.md)

With a server-side `OPENAI_API_KEY`, the Israeli supporters use Luna for casual conversation in Hebrew and English. For football questions, the reviewed answer and its citations stay together with any Luna reaction. Greetings and common small talk also work offline.

The preview can load a supporter library with club voices, dated squads and coaches, stories about the club and city, and sourced match records. A fan can return to a story after other topics in the same conversation. [Supporter library build and replay](release/ifa-supporter-library.md)

### Build and test

With Node 22 and npm installed, run `npm ci` and `npm run build:release` to rebuild and package both entry points. Run `npm run dev` for Vite, with the API server on port 8000 for its development proxy. Install the Python project editable (`uv pip install --python .venv/bin/python -e ./files/pipeline`) when modifying backend code.

```sh
FOOTBALL_DATA_ENV_FILE=/dev/null .venv/bin/python -m pytest -rs files/pipeline/tests
FOOTBALL_DATA_ENV_FILE=/dev/null KG_RAG_CLI="$PWD/.venv/bin/kg-rag" ./node_modules/.bin/playwright test --workers=1
```

Unset provider keys for offline acceptance. Install Playwright Chromium or set `CHROMIUM_EXECUTABLE` to your Chromium binary. Set `MATCHDAY_SCREENSHOTS` to a directory to capture the four reference views at all three viewport widths. The browser suite creates disposable workspaces.

- [Release receipt and screenshots](release/verification.md)
- [Human acceptance walk-through](MANUAL-TESTING.md)
- [Frozen two-fixture exam](release/football-fixtures-v1.json) contains the original match_history rows, the release tag, the archive SHA-256, and four questions with independent evidence keys. Run `python -m pytest files/pipeline/tests/test_football_pack.py -k frozen_reference` from this checkout to replay it through Ask and reopen the source rows offline. NLKE can install the same JSON file directly.
- [Approved recovery and verification workflow](release/evolved-status.md#approved-adoption) links the paired retrieval gate and the deterministic fixture and source revision replay.
- [108-file integration and release checks](release/approved-108-implementation.md) records the staged implementation, verification results, and rollback points.
- [Football adapter and bundle schema](files/research/wiki-source-football.md)
- [Recovery baseline and provenance](files/research/recovery.md)

## Recovered Soccer-AI pilot

Read the [current work and remaining decisions](release/recovery-status.md), [file-by-file adoption report](release/soccer-ai-adoption.md), and [five-seat council review](release/football-council-review.md). The local research task uses the default project in `.runtime/match-workspace`. A human editor reviews discovered publications before the supporter can cite a new claim. Run these from Football-AI with its installed Python environment and the local wiki-source checkout installed editable.

```powershell
python scripts/daily-football-research.py --workspace .runtime/match-workspace pending
python scripts/daily-football-research.py --workspace .runtime/match-workspace discover
python scripts/score-forecast-receipts.py .runtime/match-workspace/projects/default.sqlite
```

For a reviewed lead, use `approve LEAD_KEY reviewed.json` in place of `pending`, or `dismiss LEAD_KEY`. The reviewed row uses the existing bulletin import schema plus a resolved status and, for a fixture-scoped absence, its provider fixture ID. The review reopens the captured passage. The scheduled discovery runs at 06:00 UTC and reports partial publisher failures even when other clubs succeed.

To try the qualified candidate in a separate preview workspace, set the edition directory for this shell and use the existing server. Ask Twente “Who did Twente beat to win the title?”, then “In het Nederlands”. The regular server uses its packaged edition by default. [Pilot dialogues and reopened sources](release/europe/staging/soccer-recovery/pilot-dialogue.json)

```powershell
$env:FOOTBALL_PREVIEW_EDITIONS=(Resolve-Path release/europe/staging/soccer-recovery).Path
kg-rag pack install football --workspace .runtime/supporter-preview
kg-rag serve --workspace .runtime/supporter-preview --port 8028
```

The captured December forecast fit serves only in its cutoff month. To prepare another monthly fit, stage updated, complete source captures, retain the previous release and verify its input hashes. In the forecast research environment with `penaltyblog==1.13.2`, run `scripts/evaluate-forecasts.py --as-of YYYY-MM-01` and `scripts/fit-forecast-challenger.py` from the staged checkout. The evaluation script currently enumerates 2022 through 2026 seasons. Extending the season horizon and scheduling subsequent model releases remain maintenance work.

## Independent skills

[wiki-source](https://github.com/verbalogicproject-creator/wiki-source) produces revision-pinned schema 1 bundles and mixed-source schema 2 bundles and includes the read-only MediaWiki MCP distribution. This app pins its tested release and revision in `.wiki-source.json`. [pack-verify](https://github.com/verbalogicproject-creator/pack-verify) includes a verification MCP for checking expected edges and cited fan replay.

The programme photograph is distributed from [Unsplash](https://images.unsplash.com/photo-1522778119026-d647f0596c20). Club crests and roster fields come from football-data.org. Barlow Condensed and Source Serif 4 carry the SIL Open Font License in `src/assets/fonts/`. Each Wikipedia source sheet includes its revision, passage and attribution.
