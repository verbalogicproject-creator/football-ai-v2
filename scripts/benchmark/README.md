# Bilingual football research benchmark

Run these commands from Football-ai using the research Python environment. The benchmark uses the Node OpenAI SDK, curl and Python requests. Terra requires a logged-in Codex CLI with access to `gpt-6.1-terra`. The bounded lookup uses the adjacent wiki-source checkout.

```sh
npm ci --prefix scripts/benchmark
python -m pip install requests==2.34.2 -e ../wiki-source
python scripts/benchmark/run.py freeze
python scripts/benchmark/run.py protocol
python scripts/benchmark/run.py roles
python scripts/benchmark/run.py blind
python scripts/benchmark/run.py grade
python scripts/benchmark/run.py report
```

The runner reads `NVIDIA_API_KEY` from the environment or the selected workspace `--env-file`. The default output is `release/europe/benchmark`. The freeze binds the six worker packets, separate answer key and worker instructions. Use another `--out` for an independent replication. Resuming a phase skips recorded calls, including unsuccessful attempts. Each role trial permits one retry after five seconds for a timeout or a transient HTTP 429, 502, 503 or 504. The receipt retains the preceding attempt. Each receipt records the complete request body, visible answer, HTTP status, finish reason, time to first answer, elapsed time, token usage when reported and the error class. A null duration or cost means unknown. Curl receives the authorization header through standard input.

The default timeout is 90 seconds. The Python requests transport applies it between successive reads. A stream that continues delivering tokens can run longer. Curl and the Node SDK have wall-time limits. Latencies in the receipts reflect what each client observed. The first three calls use the original sample settings. The subsequent 27 use an identical text task and token cap in three interleaved rounds. Selection ranks clients by number of models served successfully, then total complete calls, then median elapsed time. The selected transport serves all NVIDIA role trials. The quantitative role table requires blinded grades against the two packets for each language. Per-packet unsupported critical claims, score, identity, citation and expiry checks feed the decision. A blank, truncated or failed generation cannot qualify. Grades are attributable to a fresh, separately prompted bilingual Terra review. The scorecard also resolves cited passage IDs against the frozen packet and records any malformed or unknown references. Human supporter acceptance for release is tracked separately.

To supply independently collected grades, provide only `blind.json`, the six packets, and the expected claims to the reviewer. Keep `private-key.json` with the trial coordinator. Save a `grades.json` object keyed by blind alias with boolean `accepted`, a `corrections` array, and a `checks` object containing five booleans named `identity`, `score`, `citation`, `news_expiry`, and `no_unsupported_critical_claim`. Run the report phase directly after providing these grades. The acquisition pilot records the worker query and passage IDs returned by wiki-source, followed by a separate answer using the returned evidence.

Validate transport handling without contacting a provider:

```sh
python -m unittest discover -s tests -p test_benchmark.py
```
