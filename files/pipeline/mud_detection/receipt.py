"""Receipts — every verdict becomes a tamper-evident journal row.

A verdict nobody can re-check is an opinion. Journaling each one into the `sqlite3-sag`
hash chain makes the gate's history verifiable: an auditor can replay the chain, confirm
nothing was edited after the fact, and see exactly which change was admitted on what
evidence. That is the change-control surface a regulated buyer needs alongside the
per-answer receipts the retrieval engine already emits.

One hard constraint from the journal's payload gate: **metadata must be float-free**.
Cross-language canonical hashing is not byte-identical for floats, so every rho, delta
and interval bound is formatted to a string before it is hashed. Each layer's
``as_dict()`` already does this; this module asserts it rather than trusting it.
"""

from __future__ import annotations

from typing import Any

MUD_KIND = "sag.mud"


def _assert_float_free(obj: Any, path: str = "metadata") -> None:
    """Fail loudly here rather than at the journal boundary, with a precise path."""
    if isinstance(obj, float):
        raise TypeError(
            f"{path}: raw float in journal payload — format it as a string "
            '("{:.6f}") before journaling; the payload gate refuses floats '
            "because cross-language formatting is not byte-identical"
        )
    if isinstance(obj, dict):
        for key, value in obj.items():
            _assert_float_free(value, f"{path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for i, value in enumerate(obj):
            _assert_float_free(value, f"{path}[{i}]")


def open_journal(path: str):
    """Open the mud journal with ``sag.mud`` registered (register-before-emit)."""
    from sqlite3_sag import DEFAULT_KINDS, JournalSchema, SagJournal

    kinds = tuple(dict.fromkeys((*DEFAULT_KINDS, MUD_KIND)))
    return SagJournal.open(path, JournalSchema(kinds=kinds))


def journal_verdict(
    path: str,
    *,
    label: str,
    verdict: str,
    why: str,
    screen: Any,
    measurement: Any,
    power: Any,
    screen_agreed: bool,
    seed: int,
) -> dict[str, object]:
    """Append one verdict to the chain; return its coordinates.

    The chain coordinates are stamped from what the journal actually wrote — they are
    never computed before the write, which would be circular.
    """
    metadata: dict[str, Any] = {
        "label": label,
        "verdict": verdict,
        "seed": seed,
        "screen_agreed": screen_agreed,
        "screen": screen.as_dict(),
        "measurement": measurement.as_dict(),
        "power": power.as_dict(),
    }
    _assert_float_free(metadata)

    content = f"[{verdict}] {label}: {why}"
    journal = open_journal(path)
    try:
        res = journal.remember(
            content=content,
            kind=MUD_KIND,
            tags=sorted({verdict, label, screen.verdict}),
            metadata=metadata,
        )
        chain = journal.verify()
        return {
            # remember() omits seq/row_hash on a duplicate-id no-op — never index
            "seq": res.get("seq"),
            "row_hash": res.get("row_hash"),
            "id": res.get("id"),
            "head_hash": journal.head_hash(),
            "verified": bool(chain.get("ok")),
            "kind": MUD_KIND,
        }
    finally:
        journal.close()


def verify(path: str) -> dict[str, object]:
    """Re-walk the chain. ``ok`` False means a row was edited after it was written."""
    journal = open_journal(path)
    try:
        return journal.verify()
    finally:
        journal.close()


def history(path: str, limit: int = 20) -> list[dict[str, Any]]:
    """Recent verdicts, newest first — the gate's own track record."""
    journal = open_journal(path)
    try:
        return journal.recent(limit=limit, kind=MUD_KIND)
    finally:
        journal.close()
