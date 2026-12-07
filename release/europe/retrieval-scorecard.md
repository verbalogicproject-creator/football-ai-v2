# European club retrieval scorecard

## Serie A

| Route | Complete evidence in English | Complete evidence in Italian | Correct answers | Replies with unsupported assertions | Reopened citations | Chat p50 / p95, ms | Evaluator peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| [baseline](staging/SA/development-baseline.json) | 22/31 | 25/31 | 64/80 | 0 | 100/100 | 15 / 37 | 133.7 |
| [dense](staging/SA/development-dense.json) | 31/31 | 31/31 | 65/80 | 0 | 99/99 | 52 / 83 | 181.3 |
| [fusion](staging/SA/development-fusion.json) | 30/31 | 29/31 | 65/80 | 0 | 99/99 | 52 / 84 | 182.0 |
| [rerank](staging/SA/development-rerank.json) | 29/31 | 29/31 | 64/80 | 0 | 100/100 | 381 / 455 | 182.6 |

The development selection is **dense**. The sidecar contains 4,209 vectors of 1,024 dimensions and occupies 15.23 MiB. [Selection and model pins](staging/SA/retrieval-selection.json) · [Answer grades](staging/SA/development-answer-grades.json)

## La Liga

| Route | Complete evidence in English | Complete evidence in Spanish | Correct answers | Replies with unsupported assertions | Reopened citations | Chat p50 / p95, ms | Evaluator peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| [baseline](staging/PD/development-baseline.json) | 18/20 | 17/20 | 35/40 | 0 | 51/51 | 18 / 30 | 116.8 |
| [dense](staging/PD/development-dense.json) | 20/20 | 20/20 | 35/40 | 0 | 51/51 | 62 / 81 | 163.2 |
| [fusion](staging/PD/development-fusion.json) | 20/20 | 20/20 | 35/40 | 0 | 51/51 | 58 / 81 | 163.6 |
| [rerank](staging/PD/development-rerank.json) | 20/20 | 20/20 | 35/40 | 0 | 51/51 | 348 / 440 | 164.1 |

The development selection is **dense**. The sidecar contains 4,477 vectors of 1,024 dimensions and occupies 16.31 MiB. [Selection and model pins](staging/PD/retrieval-selection.json) · [Answer grades](staging/PD/development-answer-grades.json)

## Independent and release checks

Serie A retrieved complete evidence for **343/440** baseline cases and **403/440** dense cases (+13.6 percentage points). English rose from 172 to 199 and Italian from 171 to 204. The dense run passed 321/480 answer checks. Its failure classifications were 37 outside the top ten, 96 present but unselected, and 26 selected but misused. [Dense independent answers](staging/SA/retrieval-trial/holdout.json) · [Evidence diagnosis](staging/SA/retrieval-trial/retrieval-diagnostics.json)

| Staged league and evaluated chat route | Shared replay | Independent answers | Qualified clubs |
|---|---:|---:|---:|
| Serie A, dense | 480/480 | 321/480 | 0/20 |
| La Liga, baseline | 480/480 | 312/480 | 0/20 |
| Eredivisie, baseline | 432/432 | 271/432 | 0/18 |

All editions remain staged. Each club needs at least 10/12 independent answers in each language and every critical check. Each league also needs two genuine local-language supporter sessions, including a smaller-club supporter. [Supporter review protocol](supporter-sessions.md)

The La Liga replay now resolves the generic English victory request for Málaga and Real Sociedad. The four Dutch clubs gained ten independently accepted stories, filling the remaining slots. The Eredivisie independent identity results were 12/18 in English and 10/18 in Dutch. Rivalry results were 17/18 and 8/18 respectively. [Eredivisie coverage](staging/DED/coverage.json) · [Independent results](staging/DED/holdout.json)

## Scope and reproduction

The frozen Serie A set covers 20 clubs, two languages, 62 answerable questions and 18 unsupported future ticket-sales requests. Those 18 repeat one boundary pattern. A separate stadium replay checks 34 listed capacities and six competing-source clarifications. The La Liga comparison covers 40 historical victory paraphrases. Exact reviewed answers and reopened sources are checked directly. Other development replies have source-based grades in the linked receipts. [Serie A fixture](development-SA.json) · [Stadium preservation](staging/SA/development-capacity-preservation.json) · [La Liga fixture](development-PD.json)

Each query is scoped by edition and club. The index embeds the first 900 characters of each archived passage or reviewed bilingual story. A branch contributes up to 30 distinct source references. Fusion uses reciprocal rank with a constant of 60. The cross-encoder scores the first 30 fused references. Each scorecard tests whether every required passage appears among the first ten. Standalone retrieval is measured for every development question. Chat invokes the experimental ranker on unresolved requests. The timing columns measure local HTTP response latency and the evaluator process working set. The separate embedding server peaked at 525.4 MiB of host working set and the reranking server peaked at 1,058.8 MiB over their process lifetimes. These figures exclude device memory. Other offline verification jobs shared this workstation during measurements.

Run from the Football-AI checkout with the project QA Python environment. Start the embedding model in a loopback llama.cpp server with CLS pooling and the reranker in a loopback server with rank pooling. Each endpoint must advertise its local GGUF filename through /v1/models. The model-server build, context and file hash appear in each route receipt.

```powershell
python scripts/evaluate-europe-hybrid.py build --league SA --embed-port 18051
foreach ($route in 'baseline','dense','fusion','rerank') {
    python scripts/evaluate-europe-hybrid.py $route --league SA --embed-port 18051 --rerank-port 18049
}
python scripts/score-europe-development.py SA
```

The local trial ran the BGE-M3 Q4_K_M encoder with CLS pooling on the CPU and the BGE reranker v2 M3 Q8_0 with rank pooling on CUDA. Both used a 4,096-token context. The encoder used a 512-token batch and microbatch. The index archive contains little-endian 32-bit vectors and JSON metadata and can be copied intact to another checkout. [Serie A sidecar](../../.runtime/hybrid/SA-674d7d6d73028c4bfa13a18affcefdd3f2b994f1a5315ece49e9a34648c85f20.zip) and [La Liga sidecar](../../.runtime/hybrid/PD-b0925385aebf5e272865a8429e5a63be4f15eb9bd83ddee44889965af1eedb3f.zip)

For staged chat, set FOOTBALL_SA_RETRIEVAL to dense and FOOTBALL_SA_INDEX to the resulting zip path. FOOTBALL_EMBED_PORT selects the local embedding service. Each league has its own retrieval and index settings. Baseline is the default. Hybrid selects lexical–dense fusion. Rerank adds the local cross-encoder configured through FOOTBALL_RERANK_PORT. A missing or mismatched index or model records a fallback reason and serves the baseline. Candidate and final source references remain inspectable through the existing diagnosis.
