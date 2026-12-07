"""Evaluate Football-AI's frozen candidate order with the sibling cookbook; optionally replay a fixed historical sample on BGE."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, median
import sys
from time import perf_counter
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_bytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--cookbook", type=Path, default=ROOT.parents[1] / "kg-rag-cookbook"
    )
    ap.add_argument(
        "--endpoint",
        action="append",
        default=[],
        help="Loopback llama.cpp /v1/rerank endpoint; repeat to compare devices",
    )
    ap.add_argument("--model", help="Exact model ID advertised by all endpoints")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    src = args.cookbook.resolve() / "src"
    sys.path.insert(0, str(src))
    from nlke_hybrid.config import HybridConfig
    from nlke_hybrid.providers import BGEReranker
    from nlke_hybrid.evaluation import _rank_metrics

    adapters = {}
    for url in args.endpoint:
        u = urlsplit(url)
        if (
            u.hostname not in {"localhost", "127.0.0.1", "::1"}
            or u.path != "/v1/rerank"
            or not args.model
        ):
            ap.error("Provide a loopback /v1/rerank endpoint and its model ID")
        cfg = {
            "services": {
                "reranker": {
                    "endpoint": url,
                    "health_endpoint": url.rsplit("/v1/", 1)[0] + "/health",
                    "model": args.model,
                }
            },
            "enforcement": {"retry_attempts": 1},
        }
        adapter = BGEReranker(HybridConfig(src, src.parent / "hybrid-rag.json", cfg))
        if not adapter.health()["healthy"]:
            raise ValueError(f"Model identity or readiness check failed at {url}")
        adapters[url] = adapter
    report = {
        "model": args.model,
        "metric": "MRR@10 for first member of the recorded sufficient evidence set; completion rank requires every member",
        "cookbook_sha256": {
            f: sha256((src / "nlke_hybrid" / f).read_bytes()).hexdigest()
            for f in ("evaluation.py", "providers.py")
        },
        "leagues": {},
        "sample": [],
    }
    for code in ("SA", "PD", "DED"):
        stage = ROOT / "release/europe/staging" / code
        diagnostics = read(stage / "retrieval-diagnostics.json")
        chat = read(stage / "holdout.json")
        if diagnostics["chat_receipt_sha256"] != chat["receipt_sha256"]:
            raise ValueError("Ranking diagnosis and chat receipts differ")
        turns = {
            t["id"]: t
            for c in read(ROOT / f"files/research/europe/holdout-{code}.json")[
                "clubs"
            ].values()
            for t in c["turns"]
        }
        receipts = {
            key: row
            for club in chat["clubs"].values()
            for key, row in club["receipts"].items()
        }
        ranked = []
        eligible = defaultdict(list)
        for key, c in diagnostics["cases"].items():
            if not c["support_known"]:
                continue
            refs = c["considered"]
            witness = {refs[i - 1] for i in c["top10_witness"]}
            _, rr, _ = _rank_metrics(refs, witness, 10)
            ranked.append((rr, bool(witness)))
            candidates = receipts[key]["ranking"]["candidates"]
            if refs != [r["ref"] for r in candidates]:
                raise ValueError("Candidate order differs")
            if (
                c["topic"] in ("victory", "setback", "change", "supporters")
                and len(candidates) >= 3
            ):
                eligible[c["lang"]].append((key, candidates, witness))
        report["leagues"][code] = {
            "receipt": diagnostics["receipt_sha256"],
            "support_known": len(ranked),
            "excluded": len(turns) - len(ranked),
            "hits": sum(v for _, v in ranked),
            "first_witness_mrr10": mean(rr for rr, _ in ranked),
        }
        if not adapters:
            continue
        for lang, rows in eligible.items():
            for key, candidates, witness in sorted(
                rows, key=lambda r: sha256(r[0].encode()).hexdigest()
            )[:2]:
                refs = [c["ref"] for c in candidates]
                docs = [
                    c.get("extraction")
                    or c["source"].get("passage")
                    or json.dumps(c["source"], ensure_ascii=False, sort_keys=True)
                    for c in candidates
                ]

                def completion(order):
                    return (
                        max(order.index(ref) + 1 for ref in witness)
                        if witness
                        else None
                    )

                item = {
                    "case": key,
                    "size": len(refs),
                    "baseline_complete_at": completion(refs),
                    "runs": {},
                }
                for url, adapter in adapters.items():
                    start = perf_counter()
                    scores = adapter.rerank(turns[key]["question"], docs)
                    order = [
                        refs[i]
                        for i in sorted(range(len(refs)), key=lambda i: -scores[i])
                    ]
                    item["runs"][url] = {
                        "ms": round((perf_counter() - start) * 1000, 1),
                        "complete_at": completion(order),
                        "order": order,
                    }
                report["sample"].append(item)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    for url in adapters:
        print(
            url, "median ms", median(row["runs"][url]["ms"] for row in report["sample"])
        )
    print(report["leagues"])


if __name__ == "__main__":
    main()
