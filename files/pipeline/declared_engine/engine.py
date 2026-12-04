"""The engine — the one object that runs the whole pipeline and owns the audit journal.

    eng = Engine.open("runs.db")                 # or ":memory:" (ephemeral audit journal)
    eng.ingest(from_corpus(corpus, corpus_root=root))   # or from_frontmatter_rag(idx)
    ans = eng.query("wire the payment webhook", pack=True, budget=6000)
    assert ans.verified                          # this answer is on the tamper-evident chain

One active corpus handle at a time (matching FrontmatterRAG / Corpus), one SagJournal for
the run receipts. Every ``query`` composes ``retrieve → [pack] → per-hit receipts → RunReceipt
(chained sag.run) → verify``. The default path (``pack=False``) reproduces declared-grep; the
packed path (``pack=True``) reproduces declared-context — the two shipped instances this engine
was extracted from.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlite3_sag import DEFAULT_KINDS, JournalSchema, SagJournal

from .answer import Answer
from .ingest import CorpusHandle, IngestSource, to_handle
from .pack import run_pack
from .receipt import build_stage_receipts, write_jsonl
from .retrieve import project, retrieve_ranked
from .run import SAG_RUN_KIND, bind_and_journal, build_run_receipt


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Engine:
    """A declared hybrid-RAG engine with a built-in tamper-evident audit journal."""

    def __init__(self, journal: SagJournal) -> None:
        self.journal = journal
        self._active: CorpusHandle | None = None

    @classmethod
    def open(cls, journal_path: str = ":memory:", *, hash_key: Any = None) -> "Engine":
        """Open the engine with its audit journal at ``journal_path`` (``:memory:`` = ephemeral).

        The journal declares ``sag.run`` up front — register-before-emit, so an answer receipt
        can be chained the instant a query runs."""
        schema = JournalSchema(kinds=(*DEFAULT_KINDS, SAG_RUN_KIND))
        return cls(SagJournal.open(journal_path, schema, hash_key=hash_key))

    def ingest(self, source: "IngestSource | CorpusHandle") -> CorpusHandle:
        """Set the active corpus from a source (or a ready handle) and return the handle."""
        self._active = to_handle(source)
        return self._active

    def query(
        self,
        task: str,
        *,
        limit: int = 25,
        dense: Any | None = None,
        use_intent: bool = True,
        pack: bool = False,
        budget: int | None = None,
        pack_mode: str = "greedy",
        corpus_root: str | None = None,
        strict_sources: bool = False,
        project_hits: bool = False,
        jsonl_path: str | None = None,
    ) -> Answer:
        """Retrieve → [pack] → receipts → chained RunReceipt → verify, over the active corpus.

        ``pack=False`` emits ranked ``hits`` (grep-style); ``pack=True`` packs into ``budget``
        and emits ``kept``/``dropped`` (context-style). ``pack_mode="diverse"`` turns on the
        opt-in redundancy gate. ``strict_sources`` requires real RRF labels (no ``weighted``
        fallback). Every call chains exactly one ``sag.run`` receipt and returns it verified.
        """
        if self._active is None:
            raise RuntimeError("no active corpus; call ingest(source) first")
        handle = self._active
        root = corpus_root if corpus_root is not None else str(handle.meta.get("corpus_root", "."))

        result, ranked = retrieve_ranked(handle, task, limit=limit, dense=dense, use_intent=use_intent)

        if pack:
            kept, dropped, used = run_pack(ranked, mode=pack_mode, budget=budget, corpus_root=root)
        else:
            kept, dropped, used = ranked, [], 0

        ts = _now_iso()
        # Raises UntraceableRun on an untraceable KEPT hit BEFORE anything is journaled.
        stage_receipts = build_stage_receipts(task, kept, dropped, ts=ts, strict_sources=strict_sources)

        source_id = str(handle.meta.get("source_id", "unknown"))
        config = {
            "limit": limit,
            "use_intent": use_intent,
            "pack": pack,
            "budget": budget,
            "pack_mode": pack_mode,
            "strict_sources": strict_sources,
            "dense": dense is not None,
        }
        run_receipt = build_run_receipt(
            task,
            source_id=source_id,
            config=config,
            stage_receipts=stage_receipts,
            total_candidates=result.total_candidates,
            ts=ts,
        )
        bind_and_journal(self.journal, run_receipt)

        if jsonl_path:
            write_jsonl(stage_receipts, jsonl_path)

        return Answer(
            task=task,
            hits=[project(h) if project_hits else h for h in ranked],
            kept=kept if pack else [],
            dropped=dropped if pack else [],
            total_candidates=result.total_candidates,
            tokens_used=used,
            run_receipt=run_receipt,
            stage_receipts=stage_receipts,
            meta={"source_id": source_id, "mode": result.mode, "intent": result.intent},
        )

    def query_source(self, source: "IngestSource | CorpusHandle", task: str, **kw: Any) -> Answer:
        """One-shot: ingest ``source``, query, then close the source handle."""
        handle = self.ingest(source)
        try:
            return self.query(task, **kw)
        finally:
            try:
                handle.close()
            except Exception:
                pass
            self._active = None

    def verify(self) -> dict[str, Any]:
        """Verify the whole audit chain of run receipts (delegates to the journal)."""
        return self.journal.verify()

    def close(self) -> None:
        self.journal.close()


def query(source: "IngestSource | CorpusHandle", task: str, *, journal_path: str = ":memory:", **kw: Any) -> Answer:
    """Functional one-shot: open an engine, ingest, query, return the Answer."""
    eng = Engine.open(journal_path)
    return eng.query_source(source, task, **kw)
