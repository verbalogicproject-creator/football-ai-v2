"""Build the local league sidecar or replay the frozen development prompts."""

import argparse
import json
import os
from statistics import median, quantiles
from pathlib import Path
import runpy
import sys
from time import perf_counter
from urllib.request import urlopen
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline"))
from kg_rag_pipeline import (
    bilingual_hybrid as hybrid,
    bilingual_supporters as supporters,
)

RELEASE = ROOT / "release/europe"
ARCHIVE = supporters.PACKS / "history-europe.json.gz"
FIXTURE_HASHES = {
    "PD": "51ca3d53f32080f9a2c7f0686f35d3cb75524ee6958e2d32dfc49267cfa4c3dd",
    "SA": "7c718d57e81c3398fed65b58128ec08de9936805347f98c75d72d1c9354e2f29",
}


def peak_bytes():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (key, ctypes.c_size_t)
                for key in (
                    "peak",
                    "working",
                    "qpp",
                    "qp",
                    "qnp",
                    "qn",
                    "page",
                    "peakpage",
                )
            ]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        if ctypes.windll.psapi.GetProcessMemoryInfo(
            wintypes.HANDLE(-1), ctypes.byref(counters), counters.size
        ):
            return counters.peak
    else:
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
            1 if sys.platform == "darwin" else 1024
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("route", choices=["build", "baseline", "dense", "fusion", "rerank"])
    ap.add_argument("--league", default="SA", choices=["SA", "PD", "DED"])
    ap.add_argument("--embed-port", type=int, default=18051)
    ap.add_argument("--rerank-port", type=int, default=18047)
    ap.add_argument("--directory", type=Path, default=ROOT / ".runtime/hybrid")
    args = ap.parse_args()
    edition = RELEASE / "staging" / args.league / "edition.json"
    route = args.route
    env = {f"FOOTBALL_{args.league}_RETRIEVAL": route}
    index = reranker = None
    if route != "baseline":
        model = hybrid.LocalModel(args.embed_port)
        path = hybrid.build(edition, ARCHIVE, args.directory, model)
        if route == "build":
            print(path)
            return
        index = hybrid.open_index(path, path.stat().st_mtime_ns, args.embed_port)
        env[f"FOOTBALL_{args.league}_INDEX"] = str(path)
        env.update(
            FOOTBALL_EMBED_PORT=str(args.embed_port),
            FOOTBALL_RERANK_PORT=str(args.rerank_port),
        )
        if route == "rerank":
            reranker = hybrid.local_reranker(args.rerank_port)
    fixture = RELEASE / ("development-" + args.league + ".json")
    if args.league not in FIXTURE_HASHES:
        ap.error("This league has no frozen retrieval development set")
    if hybrid.file_digest(fixture) != FIXTURE_HASHES[args.league]:
        raise ValueError("Development fixture changed")
    cases = json.loads(fixture.read_bytes())
    passages = json.loads(edition.read_bytes())["passages"]
    api = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
    with patch.dict(os.environ, env):
        runtime = api["runtime_digests"]()
    evaluator_hash = hybrid.file_digest(Path(__file__))
    rows = []
    observed = {}
    if index:
        original_rank = index.rank

        def timed_rank(cid, question, route, reranker=None):
            start = perf_counter()
            result = original_rank(cid, question, route, reranker)
            observed[(str(cid), question)] = result, 1000 * (perf_counter() - start)
            return result

        index.rank = timed_rank
    with patch.dict(os.environ, env), api["candidate_client"](
        args.league,
        edition.read_bytes(),
        {r["club"] for r in cases},
        diagnose=route == "baseline",
        request_timeout=120,
    ) as client:
        for n, case in enumerate(cases):
            key = case["club"]
            expected = {
                "history-eu-" + supporters.digest(passages[r]) for r in case["refs"]
            }
            response = client.post(
                "/api/projects/holdout/fans/chat",
                json=dict(
                    club_id=f"{args.league}-2026-{key}",
                    message=case["question"],
                    timezone="UTC",
                    conversation_id=f"development-{route}-{n}",
                ),
            )
            response.raise_for_status()
            body = response.json()
            chat_ms = client.last_http_ms
            if index:
                query_key = (key, case["question"])
                if query_key not in observed:
                    index.rank(key, case["question"], route, reranker)
                ranked, rank_ms = observed.pop(query_key)
            else:
                ranked = [r["ref"] for r in client.ranking["candidates"]]
                rank_ms = None
            refs = {s["ref"] for s in body.get("sources", [])}
            reopened = []
            for ref in sorted(refs):
                doc = client.get(f"/api/projects/holdout/source/{ref}")
                payload = doc.json()
                reopened.append(
                    doc.ok
                    and payload.get("ref", ref) == ref
                    and bool(payload.get("original") or payload.get("effective"))
                )
            answer = body["response"]
            passed = (
                expected <= refs and case["answer"] in answer
                if expected
                else answer == supporters.COPY[case["lang"]]["gap"]
            )
            rows.append(
                dict(
                    club=key,
                    lang=case["lang"],
                    question=case["question"],
                    ranked=ranked,
                    selected=sorted(refs),
                    answer=answer,
                    complete=expected <= set(ranked) if expected else None,
                    exact_behavior=passed,
                    negative_with_sources=bool(not expected and refs),
                    citations=reopened,
                    rank_ms=rank_ms,
                    chat_ms=chat_ms,
                )
            )
    if index:
        del index.rank

    def percentiles(values):
        return [median(values), quantiles(values, n=100, method="inclusive")[94]]

    report = dict(
        route=route,
        fixture=FIXTURE_HASHES[args.league],
        edition=hybrid.file_digest(edition),
        archive=hybrid.file_digest(ARCHIVE),
        index_bytes=path.stat().st_size if index else 0,
        embedding=index.pins["model"] if index else None,
        reranker=reranker.sha if reranker else None,
        evaluator_peak_working_set_bytes=peak_bytes(),
        languages={},
        rows=rows,
    )
    with patch.dict(os.environ, env):
        if runtime != api["runtime_digests"]() or evaluator_hash != hybrid.file_digest(
            Path(__file__)
        ):
            raise ValueError("Inputs changed during development replay")
        report["runtime_sha256"] = runtime
    report["evaluator_sha256"] = hybrid.file_digest(Path(__file__))
    report["model_servers"] = {}
    for role, service in (
        ("embedding", index.model if index else None),
        ("reranker", reranker),
    ):
        if service:
            with urlopen(
                service.base.removesuffix("/v1") + "/props", timeout=5
            ) as response:
                props = json.load(response)
            report["model_servers"][role] = dict(
                endpoint=service.base,
                model=service.model,
                sha256=service.sha,
                build=props["build_info"],
                context=props["default_generation_settings"]["n_ctx"],
                slots=props["total_slots"],
            )
    for lang in sorted({r["lang"] for r in rows}):
        group = [r for r in rows if r["lang"] == lang]
        report["languages"][lang] = dict(
            cases=len(group),
            positive=sum(r["complete"] is not None for r in group),
            complete=sum(r["complete"] is True for r in group),
            exact_behavior=sum(r["exact_behavior"] for r in group),
            negative_with_sources=sum(r["negative_with_sources"] for r in group),
            citations_returned=sum(len(r["citations"]) for r in group),
            citations_reopened=sum(sum(r["citations"]) for r in group),
            chat_ms_p50_p95=percentiles([r["chat_ms"] for r in group]),
            rank_ms_p50_p95=(
                percentiles([r["rank_ms"] for r in group]) if index else None
            ),
        )
    out = RELEASE / "staging" / args.league / ("development-" + route + ".json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(report["languages"], flush=True)


if __name__ == "__main__":
    main()
