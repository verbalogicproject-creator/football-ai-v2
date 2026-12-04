# CLAUDE.md — agent guide to kg-rag-pipeline

This file orients an agent (Claude Code or otherwise) working in this repository. It is
read once at the start of a session; the invariants below are the ones later work must
not silently break.

## What this is

`kg_rag_pipeline` is a declared knowledge-graph RAG pipeline built on the shipped
`declared_engine` stack (BM25 + declared graph + RRF, refuse-to-pretend receipts). It adds
two things that stack does not have on its own:

- **L2 declare** (`declare.py`) — a mandatory, hand-declared edge layer with an integrity
  gate that refuses a corpus whose edges do not resolve.
- **L7 admit** (`admit.py`, via the vendored-elsewhere `mud_detection`) — an admission gate:
  before a retrieval change may enter the pipeline it must clear `SYNTHESIS` /
  `MUD` / `REDUNDANT` / `NOT_ESTABLISHED`, arithmetic end to end, receipted into a
  tamper-evident chain.

**Phase D2 (2026-07-27) made `declared_core.hybrid_query` the DEFAULT retrieval engine.**
`retrieve.rank(engine=...)`, `ENGINES = ("declared_core", "hand_written")`,
`DEFAULT_ENGINE = "declared_core"`. The hand-rolled scorer this module used to be
(`_rank_hand_written`) is kept deliberately as the `"hand_written"` arm — it is the A-arm
baseline several claims and tests are measured against, **not dead code and not a
fallback**. See `docs/engine-decision-2026-07-25.md` (status: EXECUTED, with a 2026-07-27
addendum) for the full reasoning and the re-measurements taken after the switch.

Apache-2.0. Author: Eyal Nof.

## Orientation (read once)

Layers, cheap to expensive:

| Layer | Module | Question |
|---|---|---|
| L2 declare | `declare.py` | is this corpus internally consistent, and does it actually have edges? |
| L4 screen | `guard.py` | should this document even become a node? (proprietary `corpus_guard`, imported lazily) |
| α leg | `dimensions.py` | declared per-provision dimensions (`citation_match`, `defines_queried_term`, ...) fed to `declared_core`'s `rules` leg |
| L3+L5 retrieve+receipt | `retrieve.py` | what ranks, and can a third party check the answer later? |
| diagnose | `diagnose.py` | where is this corpus's declaration missing information the task needs? (cold: corpus only; warm: + queries/gold) |
| L6 CLI | `cli.py` | `kg-rag declare\|diagnose\|query\|rank\|gate\|verify`, CI-shaped exit codes |
| L7 admit | `admit.py` | may this retrieval CHANGE enter the pipeline? (`mud_detection.gate`) |

Two related fixture corpora plus one independent one:

- `fixtures/eu-ai-act/` — 12 nodes, article-level, 19 declared edges, 30-query holdout.
- `fixtures/eu-ai-act-subarticle/` — 168 nodes, provision-level, built by
  `tools/split_eurlex.py`; same 30 queries and gold, harder granularity.
- `fixtures/eco-index/` — 150 items, 140 edges, 49 queries — an unrelated second corpus
  used to check whether the D2 engine decision transfers (`tools/corpus2_fit.py`).

`tools/` holds one-shot measurement scripts that produced the numbers in `docs/*.md`
(`compare_engines`, `compare_granularity`, `compare_merge`, `probe_poisoning`,
`corpus2_fit`, `split_eurlex`). `repro/` holds harnesses that reproduce the eco-index
numbers through `kg_toolkit`/`declared_core` directly (`context_harness`,
`repro_alpha_beta_gamma`, `repro_eco_index`, `repro_heldout`, `diag_misses`) — these need
`kg_toolkit` on `PYTHONPATH` in addition to `declared_core`.

Nothing fleet-side is vendored into this checkout yet. `conftest.py` and every
`tools/*.py` script individually append the sibling checkouts (`declared-engine-ship`,
`NLKE-mud-detection`) to `sys.path` at import time — that is Stage 1 (compose in place).
`extract-repo` (Stage 2, not run against this repo yet) is what vendors `declared_engine`,
`mud_detection`, `declared_core`, `sqlite3_sag` into this tree for a standalone ship;
`pyproject.toml`'s `[tool.setuptools.packages.find]` already names all four, ready for
that step.

## Load-bearing invariants (do not break)

1. **`declared_core` is the DEFAULT engine, not the only one.** `retrieve.rank(engine=...)`,
   `ENGINES = ("declared_core", "hand_written")`, `DEFAULT_ENGINE = "declared_core"`. The
   `hand_written` scorer (`_rank_hand_written`, still in `retrieve.py`) is the A-arm
   baseline several claims are pinned against (see #5) — do not delete it or "clean it up"
   before those claims are separately re-measured on arm B and the re-measurement is
   recorded in `docs/`.
2. **`FusionWeights` is a carried declaration, never a module global.** `alpha` = declared
   dimensions, `beta` = lexical/BM25, `gamma` = declared graph. It is passed explicitly
   through every call (`rank(weights=...)`) and journalled with the answer it produced.
   Do not reintroduce a `retrieve.GAMMA = 0.3`-style module constant —
   `test_weights_are_a_carried_object_not_a_module_global` pins this.
3. **The mapping from `FusionWeights` to `declared_core` is
   `weights=(beta, gamma, alpha, dense_flag)`** (`_rank_declared_core` in `retrieve.py`) —
   `beta`→bm25, `gamma`→structural, `alpha`→rules, and the fourth slot is `1.0` only when a
   `dense=` index was actually supplied, `0.0` otherwise (declared_core's own invariant: an
   absent dense leg degrades to exactly the lexical result). Don't wire `alpha` to a
   different leg or reorder the tuple.
4. **Gamma is live but damped under `declared_core`'s rank-based RRF — the magnitude that
   "bites" is per-engine, not a fixed number.** Verified directly: under
   `engine="declared_core"`, `gamma=0.15` (default) and `gamma=0.0` give an *identical*
   top-5, while `weights=(0,0,1)` (gamma dominant) gives a different one; under
   `engine="hand_written"`'s linear fusion, `gamma=0.15` alone reorders the top-5. Do not
   port a gamma value tuned on one engine to the other and assume it behaves the same —
   that is what `kg-rag fit` (not yet implemented) will have to account for per corpus.
5. **Several tests are PINNED to `engine="hand_written"` on purpose — do not "fix" them to
   use the default.** `tests/test_admit.py` (its `rankings()` helper) and two places in
   `tests/test_retrieve.py` (`test_declared_edges_change_the_ranking`,
   `test_weights_change_the_ranking_when_passed`) explicitly pass `engine="hand_written"`.
   This pipeline's headline claim — the declared-edge layer lifts recall@3 by +0.1333 on
   the 12-node article corpus, `NOT_ESTABLISHED` at n=30 — was measured on arm A. It is
   **not yet** one of the three measurements `docs/engine-decision-2026-07-25.md`'s
   addendum lists as re-established on arm B (granularity, multi-granularity merge, and
   the L4 poisoning probe *are* re-established there; this specific edges-on/off
   comparison on the 12-node corpus is not). Re-attributing it to the default engine
   without re-measuring would be exactly the silent claim drift this fleet's documentation
   discipline exists to refuse.
6. **Edges are mandatory.** `declare()` raises `NoDeclaredEdges` on a corpus with none —
   without declared edges the graph term (`gamma`/`structural`) is identically zero and the
   pipeline would be plain BM25 wearing a knowledge-graph label. `strict=False` drops
   dangling edges and self-loops deliberately; it never suppresses the edgeless-corpus
   refusal.
7. **`declared_core` must appear exactly once, top-level, never nested** — enforced by
   `tests/test_cli_and_boundary.py::test_declared_core_appears_at_most_once`.
8. **`rag_evaluator` must never be imported in executable code.** It is a proprietary
   dev/CI-only dependency. `test_rag_evaluator_is_never_imported` strips docstrings and
   comments via `ast` before checking, specifically so that *documenting* the exclusion
   (as this file and others already do) is allowed and an actual `import` is not.
9. **No model, no network, anywhere in a decision path.** Retrieval is lexical + structural
   (+ declared dimensions); admission is arithmetic (`mud_detection.gate`).
   `dependencies = []` in `pyproject.toml`, and numpy is never imported anywhere under
   `kg_rag_pipeline/` — both are enforced by `tests/test_cli_and_boundary.py`.
10. **`rank()` ranks the WHOLE corpus, then slices — never the reverse.** Capping
    candidates per-signal before fusion starved the pool in a bug this project already
    shipped once (a node that would have won after fusion never reached it).
    `test_slice_happens_after_ranking_not_before` pins this.
11. **`admit()` only admits `SYNTHESIS`.** `NOT_ESTABLISHED` refuses as *undecided* (CLI
    exit `2`), distinct from `MUD`/`REDUNDANT` refusing as *harmful/redundant* (exit `1`)
    and a genuine admit (exit `0`). Never collapse "we could not tell" into either success
    or failure — `test_undecided_never_shares_an_exit_code_with_success` and `admit.py`'s
    own `_ADMIT`/`_REFUSE` sets pin this.
12. **Journalled payloads are float-free.** Every `as_dict()` in `retrieve.py`,
    `declare.py`, and `admit.py` formats floats as `f"{x:.6f}"` strings before they reach a
    `sqlite3_sag` journal — raw floats break cross-language hash parity.
    `test_weights_serialise_float_free` (`test_retrieve.py`) and
    `test_edge_declarations_carry_provenance_float_free` (`test_declare.py`) pin this.
13. **Tests: 78 pass, 1 whole-module skip.** `tests/test_guard.py` skips entirely via
    `pytest.importorskip("corpus_guard", ...)` at line 14 — `corpus_guard` is a proprietary
    Track-2 dependency not installed in this checkout. That is the expected, correct state
    here, not a broken environment.

## Commands

Verified in this checkout (Python 3.14, run from the repo root; the fleet packages are
not vendored into this tree yet — see "Orientation"):

```bash
python -m pytest -q
# 78 passed, 1 skipped in ~7s
```

(`conftest.py` already puts `declared-engine-ship` and `NLKE-mud-detection` on `sys.path`
for pytest, so no manual `PYTHONPATH` is needed for the test suite specifically.)

```bash
PYTHONPATH=.:../declared-engine-ship:../NLKE-mud-detection python examples/01_declare_retrieve_admit.py
# ends: example ok
```

```bash
PYTHONPATH=.:../declared-engine-ship:../NLKE-mud-detection python -m kg_rag_pipeline.cli declare \
  --nodes fixtures/eu-ai-act/nodes.json --edges fixtures/eu-ai-act/edges.json --name eu-ai-act
# corpus eu-ai-act: 12 nodes, 19 declared edges
```

```bash
PYTHONPATH=.:../declared-engine-ship:../NLKE-mud-detection python -m kg_rag_pipeline.cli \
  --json verify --journal <journal.db>
# {"ok": true, ...} on a clean chain; tamper one row's content and re-run ->
# {"ok": false, "break": "row-hash-mismatch", ...} (verified directly in this session)
```

```bash
PYTHONPATH=/root/projects/kg_toolkit:/root/projects/declared_core \
  python tools/compare_engines.py --journal /tmp/engines.db
# prints the A/B recall table — before trusting the "A hand-written" row, read invariant
# #5 above and "Known gaps" in CODEBASE-REPORT.md: as of this writing the script's own
# arm-A call does not pass engine="hand_written", so it now silently measures the
# DEFAULT engine against itself through two code paths rather than hand_written vs
# declared_core.
```

`pip install -e ".[dev]"` was not exercised against a network-connected index in this
session — the fleet packages this repo needs at runtime (`declared_core`, `mud_detection`,
`sqlite3_sag`) are not on PyPI; they arrive either via `extract-repo`'s vendoring step or
via the `PYTHONPATH` shown above. Prefer the `PYTHONPATH` form until that step has run
against this repo.

## What NOT to do

- Do not delete or "clean up" `_rank_hand_written` / the `engine="hand_written"` code path
  in `retrieve.py` — it is the A-arm baseline this project's own headline claim and
  several tests are pinned against (invariants #1, #5).
- Do not change the `engine="hand_written"` pins in `tests/test_admit.py` or
  `tests/test_retrieve.py` to use the default engine "to keep things current" — that
  would silently re-attribute an arm-A measurement to arm B without re-measuring it,
  which is exactly the claim drift this fleet's documentation discipline exists to
  prevent.
- Do not assume a `gamma` (or any `FusionWeights`) value tuned on one engine reorders
  results the same way on the other engine — measure it per engine first (invariant #4).
- Do not add a runtime dependency to `pyproject.toml`, or import `numpy` anywhere under
  `kg_rag_pipeline/` — `dependencies = []` and the numpy-free floor are both tested.
- Do not import or reference `rag_evaluator` from executable code anywhere in
  `kg_rag_pipeline/` (a docstring mention explaining the exclusion is fine and already
  present; an actual `import` is not).
- Do not vendor a second copy of `declared_core` nested inside another package — exactly
  one, top-level.
- Do not fold `NOT_ESTABLISHED` into either "admitted" or a generic failure in any CLI
  wrapper, tool output, or prose — exit `2` (undecided) must stay distinct from `0`
  (admitted) and `1` (refused).
- Do not treat `tools/compare_engines.py`'s printed "A hand-written" row as ground truth
  without first checking whether its `rank(corpus, t, limit=depth)` call (no `engine=`
  kwarg) is still silently picking up the current `DEFAULT_ENGINE` — see "Commands" above
  and "Known gaps" in `CODEBASE-REPORT.md`.
- Never write the names "UG Labs", "Ariel", or any pen-test client name into any file in
  this repo. Attribution throughout is **Eyal Nof** only; do not add a co-author trailer
  to commits made in this repo.
