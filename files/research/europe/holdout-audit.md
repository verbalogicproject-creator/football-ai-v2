# Independent supporter exam audit

The frozen exam contains 1,392 turns for 58 clubs, with 12 turns per language. The first staged Serie A sample scored **23 of 72** for Juventus, Cagliari and Venezia. No sampled club qualified. The original receipt preserves all 72 HTTP replies, links and reopened records. [Original sample](../../../release/europe/staging/SA/first-wave-holdout.json)

An independent assessor reviewed the same saved replies without seeing the original grades. It agreed with all 23 passes and 46 of the 49 failures. In three explicit source requests, the answer gave the requested fact and the displayed link reopened to evidence that established it. The original grader had looked for a URL in the answer prose. The audit counted 46 single-fact requests, 22 bounded explanations and four cases it flagged for an unsupported part of the answer key. The original score stands as measured. [Blinded receipt audit](../../../release/europe/staging/SA/first-wave-holdout-audit.json)

The sampled keys sometimes offered table position as a substitute for points, or points for position. Two forecast keys also inferred an absent scheduled fixture from an excerpt that included only a completed match. One historical explanation included a later detail that the question did not require. These defects did not affect the outcome of those sampled replies. Current grading requires the requested field, accepts a correctly scoped unknown and accepts any displayed, reopened source that directly supports the answer. A reply that adds a factual claim needs evidence for that claim.

An independent design review selected two clubs per league by a fixed hash, then checked 144 questions with their answer keys and pinned source excerpts, without candidate replies. Five alternatives were too permissive. Four substituted points for league position or vice versa. One accepted a secondary rivalry for a question asking for the strongest. The review flagged no misdated or unrelated multipart questions in this sample. [Design review](holdout-author-audit-2.json)

Across all three leagues, the 116 completed-match source rows match the observed fixtures, including home and away scores. All 116 standings source rows match the observed position, points and games played. The latest finished fixture for every club precedes its provider observation. [Provider checks](holdout-provider-audit.json)

All 1,392 question strings are distinct. After replacing all reviewed club names and aliases and masking numerals, 1,232 phrasings remain. There are 216 turns in 56 shared phrasing groups, concentrated in standings, grounds and match results. [Wording audit](holdout-phrasing-audit.json)

Run `python scripts/audit-europe-holdout.py` from the Football-AI project to repeat the offline source and wording checks. Add `--sample SA` to audit the original three-club receipts or `--author-sample 2` to reproduce the six-club design review. A matching cached anonymous assessment is reused when available. A cache miss requires Terra. The frozen questions and original receipt have separate hashes and later diagnostics use separate files.

## Retrieval qualification

The final HTTP runs used SQLite 3.54.1 and recorded the live project journal mode as WAL. Each turn preserved the serving club, previous discussion and match context. The runtime diagnostic reran the same resolution path and recorded ten or fewer distinct evidence records, with delivered sources first and the remaining consulted sources in execution order. The original rank order for each retrieval stage is also saved. The auditor compares the selected references with the links the HTTP client actually reopened.

Evidence recall uses only queries with a known affirmative answer. The audit verifies the frozen wiki text, revision and source URL, or the exact provider record, against the packaged club corpus. Either the expected passage or a different source that establishes a responsive answer can satisfy recall. Accepted answers with reopened evidence and exact passage sets provide direct witnesses. For unresolved cases, a separate anonymous reviewer checks the original question and candidate source records, including whether the delivered sources alone suffice. The audit saves the source ranks that justify each decision. A future outcome or explicitly unverified fact needs no affirmative source and is excluded from recall.

Each incorrect response receives one cause. A missing source means no corpus evidence could be verified. If the corpus contains support, a miss can occur when the first ten lack sufficient evidence, when a sufficient candidate is ranked below those selected, or when the answer ignores or misuses sufficient delivered evidence. A failure to express warranted uncertainty counts as an answer failure. The archived first-wave router checksums do not match any retained source tree or installed wheel. Early scorecards used different staged editions or runtime versions and cannot establish a paired improvement on identical inputs.

Run `python scripts/diagnose-europe-holdout.py SA PD DED` against the matching frozen stages after the HTTP replays. Each league's `retrieval-diagnostics.json` binds the chat receipt, full turn set, ranked candidates, equivalence decisions and exclusions. It reports retrieval recall separately from the ten-of-twelve supporter release threshold.

## Final results

None of the 58 clubs passed every critical check and both language thresholds. The application answered all 1,392 HTTP requests successfully, and all 1,713 returned references reopened. Across the three leagues, the supporter passed 894 turns. Among 1,272 questions with known affirmative support, 969 had sufficient evidence in the first ten candidates (76.2%).

| League | English | Local language | Evidence recall at ten | Recall exclusions | Clubs qualified |
| --- | ---: | ---: | ---: | ---: | ---: |
| Serie A | 164/240 | 152/240 Italian | 324/440 | 40 | 0/20 |
| La Liga | 155/240 | 156/240 Spanish | 334/438 | 42 | 0/20 |
| Eredivisie | 158/216 | 109/216 Dutch | 311/394 | 38 | 0/18 |

| League | Evidence absent from corpus | Absent from first ten | Ranked below selected evidence | Ignored or misused in answer |
| --- | ---: | ---: | ---: | ---: |
| Serie A | 0 | 116 | 23 | 25 |
| La Liga | 0 | 104 | 22 | 43 |
| Eredivisie | 0 | 83 | 40 | 42 |
| **Total misses** | **0** | **303** | **85** | **110** |

The exam’s affirmative questions were authored from captured passages and provider observations. All of their frozen sources were present in the packaged corpus. The zero corpus-absence count applies to these questions. [Serie A diagnosis](../../../release/europe/staging/SA/retrieval-diagnostics.json) · [La Liga diagnosis](../../../release/europe/staging/PD/retrieval-diagnostics.json) · [Eredivisie diagnosis](../../../release/europe/staging/DED/retrieval-diagnostics.json)
