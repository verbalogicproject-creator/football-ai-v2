# Five-seat Football-AI upgrade review

The council reviewed four implementation choices against nine pinned evidence items. All five seats returned accepted opinions. One Steelman response failed citation revision validation. Retrying that seat completed the review with six calls and preserved the other four opinions. The supplied evidence included the disposition of every recovered file, the exact forecast comparison and both frozen league checkpoints. The independent supporter questions stayed outside the packet. The staged editions improved after this review. The checkpoint scores in the opinions describe the evidence the councillors actually saw. [Proposal](football-council-proposal.json) · [Preset](football-council-preset.json) · [Full verdicts and evidence](football-council-report.json) · [Run journal](football-council-state.json)

| Seat | First recovery | Dialogue qualification | Prospective forecast | Shared skills |
|---|---|---|---|---|
| Data Grounding | Verify | Verify | Build | Verify |
| Adversarial | Build | Verify | Build | Verify |
| Steelman | Build | Build | Build | Verify |
| Paper to Code, mini pack | Build | Verify | Build | Verify |
| Reuse and Lateral Scout, mini pack | Build | Verify | Build | Verify |

**First recovery.** The seats converged on the behavior from `backend/conversation_intelligence.py`. Four favored building the restart-safe thread. Data Grounding asked us to establish what the current journal already restores. We exercised the existing chat API, recreated the app over the same workspace, switched to Dutch, and continued into the cup. That test passes with the native journal. The old in-memory session store adds no value to that case. The next independent evaluator should test ambiguous opponent or season changes and independently reopen the expected sources after restart. [Acceptance test](../files/pipeline/tests/test_recovery_matchday.py)

**Dialogue release.** Steelman favored developing the narrow evidence-linked slice while retaining editorial gates. The other four wanted qualification first. Shared questions had already hidden club-level regressions. We ran the individual critical questions and the shared suite on the same frozen edition and runtime. A supporter editor still owns publication. Changes made after inspecting any exam failure also need fresh questions for an independent estimate of generalization.

**Forecast.** Five seats approved a private, prospective three-way comparison. The report also shows a dependency-adjusted `VERIFY-FIRST` for this step because the proposal linked it to the broad inventory. The forecasting code and records made it independently executable. A pinned monthly Dixon–Coles matrix now shares fixture, observation and cutoff with served Elo and the earlier league-calibrated Elo trial. The private scorer pairs each challenger with the Elo forecast from the same receipt. A real pre-match capture and a simulated settled match test issuance and scoring. Future outcomes will determine predictive value. [Shadow fitter](../scripts/fit-forecast-challenger.py) · [Receipt implementation](../files/pipeline/kg_rag_pipeline/match_forecast.py) · [Scorer](../scripts/score-forecast-receipts.py)

**Framework transfer.** All five asked for a second independent use case. The read-only migration checks and dated-source replay have the clearest boundaries. The reusable parts are canonical source and record identity, observation time, a fresh verification, idempotency and correction history. Football-AI owns roster resolution, scoring rules, rivalry types and availability language. Two football clubs exercised the dated-claims prototype. A non-football pack remains the deciding test for a general framework claim. The old graph bridge and embeddings remain candidates until a matched-query comparison shows additional supported answers.

## Use the council again

Give the council a decision someone can take, a current entry point, a pre-change measurement, one counterexample and a test that would stop the change. Keep the branches independent unless one truly consumes another's output. Supply file identities and revisions along with a short excerpt explaining what was measured. Label historical experiments, live observations, simulated checks and manual approval separately. Send held-out materials only to the evaluator. Assign an owner and a deciding test to each accepted recommendation and record what the test actually changed.

Use the saved preset for the next build review. Update the proposal to reference new evidence with fresh digests and give the new run a new state path. Reuse the current journal to inspect this run.

```powershell
python ../../NLKE-Scientifix-council/council.py report --state release/football-council-state.json
python ../../NLKE-Scientifix-council/council.py preview --mode build --preset release/football-council-preset.json
```
