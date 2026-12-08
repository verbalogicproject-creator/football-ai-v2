# IFA supporter library

Each club directory in `files/research/ifa-library/` contains four YAML files. `profile.yaml` describes the supporter voice, `people.yaml` contains dated squads and coaches alongside legends, `stories.yaml` holds reviewed club and city stories, and `matches.yaml` stores dated results and rivalry records. Each story beat identifies the exact saved source. A later edition can update the records while old conversations retain their citation snapshots.

The local edition uses official IFA match and staff records, club or UEFA squad publications where available, and the revision-pinned histories already checked against IFA club IDs. Squad wording identifies the edition's observation date and any explicitly stated squad date. Hapoel Haifa's pinned squad is dated August 2026. The recovered Soccer-AI project supplied the approach to persona, vocabulary, and rivalry. Its seeded database was reviewed separately. The European match archive is for later European additions.

Build from the Football-AI checkout with the virtual environment and npm dependencies installed.

```powershell
$run = '.runtime/ifa-qualification/2026-27'
.venv/Scripts/python.exe scripts/build-ifa-library.py --yaml files/research/ifa-library --sources "$run/sources" --pack "$run/staged-dialogue/season-ifa.json" --output "$run/club-library.sqlite"
$env:FOOTBALL_SUPPORTER_LIBRARY = (Resolve-Path "$run/club-library.sqlite").Path
.venv/Scripts/python.exe "$run/serve-luna-preview.py"
```

The librarian resolves stories and results by club before presenting bilingual evidence to the existing chat route. The journal remembers the story and the last beat in the thread. Luna receives the selected profile, six recent turns, and up to three relevant older user messages. The model treats those messages as conversational context. Football claims and citations come from the selected records. **Research this** can ask Luna to locate evidence in the club's wider pinned material.

For the live Tel Aviv acceptance run, use `scripts/verify-ifa-library.py` and an isolated output directory. The run sends 20 turns per club through the local API, reopens source sheets, and checks conversation recovery after a detour into everyday chat. The existing `scripts/qualify-ifa.py` records the library digest when it is enabled.
