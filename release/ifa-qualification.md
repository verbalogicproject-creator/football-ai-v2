# IFA 2026–27 qualification

The roster capture records IFA league 40, season 28 by team ID. Use `scripts/capture-ifa-wiki.py` with the batch's `wiki-input.json` to collect both Wikipedia pins for each club. `scripts/stage-ifa-qualification.py` checks the roster and paired Wikipedia identities, then compiles the reviewed evidence from the saved captures. It carries forward the original archived fixture and its half-time conflict.

Run from Football-AI with the project's virtual environment and the adjacent wiki-source package installed. The batch directory contains the reviewed manifest and source-binding receipts.

```powershell
$run = '.runtime/ifa-qualification/2026-27'
$candidate = "$run/staged/season-ifa.json"
.venv/Scripts/python.exe scripts/stage-ifa-qualification.py --root $run --reviewed "$run/batch-3/reviewed.json" --output "$run/rebuilt/season-ifa.json"
.venv/Scripts/python.exe scripts/qualify-ifa.py --pack $candidate --exam "$run/batch-3/frozen-with-blind.json" --output "$run/replay-check"
```

The machine gate requires 24 shared passes per club and at least 10 out of 12 independent passes in each language. It checks four fresh blind turns per club, all critical cases, and reopening of every returned citation. The independent review checks the answers and supporting passages before qualification. `summary.json` records counts, replay issues and transport retries. The runner binds results to the examined pack, exam and server code. Reuse an output directory to resume the same inputs.

Set the preview path before starting a separate server process. Open [the local supporter preview](http://127.0.0.1:8044/chat) and select the Israeli Premier League.

```powershell
$workspace = "$run/preview-check"
$env:FOOTBALL_PREVIEW_IFA_PACK = (Resolve-Path $candidate).Path
$env:FOOTBALL_DATA_ENV_FILE = Join-Path (Get-Location) "$workspace/offline-no-env"
.venv/Scripts/kg-rag.exe pack install football --workspace $workspace
.venv/Scripts/kg-rag.exe serve --workspace $workspace --port 8044
```

Each dated result cites the captured IFA schedule and match record. Where the score header conflicts with the schedule and named scorers, the preview gives both readings. Standings are pinned to the captured table and observation date and can be reopened from the answer.

The preview uses Luna when the server has an `OPENAI_API_KEY`. Set `FOOTBALL_LUNA_IPV4=1` on a host whose IPv6 route to the provider stalls. The local launcher at `.runtime/ifa-qualification/2026-27/serve-luna-preview.py` uses that setting on this workstation.
