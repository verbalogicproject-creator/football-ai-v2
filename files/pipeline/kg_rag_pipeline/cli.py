"""L6 — the thin CLI. Five verbs, JSON in, JSON out, and CI-shaped exit codes.

Deliberately thin. The interactive wizard and the JSON build-manifest front-end belong to
the builder cockpit (v0.2); this is the surface a pipeline — human or CI — needs to run a
declared corpus and gate a change to it.

Exit codes are the contract:

    0   ok, or an admitted change
    1   refused — the gate found evidence of harm, or redundancy
    2   undecided — the sample could not settle it. **NOT a pass.**
    3   bad input

`2` existing at all is the point. A gate that collapsed "we could not tell" into either
success or failure would be lying in one direction or the other.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .admit import EXIT_UNDECIDED, admit
from .declare import DanglingEdge, NoDeclaredEdges, declare
from .pack_store import configure_commands

EXIT_OK, EXIT_REFUSED, EXIT_BAD_INPUT = 0, 1, 3


class BadInput(Exception):
    """Unusable input. Carried to `main()` so every failure exits through one path.

    Raising `SystemExit` from a helper would bypass the documented exit-code contract —
    the code would be whatever `SystemExit` was given rather than `EXIT_BAD_INPUT`, and a
    caller importing `main()` as a function would get an exception instead of a code.
    """


def _load(path: str) -> object:
    try:
        return json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise BadInput(f"no such file: {path}") from None
    except json.JSONDecodeError as exc:
        raise BadInput(f"{path} is not valid JSON: {exc}") from None


def _corpus(args):
    nodes, edges = _load(args.nodes), _load(args.edges)
    try:
        return declare(nodes, edges, name=args.name, strict=not args.allow_dangling)
    except (NoDeclaredEdges, DanglingEdge, ValueError) as exc:
        raise BadInput(f"refused: {exc}") from None


def _strip_declaration(blob: dict) -> dict:
    """Drop `_`-prefixed keys — declaration files carry their provenance inline."""
    return {k: v for k, v in blob.items() if not k.startswith("_")}


def cmd_declare(args) -> int:
    corpus = _corpus(args)
    print(json.dumps(corpus.summary(), indent=2) if args.json else _human_summary(corpus))
    return EXIT_OK


def _human_summary(corpus) -> str:
    s = corpus.summary()
    lines = [f"corpus {s['name']}: {s['nodes']} nodes, {s['edges']} declared edges"]
    lines.append(f"  relations:      {', '.join(s['relations'])}")
    lines.append(f"  max degree:     {s['max_degree']}")
    lines.append(f"  isolated nodes: {s['isolated_nodes']}")
    return "\n".join(lines)


def cmd_diagnose(args) -> int:
    """Report where the corpus's declaration is missing information the task needs."""
    from .diagnose import diagnose

    corpus = _corpus(args)
    queries = _strip_declaration(_load(args.queries)) if args.queries else None
    gold = _strip_declaration(_load(args.gold)) if args.gold else None
    report = diagnose(corpus, queries=queries, gold=gold)

    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
        return EXIT_OK

    print(f"corpus {report.corpus} — {report.mode} diagnosis")
    for key, value in report.stats.items():
        print(f"  {key:<16} {value}")
    if not report.findings:
        print("\nno declaration gaps found by these checks.")
        return EXIT_OK
    print(f"\n{len(report.findings)} declaration gap(s), most severe first:\n")
    for f in report.findings:
        print(f"  [{f.severity.upper():<6}] {f.gap}  (affects {f.affects})")
        print(f"      {f.evidence}")
        if f.ceiling:
            print(f"      CEILING  {f.ceiling}")
        print(f"      DECLARE  {f.prescribe}\n")
    if report.mode == "cold":
        print("  cold diagnosis — pass --queries/--gold to add the retrieval-behaviour checks.")
    return EXIT_OK


def cmd_query(args) -> int:
    corpus = _corpus(args)
    from .retrieve import answer
    result = answer(corpus, args.task, limit=args.limit, journal_path=args.journal)
    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        for i, hit in enumerate(result.hits, 1):
            print(f"{i:>2}. {hit.node_id:<20} {hit.score:.4f}  "
                  f"lex={hit.lexical:.3f} graph={hit.graph:.3f}  via {'+'.join(hit.sources)}")
        if args.journal:
            print(f"\nreceipt: seq={result.receipt.get('seq')} "
                  f"verified={result.receipt.get('verified')}")
    return EXIT_OK


def cmd_rank(args) -> int:
    """Emit rankings for a whole query set — the input `gate` consumes."""
    corpus = _corpus(args)
    queries = _strip_declaration(_load(args.queries))
    from .retrieve import rankings
    out = rankings(corpus, queries, limit=args.limit)
    Path(args.out).write_text(json.dumps(out, indent=2)) if args.out else print(json.dumps(out, indent=2))
    if args.out:
        print(f"wrote {len(out)} rankings -> {args.out}")
    return EXIT_OK


def cmd_gate(args) -> int:
    base, candidate = _load(args.base), _load(args.candidate)
    gold = _strip_declaration(_load(args.gold))
    nuisance = {"degree": _load(args.degree)} if args.degree else None

    decision = admit(
        candidate, base, gold, nuisance=nuisance, k=args.k, seed=args.seed,
        iterations=args.iterations, journal_path=args.journal, label=args.label,
    )
    if args.json:
        print(json.dumps(decision.as_dict(), indent=2))
    else:
        print(f"screen:  {decision.screen_verdict}")
        print(f"verdict: {decision.verdict}")
        print(f"  {decision.why}")
        if args.journal:
            print(f"receipt: seq={decision.receipt.get('seq')} "
                  f"verified={decision.receipt.get('verified')}")
    return decision.exit_code


def cmd_verify(args) -> int:
    from mud_detection.receipt import verify

    report = verify(args.journal)
    print(json.dumps(report, indent=2) if args.json else
          f"ok={report['ok']} checked={report['checked']} break={report['break']}")
    return EXIT_OK if report["ok"] else EXIT_REFUSED


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kg-rag", description=__doc__.split("\n")[0])
    p.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="command", required=True)

    def corpus_args(sp):
        sp.add_argument("--nodes", required=True, help="JSON {node_id: text}")
        sp.add_argument("--edges", required=True, help="JSON list of declared edges")
        sp.add_argument("--name", default="corpus")
        sp.add_argument("--allow-dangling", action="store_true",
                        help="drop edges with unresolved endpoints instead of refusing")

    d = sub.add_parser("declare", help="build a declared corpus and report it")
    corpus_args(d)
    d.set_defaults(func=cmd_declare)

    dg = sub.add_parser("diagnose", help="find where the declaration is missing information")
    corpus_args(dg)
    dg.add_argument("--queries", help="JSON {query_id: text} — adds the behaviour checks")
    dg.add_argument("--gold", help="JSON {query_id: [node_id]} — required with --queries")
    dg.set_defaults(func=cmd_diagnose)

    q = sub.add_parser("query", help="retrieve over a declared corpus")
    corpus_args(q)
    q.add_argument("--task", required=True)
    q.add_argument("--limit", type=int, default=10)
    q.add_argument("--journal", help="chain the run into a tamper-evident sag.run journal")
    q.set_defaults(func=cmd_query)

    r = sub.add_parser("rank", help="emit rankings for a whole query set")
    corpus_args(r)
    r.add_argument("--queries", required=True, help="JSON {query_id: query_text}")
    r.add_argument("--limit", type=int, default=10)
    r.add_argument("--out", help="write to a file instead of stdout")
    r.set_defaults(func=cmd_rank)

    g = sub.add_parser("gate", help="decide whether a retrieval change may be admitted")
    g.add_argument("--base", required=True, help="rankings before the change")
    g.add_argument("--candidate", required=True, help="rankings after the change")
    g.add_argument("--gold", required=True)
    g.add_argument("--degree", help="JSON {node_id: degree} — screens for nuisance correlation")
    g.add_argument("--k", type=int, default=10)
    g.add_argument("--seed", type=int, default=0)
    g.add_argument("--iterations", type=int, default=10_000)
    g.add_argument("--journal")
    g.add_argument("--label", default="retrieval-change")
    g.set_defaults(func=cmd_gate)

    v = sub.add_parser("verify", help="re-walk a journal's hash chain")
    v.add_argument("--journal", required=True)
    v.set_defaults(func=cmd_verify)
    configure_commands(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BadInput as exc:
        print(f"kg-rag: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT


if __name__ == "__main__":
    raise SystemExit(main())
