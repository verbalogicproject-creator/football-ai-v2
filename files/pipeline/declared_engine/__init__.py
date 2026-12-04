"""declared-engine — the unified declared hybrid-RAG engine (first face of the one engine).

The shared substrate two shipped instances (declared-grep, declared-context) both proved,
extracted into one engine: **ingest a declared corpus → hybrid retrieve (BM25 + structural +
optional dense, RRF-fused) → pack to a token budget → emit ONE verifiable audit receipt per
answer, chained into a tamper-evident SAG journal.**

    from declared_engine import Engine, from_corpus, from_frontmatter_rag

    eng = Engine.open("runs.db")
    ans = eng.query_source(from_corpus(corpus, corpus_root=root), task, pack=True, budget=6000)
    assert ans.verified            # this answer is on the tamper-evident chain

Declared over inferred. Refuse-to-pretend. Pure-Python, pure-stdlib, $0, offline. Dense and
LLM are optional boosters that degrade byte-identically to absent.
"""

from __future__ import annotations

from .answer import Answer
from .engine import Engine, query
from .ingest import (
    CorpusHandle,
    IngestSource,
    as_source,
    from_corpus,
    from_frontmatter_rag,
    to_handle,
)
from .pack import estimate_tokens, pack, pack_diverse, run_pack
from .receipt import StageReceipt, UntraceableRun, build_stage_receipts, provenance, trace, write_jsonl
from .retrieve import project, retrieve_ranked, score
from .run import SAG_RUN_KIND, RunReceipt, bind_and_journal, build_run_receipt, summary_line

__version__ = "0.1.0"

__all__ = [
    # engine
    "Engine",
    "query",
    "Answer",
    # ingest seam
    "IngestSource",
    "CorpusHandle",
    "as_source",
    "to_handle",
    "from_corpus",
    "from_frontmatter_rag",
    # retrieval
    "retrieve_ranked",
    "score",
    "project",
    # packing
    "pack",
    "pack_diverse",
    "run_pack",
    "estimate_tokens",
    # per-hit receipts
    "StageReceipt",
    "build_stage_receipts",
    "trace",
    "provenance",
    "write_jsonl",
    "UntraceableRun",
    # run receipt (the audit spine)
    "RunReceipt",
    "build_run_receipt",
    "bind_and_journal",
    "summary_line",
    "SAG_RUN_KIND",
    "__version__",
]
