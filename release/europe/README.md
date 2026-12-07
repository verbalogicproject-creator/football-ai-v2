# European bilingual editions

The public pilot includes six clubs. Serie A, La Liga and Eredivisie league candidates are stored in `staging`. Each candidate binds a club to its football-data.org ID, reviewed Wikidata entity and both Wikipedia revisions. The research packets keep source-language passages, capture times, URLs, publisher names and revisions. Historical club archives use either a pinned revision, an archived document digest, or an explicitly labelled excerpt digest.

## Rebuild and verify

### League manifests and development queue

`edition-SA.json` pins the dated roster, reviewed club identities, approved source policies, languages and coverage requirements. Generate another manifest with `python scripts/league-edition.py manifest PD` and save its JSON output as a UTF-8 file. Review the pinned identities and source policy before using it. `python scripts/league-edition.py queue SA --manifest release/europe/edition-SA.json` reports uncovered subjects, current shared-replay failures and diagnosis routes; it does not fetch sources or invoke models. An input hash change requires a new manifest. Replay failures remain unclassified until evidence has been reviewed. A diagnosis is usable only while its candidate, runtime, frozen holdout and source inputs match; otherwise the queue requests a fresh evaluation. A queued evaluation may require model calls and is not run automatically.

The four reviewed diagnostic causes route to sourcing, retrieval evaluation, ranking evaluation, and answer-construction tests. Re-running a queue never replaces the independent holdout, source-reopening, Premier League compatibility or genuine supporter gates. See [the development receipt](development-routing.md) for the historical Serie A counts and their limits.

### Local multilingual retrieval

The matched Serie A and La Liga trials include the frozen questions, answer grades, model settings, and commands to rebuild the per-league index. [Retrieval scorecard](retrieval-scorecard.md)

### Cookbook ranking evaluation

From Football-AI, run `.runtime/sqlite-qa/Scripts/python.exe scripts/evaluate-cookbook-ranking.py --output release/europe/cookbook-ranking.json`. This optional research command reads the sibling kg-rag-cookbook checkout and requires httpx 0.28.1 in the project interpreter. Supply `--cookbook PATH` for another checkout. The default run uses the recorded candidate order without inference. For a paired local trial, supply `--endpoint http://127.0.0.1:PORT/v1/rerank` for each running model instance and pass its advertised identifier with `--model`. Use a distinct output path to retain earlier comparisons.

The baseline uses the cookbook's reciprocal-rank metric on support-known questions. A multi-passage answer can require more than the first relevant passage. The model comparison therefore measures the rank at which the entire previously judged evidence set becomes available, using twelve historical turns selected by hashed ID across the six league/language combinations. This small comparison measures source ordering and end-to-end reranker call time. The league release gate still grades the actual served answer.

### Project SQLite runtime on Windows x64

Run `python scripts/setup-project-sqlite.py` from Football-AI with the existing Python 3.14 research environment installed. It creates `.runtime/sqlite-qa`, verifies the official SQLite download digest and checks the DLL version from the new interpreter. It reuses the research environment’s Python packages and pins the optional NumPy test dependency. Use the resulting interpreter for workers, tests and the server.

```powershell
$python = ".runtime/sqlite-qa/Scripts/python.exe"
$env:FOOTBALL_PROJECT_JOURNAL_WAL = "1"
& $python -m kg_rag_pipeline.cli pack install football --workspace .runtime/europe-sqlite-preview
& $python -m kg_rag_pipeline.cli serve --workspace .runtime/europe-sqlite-preview --port 8040
```

The flag enables WAL for mutable project journals. SQLite persists the selected journal mode. For a rollback on a migrated project, stop its server and workers, take an online SQLite backup, run `PRAGMA wal_checkpoint(TRUNCATE)` and then `PRAGMA journal_mode=DELETE` on each journal with the patched interpreter. Verify the returned mode before starting the previous environment with the flag unset. The prior pilot workspace uses a separate directory.

Three paired trials on copies of the supporter pilot journal measured read p95 of 6.6–7.0 ms with WAL and 47–126 ms with the prior mode. Writes reached 1.5–1.6 ms and 8.9–18.4 ms respectively. Both modes preserved all events and five saved conversation turns. The server reopened all three distinct citations from a restored copy over HTTP. [Raw measurements](sqlite-journal-trial.json)

A separate application trial exercised 192 HTTP requests across the same six runs, with concurrent supporter chats, committed CSV imports and project reads. All returned 200. Chat p95 measured 50–55 ms with WAL and 91–102 ms with the prior mode. Reads improved in each pair. Import latency varied across runs. [Application measurements](sqlite-http-trial.json)

Run these commands from Football-AI in its development Python environment. The Python server packages the three pilot files and the compressed matchday feed. Build the frontend with `npm run build:release` after changing it.

```sh
python scripts/build-europe-matchday.py
python scripts/build-europe-archive.py
python scripts/build-europe-pilot.py
python scripts/stage-europe.py SA PD DED
python scripts/examine-europe.py SA PD DED
python scripts/replay-europe-lifecycle.py SA PD DED
python scripts/qualify-europe-holdout.py replay SA PD DED
python scripts/report-europe.py
python scripts/release-europe.py audit SA
```

To compile a full primary archive from the pinned sources, use the sibling wiki-source checkout. This example builds the Italian edition. For Spain use PD and es, for the Netherlands DED and nl. The shared state directory caches source reads and enforces provider throttling.

```sh
python scripts/research-league.py SA --season 2026 --edition pilot-2026-27 --roster files/research/europe/observations/SA-teams.json --languages en,it --crosswalk files/research/europe/SA-identities.json --sources files/research/europe/SA-sources.json --state .runtime/europe-wiki --output files/research/europe/research-SA.json.gz --archive-output files/research/europe/archive-SA.json.gz
```

Run `python scripts/produce-europe.py SA PD DED` after the six-packet benchmark. Three Terra researchers take one whole club at a time. A separate reviewer receives the cited passages and proposed stories. The queue saves the original draft, reviewer corrections, accepted stories, token usage and elapsed time under `production`. Repeating the command resumes completed work. The archive coverage report counts distinct subjects, records gaps and estimates remaining worker minutes from measured accepted stories. Parallel wall time depends on the review queue and source collection.

The shared behavior regression exercises 24 turns per club through the same HTTP handlers as the supporter UI and reopens the source records. A separate source-based holdout contains 1,392 independently authored questions from the three rosters. Both cover all clubs in both languages. Release requires at least 10/12 correct in each language for each club and all critical checks. First-wave diagnostic receipts are preserved separately from full league qualification.

## Additional historical sources

The optional local importer reads the supplied database in read-only mode. Run `python scripts/import-europe-datasets.py --datasets PATH` to regenerate the extracts in the research environment. Its manifest pins the input file hashes, capture time, reviewed club identities and Wikidata revisions. The 7,901 historical match rows cover 52 current clubs between 2008-09 and 2015-16. The 696 selected player-season rows cover all 58 clubs. These records corroborate a game's score or a player's season. The research reviewer still requires a historical account to support claims about what a victory or player meant to the club. Current league membership, form and standings come from the dated football-data.org observations.

After the archive, exam, regression and supporter gates pass, `python scripts/release-europe.py activate SA` installs the checksummed candidate. Restart the server to load it. PD follows SA and DED follows PD. The previous edition remains available with `python scripts/release-europe.py rollback SA`. Saved conversation receipts retain the original passages.

## Records

- [Gemini club assignments and staged Serie A results](serie-a-gemini-qualification.md)
- [Serie A club qualification and remaining gaps](club-qualification.md)
- [Measured pilot production rate and league qualification](measurements.md)
- [Model-by-role results, client crossover and bounded evidence lookups](benchmark/README.md)
- [Serie A archive coverage](staging/SA/coverage.json) · [conversation replay](staging/SA/replay.json)
- [La Liga archive coverage](staging/PD/coverage.json) · [conversation replay](staging/PD/replay.json)
- [Eredivisie archive coverage](staging/DED/coverage.json) · [conversation replay](staging/DED/replay.json)
- [Local-language interview prompts and supporter groups](supporter-sessions.md)
