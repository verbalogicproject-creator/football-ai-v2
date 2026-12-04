"""``mud-detect`` — screen, gate, and verify from the shell.

    mud-detect screen  --base b.json --candidate c.json [--gold g.json] [--nuisance degree=d.json]
    mud-detect gate    --base b.json --candidate c.json --gold g.json [--contexts x.json] [--journal mud.db]
    mud-detect verify  --journal mud.db
    mud-detect history --journal mud.db

Exit codes are meaningful, so this drops straight into CI as a regression gate:
``0`` admitted (SYNTHESIS / PASS), ``1`` refused (MUD / LIKELY_MUD), ``2`` undecided
(NOT_ESTABLISHED / REDUNDANT / CAUTION), ``3`` bad input. Undecided is deliberately not
a pass: "we could not tell" must never be mistaken for "it is safe".
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_REFUSED, EXIT_UNDECIDED, EXIT_INPUT = 0, 1, 2, 3

_ADMIT = {"SYNTHESIS", "PASS"}
_REFUSE = {"MUD", "LIKELY_MUD", "REFUSED"}


def _load(path: str) -> Any:
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"cannot read {path}: {exc}")


def _nuisance(pairs: list[str] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in pairs or []:
        if "=" not in item:
            raise SystemExit(f"--nuisance expects name=path.json, got {item!r}")
        name, path = item.split("=", 1)
        out[name] = _load(path)
    return out


def _emit(payload: dict[str, Any], as_json: bool, lines: list[str]) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for line in lines:
            print(line)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mud-detect", description=__doc__.split("\n")[0])
    p.add_argument("--json", action="store_true", help="emit the full record as JSON")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--base", required=True)
        sp.add_argument("--candidate", required=True)
        sp.add_argument("--gold")
        sp.add_argument("--nuisance", action="append", metavar="NAME=PATH")
        sp.add_argument("-k", type=int, default=10)

    common(sub.add_parser("screen", help="layers 1-4, no evaluation run"))

    g = sub.add_parser("gate", help="all six layers, optionally receipted")
    common(g)
    g.add_argument("--contexts")
    g.add_argument("--journal")
    g.add_argument("--label", default="candidate")
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("--iterations", type=int, default=10_000)

    v = sub.add_parser("verify", help="re-walk the receipt chain")
    v.add_argument("--journal", required=True)

    h = sub.add_parser("history", help="recent verdicts")
    h.add_argument("--journal", required=True)
    h.add_argument("--limit", type=int, default=20)

    a = p.parse_args(argv)

    if a.cmd == "verify":
        from .receipt import verify

        r = verify(a.journal)
        _emit(r, a.json, [
            f"chain: {'OK' if r.get('ok') else 'BROKEN'}  checked={r.get('checked')}",
            f"head:  {r.get('head_hash')}",
            *([] if r.get("ok") else [
                f"BREAK: {r.get('break')} at seq={r.get('at_seq')} "
                f"(expected {r.get('expected')}, found {r.get('found')})"
            ]),
        ])
        return EXIT_OK if r.get("ok") else EXIT_REFUSED

    if a.cmd == "history":
        from .receipt import history

        rows = history(a.journal, limit=a.limit)
        _emit({"history": rows}, a.json,
              [f"{r.get('created_at', '?')}  {r.get('content', '')}" for r in rows])
        return EXIT_OK

    base, cand = _load(a.base), _load(a.candidate)
    gold = _load(a.gold) if a.gold else None
    nz = _nuisance(a.nuisance)

    if a.cmd == "screen":
        from .screen import screen

        sv = screen(cand, base, gold=gold, nuisance=nz, k=a.k)
        _emit(sv.as_dict(), a.json,
              [f"SCREEN: {sv.verdict}  (layer: {sv.layer})", f"  {sv.why}"])
        if sv.verdict in _REFUSE:
            return EXIT_INPUT if sv.verdict == "REFUSED" else EXIT_REFUSED
        return EXIT_OK if sv.verdict in _ADMIT else EXIT_UNDECIDED

    from .gate import gate

    if gold is None:
        raise SystemExit("gate requires --gold")
    mv = gate(
        cand, base, gold,
        contexts=_load(a.contexts) if a.contexts else None,
        nuisance=nz, k=a.k, seed=a.seed, iterations=a.iterations,
        journal_path=a.journal, label=a.label,
    )
    lines = [
        f"VERDICT: {mv.verdict}",
        f"  {mv.why}",
        f"  screen: {mv.screen.verdict} ({mv.screen.layer}); agreed={mv.screen_agreed}",
        f"  overall: n={mv.measurement.overall.n} "
        f"delta={mv.measurement.overall.delta.delta:+.4f} "
        f"CI[{mv.measurement.overall.delta.lo:+.4f},{mv.measurement.overall.delta.hi:+.4f}] "
        f"p={mv.measurement.overall.delta.p_value:.4f}",
    ]
    lines += [
        f"  {c.context:>6}: n={c.n} delta={c.delta.delta:+.4f} "
        f"{'REGRESSION' if c.regressed else ''}"
        for c in mv.measurement.per_context
    ]
    if mv.power.warnings:
        lines += [f"  warn: {w}" for w in mv.power.warnings]
    if mv.receipt:
        lines.append(
            f"  receipt: seq={mv.receipt.get('seq')} "
            f"verified={mv.receipt.get('verified')} head={mv.receipt.get('head_hash')}"
        )
    _emit(mv.as_dict(), a.json, lines)

    if mv.verdict == "SYNTHESIS":
        return EXIT_OK
    if mv.verdict == "MUD":
        return EXIT_REFUSED
    return EXIT_UNDECIDED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
