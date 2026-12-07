# European pilot measurements

## Six-club production sample

| League | Club | Researcher minutes | Reviewer minutes | Accepted / drafted |
|---|---|---:|---:|---:|
| SA | AC Milan | 1.69 | 0.22 | 18 / 20 |
| SA | Genoa CFC | 1.57 | 0.37 | 16 / 18 |
| PD | Sevilla FC | 1.41 | 0.13 | 18 / 18 |
| PD | Real Racing Club de Santander | 1.52 | 0.26 | 16 / 18 |
| DED | AFC Ajax | 1.44 | 0.20 | 16 / 18 |
| DED | Telstar 1963 | 1.82 | 0.37 | 16 / 20 |

The six pilot club archives yielded 100 independently accepted bilingual stories in 9.45 researcher-minutes and 1.55 reviewer-minutes. The observed rate was **0.110 worker-minutes per accepted story**. These are model execution times, including recorded draft retries. Source discovery, queueing and human review add time.

The coverage matrix has **13 unfilled story slots**. At the pilot rate that represents approximately **1.4 worker-minutes**. With three researchers and one reviewer, the corresponding queue-time estimate is 0.4 minutes before fetching and supporter review. Difficult evidence gaps can take longer than this pilot average.

## Staged league qualification

| League | Clubs | Candidate stories | Clubs with full coverage | Shared regression turns passed | Independent holdout turns passed | Recorded supporters |
|---|---:|---:|---:|---:|---:|---:|
| SA | 20 | 330 | 19/20 | 458/480 | 316/480 (diagnostic) | 0 |
| PD | 20 | 332 | 18/20 | 427/480 | 298/480 (diagnostic) | 0 |
| DED | 18 | 288 | 14/18 | 378/432 | pending | 0 |

Counts reflect the frozen 2026–27 snapshots and exam. The full archived passages are available under `files/research/europe/archive-*.json.gz`. Each staged league directory contains the per-club gaps, every replayed answer and its reopened passage references.
