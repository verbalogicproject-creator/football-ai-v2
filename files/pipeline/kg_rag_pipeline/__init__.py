"""kg_rag_pipeline — a declared knowledge-graph RAG pipeline with an admission gate.

This is not a new retrieval engine. It is the shipped `declared_engine` (BM25 + declared
graph edges + RRF, refuse-to-pretend, one verifiable `RunReceipt` per answer) given two
things it does not have on its own:

    L2  a mandatory **declared-edge layer** — the typed, hand-declared graph structure
        that the measured accuracy win actually comes from, with an integrity gate that
        refuses a corpus whose edges do not resolve;

    L7  an **admission gate** — before any retrieval change enters the pipeline it must
        pass `mud_detection`, which decides SYNTHESIS / MUD / REDUNDANT / NOT_ESTABLISHED
        from arithmetic alone and receipts the verdict into a tamper-evident chain.

The point of L7 is change control. A per-answer receipt proves *this* answer was
traceable; it says nothing about whether version N+1 of the retrieval blend is better
than version N. In a regulated deployment that second question is the one an auditor
asks, and "our benchmark went up" is not an answer to it — an interval, an exact test and
a re-executable receipt are.

Two entry points:

    declare(corpus, edges)      -> DeclaredCorpus   (L2: nodes + typed edges, integrity-checked)
    answer(corpus, task)        -> Answer           (L3/L5: retrieve + RunReceipt)
    admit(candidate, base, gold) -> Admission       (L7: may this change enter?)

Design invariants, each with a test:

1. **No model and no network in any decision path.** Retrieval is lexical + structural;
   admission is arithmetic. An LLM may write a query, never decide a verdict.
2. **`declared_core` appears exactly once.** It is vendored top-level, never nested.
3. **Edges are mandatory.** `graph_boost` is the measured win and it is identically zero
   without declared edges, so a corpus with no edges is refused rather than silently
   degraded to BM25.
4. **`rag_evaluator` is never shipped.** It is a proprietary dev/CI gate; nothing in this
   package imports it.
"""

from __future__ import annotations

from .admit import Admission, admit
from .declare import DeclaredCorpus, EdgeDeclaration, NoDeclaredEdges, SelfLoop, declare
from .diagnose import Diagnosis, Finding, diagnose
from .guard import (
    GuardUnavailable,
    IngestionPolicy,
    ScreeningReport,
    content_hash,
    screen_corpus,
)
def __getattr__(name):
    if name in {"answer", "open_pipeline"}:
        from . import retrieve
        return getattr(retrieve, name)
    raise AttributeError(name)


__version__ = "0.3.0"

__all__ = [
    "__version__",
    # L2 — declare
    "declare",
    "DeclaredCorpus",
    "EdgeDeclaration",
    "NoDeclaredEdges",
    "SelfLoop",
    # diagnosis — where the declaration is missing information
    "diagnose",
    "Diagnosis",
    "Finding",
    # L4 — screen before declaring
    "screen_corpus",
    "IngestionPolicy",
    "ScreeningReport",
    "GuardUnavailable",
    "content_hash",
    # L3/L5 — retrieve + receipt
    "answer",
    "open_pipeline",
    # L7 — admit
    "admit",
    "Admission",
]
