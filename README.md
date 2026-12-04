# Football-AI v2

Pick a Premier League or Serie A club and talk to its supporter. The release includes both 20-club rosters for 2026–27. The matchday programme uses saved fixtures, confirmed results, standings and pinned club evidence. Select an underlined claim to open the underlying record. Returning to the same browser restores the club and draft. The server saves the conversation in its project.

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

For live fan replies set `OPENAI_API_KEY` on the server. Set `FOOTBALL_DATA_API` for automatic matchday refresh. The server can also read these from a local file selected by `FOOTBALL_DATA_ENV_FILE`. Luna uses medium reasoning, recent club conversation history and the selected match context. The server validates the reaction and source choices before sending them. Replies returned by the local fallback display **Offline fan**. Either response mode saves the wording and source references for replay.

The release snapshot contains the 2026–27 football-data.org rosters, fixtures, standings and selected imported Wikipedia evidence. Match and table checks use a 15-minute cache shared across supporters of each league. Failed checks keep the last successful observation and retry after a minute. The visitor’s time zone determines the matchday. Only provider-confirmed full-time rows display a final score.

## Develop and verify

With Node 22 and npm installed, run `npm ci` and `npm run build:release` to rebuild and package both entry points. Run `npm run dev` for Vite, with the API server on port 8000 for its development proxy. Install the Python project editable (`uv pip install --python .venv/bin/python -e ./files/pipeline`) when modifying backend code.

```sh
FOOTBALL_DATA_ENV_FILE=/dev/null .venv/bin/python -m pytest -rs files/pipeline/tests
FOOTBALL_DATA_ENV_FILE=/dev/null KG_RAG_CLI="$PWD/.venv/bin/kg-rag" ./node_modules/.bin/playwright test --workers=1
```

Unset provider keys for offline acceptance. Install Playwright Chromium or set `CHROMIUM_EXECUTABLE` to your Chromium binary. Set `MATCHDAY_SCREENSHOTS` to a directory to capture the four reference views at all three viewport widths. The browser suite creates disposable workspaces.

- [Release receipt and screenshots](release/verification.md)
- [Human acceptance walk-through](MANUAL-TESTING.md)
- [Football adapter and bundle schema](files/research/wiki-source-football.md)
- [Recovery baseline and provenance](files/research/recovery.md)

## Independent skills

[wiki-source](https://github.com/verbalogicproject-creator/wiki-source) produces revision-pinned schema 1 bundles and mixed-source schema 2 bundles and includes the read-only MediaWiki MCP distribution. This app pins its tested release and revision in `.wiki-source.json`. [pack-verify](https://github.com/verbalogicproject-creator/pack-verify) includes a verification MCP for checking expected edges and cited fan replay.

The programme photograph is distributed from [Unsplash](https://images.unsplash.com/photo-1522778119026-d647f0596c20). Club crests and roster fields come from football-data.org. Barlow Condensed and Source Serif 4 carry the SIL Open Font License in `src/assets/fonts/`. Each Wikipedia source sheet includes its revision, passage and attribution.
