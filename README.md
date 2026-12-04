# Football-AI

The original React application lives in src. The offline football pack uses src/pack and the backend in files/pipeline. The immutable recovery snapshot and its source checksums are indexed in files/inventory.json. files/legacy contains recovered parser source and handoffs. The original complete persona_bridge.py, live_football_provider.py, unified graph and behavioral suite are still unverified.

## Restore the football pack

Use Python 3.12, uv, Node 22 and npm. From the repository root:

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r files/requirements.lock ./files/pipeline
npm ci
npm run build
npm run build:pack
mkdir -p .runtime
cp -R files/workspace .runtime/match-workspace
.venv/bin/kg-rag serve --workspace .runtime/match-workspace
```

Open http://127.0.0.1:8000. Ask who Arsenal play next and inspect the source. Copy the workspace once per restore. For a new empty project install the football pack with the kg-rag pack install command. Set FOOTBALL_DATA_API in the server environment for manual syncs. The original React development server uses VITE_API_URL for its original API contracts.

Fan chat uses the OpenAI Responses API with gpt-6-luna and medium reasoning. Set OPENAI_API_KEY in the server environment or point FOOTBALL_DATA_ENV_FILE at your server-side .env. A fan turn sends the question, up to six previous turns, club voice and retrieved facts. Luna writes a reaction and selects source rows. A second Luna check validates the reaction before display. Retrieval, missing credentials, provider errors and rejected replies retain the offline fan response. The Ask tab always runs locally.

Regional language uses the original six profile groups documented in the recovered user guide and portfolio. Liverpool and Everton share Scouse phrasing while retaining separate club vocabularies. New clubs default to neutral English until a regional profile is mapped.

## Verify the recovery

The baseline commit is 90113dd. Its original file checksums and provenance are in files/inventory.json. The inventory describes recovered input bytes; later adaptations are tracked in Git. The 64 recovered API descriptions and remaining gaps are in files/research/recovery.md. See IMPLEMENTATION-PLAN.md for milestones.

Run the backend suite with `.venv/bin/python -m pytest files/pipeline/tests`. The shipped React Flow graph is available in the pack's Explore tab. Fans, Explore, Leagues and the version 1 Wikipedia bundle adapter ship together. See the [manual acceptance walk-through](MANUAL-TESTING.md) and [football sourcing guide](files/research/wiki-source-football.md).

## Source a club with the wiki-source skill

The standalone wiki-source repository releases the skill independently. This consumer pins version 0.1.0 in `.wiki-source.json`. From the skill checkout run `python3 install.py`, start a fresh Codex session in Football-ai, and use `$wiki-source Barcelona current players, rivals and stadium`. The configuration selects the default local project. For a different project, change the project field before starting the job. The built-in Leagues tab also works independently.

The Python package ships its own built copy of the pack UI. After editing src/pack, run `npm run build:pack` and copy the generated index and referenced assets from dist-pack into files/pipeline/kg_rag_pipeline/pack_ui before rebuilding the Python package.
