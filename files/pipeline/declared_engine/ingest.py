"""The ingest seam — how a declared corpus enters the engine.

The two shipped instances build a corpus two different ways: declared-context parses
``.ngf.md`` maps into a ``Corpus`` (``conn`` + a ``declared_core.CorpusSchema``);
declared-grep wraps a ``FrontmatterRAG`` (whose compiled ``CorpusSchema`` lives on
``.corpus``, not ``.schema``). Both reduce to the same thing the retrieval core needs:
**a SQLite connection + a declared ``CorpusSchema``.**

:class:`CorpusHandle` is that minimal contract, and :class:`IngestSource` is the seam.
v1 ships only *batch* sources (a corpus built up-front). The seam is deliberately the
one place a future *streaming* source (perception events, continuous re-ingest) can plug
in — its ``open()`` returns a handle whose ``conn`` is appended to over time — **without
changing the retrieval, packing, or receipt code at all**. Build the door, not the room.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, runtime_checkable


@dataclass
class CorpusHandle:
    """The minimal batch contract: a connection + a declared ``CorpusSchema``.

    ``schema`` is a ``declared_core.CorpusSchema`` (what ``hybrid_query`` needs).
    ``close`` releases the source. ``meta`` carries source-scoped facts the engine
    uses but never depends on for retrieval — e.g. ``source_id`` (labels the audit
    receipt) and ``corpus_root`` (the root the token estimator resolves paths against).
    """

    conn: sqlite3.Connection
    schema: Any
    close: Callable[[], None] = lambda: None
    meta: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class IngestSource(Protocol):
    """Anything that can yield a :class:`CorpusHandle`. The streaming seam.

    A batch source builds (or attaches) the corpus and returns the handle. A future
    streaming source implements the *same* method; its handle's ``conn`` simply keeps
    receiving rows. The engine only ever calls ``open()`` and touches ``handle.conn`` +
    ``handle.schema`` — that single coupling surface is why a stream fits later.
    """

    def open(self) -> CorpusHandle: ...


@dataclass
class _StaticSource:
    """Wrap an already-built :class:`CorpusHandle` as an :class:`IngestSource`."""

    handle: CorpusHandle

    def open(self) -> CorpusHandle:
        return self.handle


def as_source(handle: CorpusHandle) -> IngestSource:
    """Adapt a ready :class:`CorpusHandle` to the :class:`IngestSource` seam."""
    return _StaticSource(handle)


def to_handle(source: "IngestSource | CorpusHandle") -> CorpusHandle:
    """Coerce a source-or-handle to a :class:`CorpusHandle` (opens a source)."""
    if isinstance(source, CorpusHandle):
        return source
    opener = getattr(source, "open", None)
    if callable(opener):
        handle = opener()
        if not isinstance(handle, CorpusHandle):
            raise TypeError("IngestSource.open() must return a CorpusHandle")
        return handle
    raise TypeError(f"expected a CorpusHandle or IngestSource, got {type(source).__name__}")


# ── adapters for the two shipped instances (proof the seam already generalizes) ──

def from_corpus(
    corpus: Any, *, corpus_root: str | None = None, source_id: str = "declared-context"
) -> CorpusHandle:
    """Adapt a declared-context ``Corpus`` (``.conn`` + ``.schema`` = CorpusSchema)."""
    meta: dict[str, Any] = {"source_id": source_id}
    if corpus_root is not None:
        meta["corpus_root"] = str(corpus_root)
    return CorpusHandle(conn=corpus.conn, schema=corpus.schema, close=corpus.close, meta=meta)


def from_frontmatter_rag(rag: Any, *, source_id: str = "declared-grep") -> CorpusHandle:
    """Adapt a declared-grep ``FrontmatterRAG``.

    The compiled ``CorpusSchema`` lives on ``rag.corpus`` (``rag.schema`` is the
    higher-level ``FrontmatterSchema``); this remap is the one non-obvious fact the
    seam encodes. ``SagJournal`` has the identical shape, so the pattern generalizes.
    """
    close = getattr(rag, "close", None) or (lambda: rag.conn.close())
    return CorpusHandle(conn=rag.conn, schema=rag.corpus, close=close, meta={"source_id": source_id})
