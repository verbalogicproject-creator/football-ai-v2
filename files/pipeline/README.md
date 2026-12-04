# kg-rag-pipeline

**A declared knowledge-graph RAG pipeline whose changes have to earn their way in.**

Retrieval pipelines drift. Someone adds a signal, it wins on the set it was tuned against,
it ships, and recall quietly drops on the queries nobody tested. A per-answer citation
trail does not catch this — it proves *this* answer was traceable, not that *this version*
is better than the last one. In a regulated deployment the second question is the one an
auditor asks.

So this pipeline has two halves. Retrieval is declared: nodes and typed edges a human
wrote down, ranked by lexical match plus one hop through those edges, every answer
receipted into a tamper-evident chain. And **every change to retrieval must pass an
admission gate** — six deterministic layers of arithmetic that return
`SYNTHESIS` / `MUD` / `REDUNDANT` / `NOT_ESTABLISHED`, receipted the same way.

No model is in either decision path. Same inputs and seed, same verdict, on any machine,
in any year. That determinism is not a cost saving — a verdict a third party cannot
re-execute in 2028 is not evidence.

---

## 60-second quickstart

```bash
pip install -e ".[dev]"
python -m pytest -q                                # 39 passed
python examples/01_declare_retrieve_admit.py       # ends with: example ok
```

```python
from kg_rag_pipeline import declare, answer, admit

corpus = declare(nodes, edges, name="eu-ai-act")   # refuses a corpus with no edges
a = answer(corpus, "What must Article 53(1)(a) documentation contain?", journal_path="runs.db")
a.ranking()          # ['annex-xi', 'annex-xii', 'article-53']
a.receipt["verified"]  # True

decision = admit(candidate_rankings, base_rankings, gold,
                 nuisance={"degree": corpus.degree}, journal_path="gate.db")
decision.verdict     # 'NOT_ESTABLISHED'
decision.admitted    # False  -- undecided is not a pass
```

From the shell — exit codes are CI-shaped:

```bash
kg-rag declare --nodes nodes.json --edges edges.json
kg-rag rank    --nodes nodes.json --edges edges.json --queries q.json --out base.json
kg-rag gate    --base base.json --candidate new.json --gold gold.json --journal gate.db
kg-rag verify  --journal gate.db
```

`0` admitted · `1` refused · `2` undecided · `3` bad input.

---

## The three layers

| Layer | Module | What it does |
|---|---|---|
| **L2 declare** | `declare.py` | typed, hand-declared edges + an integrity gate |
| **L3/L5 retrieve** | `retrieve.py` | BM25 + one declared hop, receipted `RunReceipt` |
| **L7 admit** | `admit.py` | the change-control gate — `mud_detection`, receipted |

### Edges are mandatory, and that is enforced

`declare()` raises `NoDeclaredEdges` on a corpus with none. Without edges the graph term
is identically zero, so the pipeline would be plain BM25 emitting receipts that imply a
graph contributed. Silently degrading is the failure mode this whole fleet exists to
refuse, so it refuses.

Declared edges are also the cost argument. The market pays 10–40× indexing cost to
*discover* a graph with a model; a declared edge is a decision a human already made,
written down once — free to re-derive, and auditable by a lawyer rather than a model.

### The graph term propagates matched mass, not degree

One hop, weighted by how strongly the query hit the *source* node. A degree-weighted term
would rank by popularity — precisely the nuisance-correlated failure the gate's
interference layer exists to catch, and one this project has already shipped once.

---

## What the gate says about this pipeline's own headline claim

Turning the declared-edge layer on, against lexical retrieval alone, on the 30-query
EU AI Act holdout:

| | lexical only | + declared edges | Δ |
|---|---|---|---|
| recall@1 | 0.5000 | 0.5667 | +0.0667 |
| **recall@3** | 0.8000 | **0.9333** | **+0.1333** |
| recall@5 | 0.9333 | 0.9333 | +0.0000 |

The gate's verdict at every cutoff, BH-corrected across the three: **`NOT_ESTABLISHED`**.

The +0.1333 at recall@3 is four queries out of thirty. At n=30 the exact McNemar test
needs **at least six one-directional flips** to clear α=0.05, so the honest answer is that
the sample cannot settle it — the direction is right, the certification is absent, and the
fix is a bigger holdout rather than a looser test. `n≥60` is where an effect this size
becomes certifiable; that is the next measurement, and it is not a round number
(at n=60 the same ratio gives p=0.0161).

That result is asserted in the test suite rather than hidden in it
(`test_the_edge_layer_is_not_established_at_n30`). A pipeline that could not say this
about its own mechanism would not be worth pointing at a client's corpus.

---

## Verify your build

```bash
python -m pytest -q                              # 39 passed
python examples/01_declare_retrieve_admit.py     # ends with `example ok`
kg-rag verify --journal gate.db                  # ok=True; tamper a row -> row-hash-mismatch
```

The fixtures in `fixtures/eu-ai-act/` are **measured artifacts** — 12 entities as ingested
from the official EUR-Lex text, the 19 regulatory cross-reference edges declared by hand,
and a 30-query holdout. `fixtures/eu-ai-act/PROVENANCE.md` records where each came from,
including that the retrieval gold set is **authored, not measured**, and was written
before any retrieval ran.

---

## Design invariants

1. **No model, no network, in any decision path.** An LLM may write a query; it never
   decides a verdict.
2. **`dependencies = []`** — stdlib only, numpy unused. Runs offline, on a phone.
3. **Edges are mandatory** — no silent degradation to BM25.
4. **`declared_core` appears exactly once**, top-level.
5. **`rag_evaluator` is never shipped** — proprietary, dev/CI gate only. Enforced by a
   test that strips docstrings first, so documenting the exclusion is allowed and
   importing it is not.

## License

Apache-2.0. Author: Eyal Nof.

### Offline football match pack

Install the server extra once with Python 3.10 or newer, then install and serve the
bundled archive. These commands work from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[server]'
.venv/bin/kg-rag pack install football --workspace ./match-workspace
.venv/bin/kg-rag serve --workspace ./match-workspace
```

Open http://127.0.0.1:8000 and click the starter question. Install is repeatable.
The snapshot contains two original match_history records from soccer_ai_architecture_kg.db
and their teams from soccer_ai.db. The pack serves its own local React assets.
Queries support dated full-time scores and aggregate goals across stored fixtures.
Use the project switcher to isolate imports and corrections. Project data is
reconstructed from its SQLite journal on every read, including after restart.

To try customization, give a second person an unseen fixture and its source.
Have them download the template under Import, fill in one row, preview, and import.
Ask them to find the new result and open the original CSV record. Record whether
they complete the task unaided. The browser test automates the same path.

The pack client source lives in the Football-ai checkout. Rebuild there with
`npm ci && npm run build:pack` and copy the contents of `dist-pack/` to
`kg_rag_pipeline/pack_ui/` before building a new wheel. To run the acceptance
test, put this repository's installed `kg-rag` on PATH, then run
`npx playwright install chromium && npx playwright test` in Football-ai.

#### Manual Premier League sync

Open **Ask → Sync Premier League** to save current-season fixtures, total standings,
and the scorer leaderboard in the active project. The server reads
`FOOTBALL_DATA_API` from its environment or the `.env` beside the workspace
directory. Set `FOOTBALL_DATA_ENV_FILE` to use another file. Sync is explicit.
Queries, graph exploration, and earlier citations use the saved snapshots offline.

Try “Who do Arsenal play next, and where are both clubs in the table?” or
“Did the league’s leading scorer score in their club’s last match?” Open the
fixture citation and select **Fetch match details** to check event coverage.
Available detail fields depend on the provider account and match. The answer
reports missing evidence when the available goal events cannot settle the question.

Each resource shows its own last successful refresh and errors. Check the
provider status and timestamps for in-progress scores. When local and provider
fixtures overlap, review both sources and choose the relationship. Confirming
the same fixture uses the project score and retains its corrections.

#### Offline match briefings

After a fixture sync, try “Who’s next for Arsenal?”, “How far apart are they?”,
and “What about their last meeting?” in the same project. The card actions and
typed questions share the same operations. Tap a fact to open its evidence.
Earlier answers retain their citation keys. Follow-ups use the briefing’s
saved match and standings versions. **New conversation** starts from the
latest project data. Changing projects clears the conversation.

The optional `context` field on `/ask` accepts the context returned by the
previous answer. Briefing responses include operations, facts with source
references, per-fact missing evidence, and clarification choices. Existing
clients can continue using the plain answer text.
