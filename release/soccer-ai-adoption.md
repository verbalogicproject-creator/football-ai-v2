# Soccer-AI recovery and forecast engineering review

## Decisions

Use the native Football-AI project journal, roster IDs, source sheets and chat routes. The highest-value recovery is the original experiment design and the football-specific behavior it exposes. A predictor with replayable inputs can be tested even after its original server disappears. A historical fact needs both a match identity and evidence for the explanation. A dated availability update needs a separate verification time to reconstruct what a supporter could have known.

The audit compiled all **68** inventoried Python files. It identified **223** functions beginning with `test_`. In an isolated copy, **22** predictor checks passed (imports, score probabilities, integration and regression) and **58** graph, retrieval, data-coverage and migration checks passed. These are 80 executed tests. Some other functions drive interactive tests, require the original service, or take tuning arguments. The static count measures discovery coverage. The tests cover different database fixtures and none establishes forecast accuracy on its own. [File and database audit](../files/research/soccer-recovery-check.json) · [Original inventory](../files/research/soccer-ai-recovery-inventory.json)

### Workflow lessons

* **Measure duplicate work before migrating.** The read-only key comparison found 230,557 matching match IDs and zero added, removed or changed rows. Two databases matched existing files byte for byte, and two similarly named originals were empty. Two other databases contain distinct records. Copying the whole folder would have introduced empty alternatives and duplicated the biggest asset.
* **Enforce the original test's actual failure signal.** The legacy hybrid-intent function prints a score and returns a Boolean. A plain pytest function returning `False` can generate a warning. The isolated replay treated a returned `False` as an assertion failure. Promote checks with independently expected source IDs, explicit assertions and a negative control.
* **Use recorded predictions to separate recovery from improvement.** Running `run_backtest(SAMPLE_RESULTS_2024_25)` reproduced all 70 saved match-log dictionaries, including the individual probabilities. The original predictor database contained zero saved forecasts and zero outcomes. The JSON log, the sample fixtures and the rating initializer are the reproducibility dependencies.
* **Audit the training query before paying for a backtest.** The legacy Poisson fitter selects E0 rows after January 2023 without an upper date bound. Its backtest scores fixtures within that interval. The aggregate can include the evaluated match and later matches. The historical oracle also groups head-to-head outcomes without a forecast cutoff. Their reported scores cannot select the live model.
* **Keep reusable verification separate from football interpretation.** A source document hash, dated excerpt, supersession link and as-of replay transfer across domains. A Derby dell’Emilia interpretation, player availability status and score-model coefficient belong in Football-AI. [Optimization log](../optimization-log.md)

## Predictor findings

The reconstructed baseline picked 41 home wins and 29 away wins. Actual outcomes were 28 home wins, 16 draws and 26 away wins. It got **41/70 right**, with **0/16 draw recall**. Draw precision is undefined because it made zero draw picks. Individual draw probabilities ranged from 15.0% to 27.8%. It expected 13.05 draws across the sample and saw 16. Seventy selected fixtures allow replication, with limited precision for judging calibration. The older portfolio's 53.9% accuracy and 50% draw precision describe a separate Dixon–Coles/bookmaker experiment. Its row-level pre-match prices and prediction receipts were unavailable in the recovered predictor store. [Original implementation](../../../soccer-AI/backend/predictor/backtest_ratings.py) · [Saved predictions](../../../soccer-AI/backend/predictor/backtest_results.json) · [Portfolio](../files/research/Football-AI-portfolio.md)

### Sol's comparison, executed

We used the four model families in the approved research. Each calendar month uses the preceding 730 days of finished results, ending before the first day of that month. This excludes even same-day results from the information used for a fixture. Two Elo update rates and two exponential time decay values were compared on **2024/25**. Parameters were fixed for the **2025/26** final comparison. The published historical files reconstruct results by match date. They do not contain historical arrival times for later corrections. Prospective receipts supply those timestamps going forward.

* League frequency uses league-specific outcome counts with one pseudo-count per class.
* Elo updates both teams from each prior result with a 65-point home advantage. Promoted or unseen teams start at the league rating. Draw probability falls as the pre-match strengths separate.
* Independent Poisson estimates team attack, defence and home advantage with `penaltyblog`. Its score matrix supplies the three outcome probabilities.
* Time-weighted Dixon–Coles uses the same interface and alters the low-score cells. Unseen goal-model teams use league frequency. A Dutch **validation** fit generated a negative score-grid cell. The explicit numerical fallback uses frequency for that fixture and counts it. It preserves identical evaluation fixtures. No held-out Dutch result had been scored when this validation failure was found.

All four models scored all **1,066** fixtures. Lower log loss and Brier are better. Brier is the sum of squared errors across the three probabilities, averaged over matches. Each cell below gives log loss / Brier.

| League | Matches | Frequency | Elo | Poisson | Dixon–Coles |
|---|---:|---:|---:|---:|---:|
| Premier League | 380 | 1.0826 / .6553 | 1.0364 / .6206 | 1.0317 / .6194 | **1.0296 / .6185** |
| Serie A | 380 | 1.0892 / .6605 | 1.0117 / .6044 | 1.0021 / .5984 | **.9993 / .5964** |
| Eredivisie | 306 | 1.0716 / .6480 | .9987 / .5940 | .9789 / .5841 | **.9783 / .5840** |

**Dixon–Coles had the best measured overall probability scores in all three leagues. Elo was the simplest qualifying model in all three**, which determines the experimental preview under the approved launch rule. Paired week-block bootstrap intervals for Elo minus frequency log loss were PL [−.0710, −.0184], SA [−.1079, −.0411], DED [−.1055, −.0398]. These are historical uncertainty estimates conditional on one held-out season. They do not establish future superiority or profitability. [Executable comparison](../scripts/evaluate-forecasts.py) · [Scores, bins, parameters, model matrices and input hashes](../files/pipeline/kg_rag_pipeline/packs/football/forecast-models.json) · [Evaluation approach from Sol’s research](https://pena.lt/y/2025/03/10/which-model-should-you-use-to-predict-football-matches/)

### Draws

We fitted one league-specific draw log-odds intercept on predictions for the preceding season. At inference, multiply the draw probability by the learned factor and renormalize all three probabilities while preserving the home-to-away odds ratio. This follow-up experiment was designed after viewing the original model comparison. Treat its 2025/26 scores as exploratory and compare it prospectively against unchanged Elo.

| League | Actual draw rate | Elo draw rate → calibrated | Draw Brier before → after | Overall log loss before → after |
|---|---:|---:|---:|---:|
| Premier League | 27.4% | 21.1% → 26.6% | .2021 → .1984 | 1.0364 → 1.0256 |
| Serie A | 26.1% | 25.1% → 28.7% | .1915 → .1922 | 1.0117 → 1.0132 |
| Eredivisie | 26.1% | 21.7% → 27.6% | .1921 → .1901 | .9987 → .9936 |

A draw can have a well-calibrated 30% chance while the home team has a 40% chance. Track the observed share within probability bins, draw-only Brier, draw recall and precision alongside three-outcome log loss. The unadjusted Dixon–Coles model gave draws probabilities of 25.1%, 26.8% and 21.9% in PL, SA and DED respectively. It picked a draw outright 1, 6 and 0 times, correctly picking one in Serie A. The remaining opportunity is identifying *which* fixtures draw. A universal draw boost failed the Italian comparison. [Calibration trial and uncertainty intervals](draw-calibration.json) · [Calibration code](../scripts/test-draw-calibration.py)

### Improving the next forecast

1. Freeze one forecast per fixture at a consistent horizon (e.g. the evening before, and separately one hour before kickoff). Pair all comparisons on identical fixtures. Keep postponed and rescheduled games separately identified. Score rainouts, missing prices and unavailable lineups as coverage counts. The current prospective scorer uses the earliest eligible receipt for each fixture across pilot supporters.
2. Benchmark against a complete home/draw/away market quote observed by the cutoff. For decimal prices, normalize the three inverse prices to remove the overround. The legacy odds lack trustworthy price observation times. The historical market sample is **zero**. The prospective scorer accepts sourced timestamped price triples and scores the results-only model on exactly that subset. A coefficient for a model/market blend should be selected on an earlier season. No betting edge has been demonstrated.
3. Evaluate time-weighted attack/defence, partial pooling for promoted clubs, and low-score calibration. Track 0–0, 1–1 and higher-scoring draws separately. Compare expected-goals data with ordinary goals only where shot-level records carry event time and a permitted license. Freeze identity crosswalks and account for home/away. A cross-league pooled model earns promotion only after per-league comparisons.
4. Separate the news experiment from the supporter voice. A fixture-specific confirmed absence is a prospective input. Training, availability and squad inclusion are distinct statuses. The private sensitivity trial uses a capped 4% relative adjustment per net documented absence, then renormalizes. This arbitrary starting value is an experimental assumption, with no measured gain yet. Player minutes, replacement quality, position and confirmed starting lineups are stronger candidate features than counting names. Save the original and corrected observations and score both variants on the same games.
5. Test psychological hypotheses with observable proxies. Examples include rest days, travel, a newly appointed manager, schedule congestion or documented table incentives. A supporter's mood is a narrative output. To turn any proxy into a model input, record its definition, availability time, mechanism, confounders and missingness before the trial. An ablation should show incremental log loss and calibration gains over team strength and prices across several seasons. Avoid multiplying correlated derby, mood and market signals as if they were independent.

Historical inputs came from complete regular-season fixtures for the three leagues. The 2022/23 and 2023/24 OpenFootball files use revision `e0819dc1af0f2e38c95e7c402529725d16316b71`. The later provider files include confirmed fixture IDs, retrieval time and original endpoint. An incomplete OpenFootball final-season snapshot was replaced by complete official observations before fitting. Serving uses the pinned December fit. [Input captures](../files/research/forecast) · [OpenFootball revision](https://github.com/openfootball/football.json/tree/e0819dc1af0f2e38c95e7c402529725d16316b71) · [Model documentation](https://penaltyblog.readthedocs.io/en/latest/models/overview.html)

## File-by-file disposition

Paths below are relative to the recovered Soccer-AI root. “Port” means reimplement the identified behavior through a current project entry point. “Trial” means keep the implementation in research until the stated evidence exists. Historical scripts and data remain available for reproduction.

| Recovered file | Disposition | Reason and verification |
|---|---|---|
| `backend/ai_response.py` | Keep the current fan voice route | The original combines guard, prompt and generation. Current app validates sources and stores the response for replay. |
| `backend/conversation_intelligence.py` | Port to supporter dialogue | Retain the selected club, opponent, competition, season and cited claim in the journal. Its in-memory session dictionary and persona cache lose history on restart. |
| `backend/database.py` | Inspect read-only | Its schema and numeric IDs belong to the original app. Same-name databases proved materially different. |
| `backend/fan_enhancements.py` | Port selectively | Calculate mood from dated outcomes and type each supporter relationship. Historical counts need the season scope and source row. |
| `backend/football_api.py` | Keep the current provider client | Current football_data versions feeds, records check times and rate-limits shared requests. |
| `backend/kg/__init__.py` | Keep package metadata only | Preserve relative import behavior for the isolated replay. No standalone feature to port. |
| `backend/kg/kg_compat.py` | Historical compatibility only | Compare by primary key before considering any bidirectional sync. |
| `backend/kg/kg_database.py` | Keep the current store | Use the original to understand source nodes and tables. Avoid a second writable database. |
| `backend/kg/kg_migration.py` | Port migration checks to framework | The useful invariants are endpoints, counts, deterministic IDs, repeat runs and source provenance. |
| `backend/kg/kg_types.py` | Map football entities | Retain original identifiers as source attributes. Use canonical IDs within the destination. |
| `backend/kg/nlke_bridge.py` | Trial reusable bridge checks | Compare declared queries and graph-backed answers on independent packs before generalizing the route. |
| `backend/kg/schema.py` | Keep as schema evidence | Inspect constraints and indexes on the read-only source for migration planning. |
| `backend/kg_integration.py` | Trial football graph traversal | Reopen both endpoints and edge evidence. A shared city cannot by itself prove a rivalry. |
| `backend/main.py` | Retain as API contract evidence | The original endpoints help identify missing behavior. Parallel server startup would introduce two project stores. |
| `backend/match_insights.py` | Port to historical lookup | Use club IDs, exact match rows and oriented scores. The old substring team alias match can silently select another club. Comebacks and upsets need halftime and pre-match ratings respectively. |
| `backend/models.py` | Map fields at import | Reconcile legacy team, season and fixture IDs against the provider identity and preserve a source pointer. |
| `backend/mood_engine.py` | Retain as a voice reference | Replay mood transitions with confirmed results. Keep its emotional labels out of the predictor until an observable proxy has a measured gain. |
| `backend/pattern_extractor.py` | Research only | Require a prediction cutoff, sample count and train/test separation for each extracted pattern. |
| `backend/personas.py` | Retain as editorial input | Bind expressions and matchday customs to approved club passages and speaker review. |
| `backend/predictor/__init__.py` | Keep package metadata only | Preserve relative import behavior for the isolated replay. No standalone feature to port. |
| `backend/predictor/analyst_persona.py` | Port the probability explanation | Use measured probabilities, cutoff and sample size in the analyst response. A speculative narrative must earn its own evidence. |
| `backend/predictor/api.py` | Replace with matchday receipts | Expose home/draw/away, stable fixture, version and later result through Football-AI. |
| `backend/predictor/backtest_ratings.py` | Adopt as a replay fixture | Its predict-then-update order and saved probabilities reproduced 70/70 rows. Refit parameters only outside the held-out season. |
| `backend/predictor/backtest_with_draws.py` | Trial as an alternative decision rule | Report class-specific precision, recall, probability calibration and paired log loss. |
| `backend/predictor/data_ingestion.py` | Split by source and time | Save observed and effective times for results, prices, weather and availability. Keep raw provenance per input. |
| `backend/predictor/draw_detector.py` | Trial selected signals | Close teams and lower scoring rates are hypotheses. Separate draw probability from the top-pick label. |
| `backend/predictor/hybrid_oracle.py` | Research only | The component inputs include correlated team-strength information. Compare each component alone first. |
| `backend/predictor/meta_predictor_backtest.py` | Replace experimental selection | Comparing many strategies on the same fixtures requires a separate validation period and an untouched final comparison. |
| `backend/predictor/poisson_predictor.py` | Adopt model family, replace fitter | The score distribution is valuable. Its open-ended training SQL leaks later results into its historical backtest. |
| `backend/predictor/prediction_engine.py` | Retain factor vocabulary | Replace hand-weighted confidence with an evaluated probability model and explicit data availability checks. |
| `backend/predictor/predictor_db.py` | Replace prediction persistence | Legacy predictions and outcomes are empty. Version the pre-match snapshot and attach a result by fixture ID. |
| `backend/predictor/side_a_calculator.py` | Trial favourite-side proxies | Isolate rest, team strength and form. Measure each conditional on the baseline and missingness. |
| `backend/predictor/side_b_calculator.py` | Trial underdog-side proxies | Rest, goalkeeper changes, managerial changes and survival incentives need dated inputs. Fixed psychological weights lack validation. |
| `backend/predictor/statistical_predictor.py` | Repair before benchmarking | The head-to-head aggregation needs a strict cutoff. Limit grouped counts only after selecting the most recent eligible fixtures. |
| `backend/predictor/team_ratings.py` | Port to the Elo benchmark | Start with explicit priors and chronological updates. Keep initial team strengths reproducible and account for promoted clubs. |
| `backend/predictor/test_tri_lens.py` | Port numerical invariants | 22 selected checks ran. Probability bounds and normalized mass are useful. A Boolean draw-boost flag cannot demonstrate predictive skill. |
| `backend/predictor/tri_lens_predictor.py` | Research challenger | The 55/45 Poisson/oracle blend and draw boost are historical hypotheses. Refit only on prior seasons with timestamped component predictions. |
| `backend/predictor/tune_draw_threshold.py` | Replace tuning design | A hardcoded outcome list and repeated threshold search yield development results. Learn draw calibration on a prior season instead. |
| `backend/rag.py` | Trial the retrieval behaviors | Benchmark entity lookup, text search and graph traversal on common independent queries. Keep source kind and identity when deduplicating. |
| `backend/security_session.py` | Keep the current guard | Session-specific guard behavior depends on the existing request and persistence lifecycle. |
| `backend/test_analytics.py` | Retain telemetry cases | Verify project-level event counts and replay before promoting telemetry schemas. |
| `backend/test_api.py` | Retain contract examples | Rework live-service requests against a disposable app with pinned inputs. |
| `backend/test_data_expansion.py` | Port coverage controls | All eight checks ran. Replace top-six assumptions and legacy IDs with roster- and edition-scoped checks. |
| `backend/test_edge_cases_extra.py` | Review individual assertions | Separate domain edge cases from legacy server and fixture assumptions before porting. |
| `backend/test_fts5_edge_cases.py` | Retain defensive search cases | Apply relevant escaping and punctuation checks to the maintained search entry point. |
| `backend/test_hybrid_rag.py` | Port evidence checks | All seven ran. Turn Boolean returns into assertions and distinguish retrieving a passage from answering the complete question. |
| `backend/test_kg.py` | Port graph invariants | Nine checks ran. Preserve edge direction, documented semantics and cited endpoints. |
| `backend/test_kg_rag_demo.py` | Keep examples as demonstrations | Convert manually inspected output into expected facts and reopened-source assertions before using as a gate. |
| `backend/test_kg_visualization.py` | Port export shape selectively | Check stable node IDs and edge endpoints in the maintained graph view. |
| `backend/test_new_endpoints.py` | Map current equivalents | Exercise only features that exist in the current supporter app, with project isolation. |
| `backend/test_personas.py` | Keep as manual editorial cases | PersonaTester mixes custom evaluation with prompts. Retain explicit reviewer identity and coverage. |
| `backend/tests/__init__.py` | Keep package metadata only | Preserve relative import behavior for the isolated replay. No standalone feature to port. |
| `backend/tests/test_kg_migration.py` | Adopt reusable checks | 34 checks ran. Use idempotency, type, edge and query invariants in future recovery runs. |
| `backend/web_enrichment.py` | Replace fetch-to-answer flow | Discovery feeds leads. Publisher verification and editorial review precede a public assertion. |
| `build_architectural_kg.py` | Keep the original schema provenance | Use read-only discovery before considering any rebuild of its 230,557-match database. |
| `build_complete_pl.py` | Replace the roster build | A complete historical Premier League roster is season-specific. Use pinned provider membership. |
| `extract_pdfs.py` | Trial in source research | Preserve page, original file hash and exact excerpt before turning extracted text into evidence. |
| `fact_ingestion_pipeline.py` | Port evidence contracts | Require a deterministic claim ID, source, review decision and supersession link. |
| `ingest.py` | Retain as historical importer | Compare a disposable import against the destination by key before adopting any writes. |
| `kg_kb_rag.py` | Trial as a retrieval baseline | Compare graph, structured SQL and text on matched questions with an expected source. |
| `parse_team_content.py` | Port only supported fields | Inspect club identity and source language before merging free-text profiles. |
| `query_architectural_kg.py` | Retain as diagnostic SQL | Validate recovered tables and relationships read-only. Never infer current squad facts from this snapshot. |
| `scripts/espn_extractor.py` | Keep provider-specific | A future adapter needs current access terms, capture times and canonical fixture identities. |
| `scripts/scan_implementation_gaps.py` | Trial in recovery recipe | Compare documentation claims to executable paths. A matched word in a document is insufficient evidence of implementation. |
| `scripts/seed_data.py` | Historical fixtures only | Its seed values do not describe the current season. Keep them in isolated tests. |
| `scripts/sync_teams.py` | Replace with the current importer | Require league, season and provider ID, then replay an unchanged import to check idempotency. |
| `test_fan_rag.py` | Retain as a manual harness | It defines no statically named tests. Use independently checked facts before automated acceptance. |
| `train_architectural_embeddings.py` | Research only | Fit on a pinned corpus and compare against structured lookup and lexical retrieval under the same evaluation budget. |
