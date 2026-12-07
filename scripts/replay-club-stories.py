"""Replay reviewed story pairs through the offline chat and source routes."""

import argparse
import gzip
import hashlib
import json
import os
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP / "files/pipeline"), str(APP / "files/pipeline/tests")]
from test_league_import import ASGIClient
from kg_rag_pipeline import (
    football_data,
    fan_research,
    supporter_history,
    fan_voice,
    grounded_voice,
)
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install
from kg_rag_pipeline.wiki_bundles import bundle_claim


def replay(batches, edition, workspace):
    install("football", workspace)

    def offline(*args):
        raise OSError("Frozen replay")

    client = ASGIClient(create_app(workspace, fetch_resource=offline))
    rows = []
    for pair in batches:
        conversation = None
        club = pair["club_id"]
        for turn in pair["turns"]:
            body = dict(club_id=f"PL-2026-{club}", message=turn["question"])
            if conversation:
                body["conversation_id"] = conversation
            response = client.post("/api/projects/enrichment/fans/chat", json=body)
            assert response.status_code == 200, response.text
            result = response.json()
            conversation = result["conversation_id"]
            sources = []
            for link in result["sources"]:
                opened = client.get(link["url"])
                assert opened.status_code == 200, opened.text
                citation = opened.json().get("citation", {})
                sources.append(
                    dict(
                        ref=link["ref"],
                        url=citation.get("url"),
                        passage=citation.get("passage"),
                    )
                )
            delivered = result["response"]
            exact = delivered == turn.get("answer") and any(
                s["url"] == turn.get("url") and s["passage"] == turn.get("quote")
                for s in sources
            )
            if edition and not turn.get("gap") and not exact:
                raise ValueError(f"{club} {body['message']} -> {delivered}")
            rows.append(
                dict(
                    club_id=club,
                    topic=pair["topic"],
                    question=body["message"],
                    response=delivered,
                    sources=sources,
                    exact=exact,
                )
            )
    return rows


def load_stories(path):
    stories, evidence = {}, {}
    for club, bundle in json.loads(gzip.decompress(path.read_bytes())).items():
        for i, claim in enumerate(bundle["claims"]):
            item = bundle_claim(bundle, i)
            item["ref"] = f"history-{bundle['job_id']}-{i}"
            stories.setdefault(int(club), []).append(item)
            evidence[item["ref"]] = item
    return stories, evidence


def inspect_voice_pairs(pairs, directory):
    """Capture the serialized provider requests before sending them."""
    captures = []
    for mode in ("luna", "local"):

        def inspect_luna(connection, method, path, body, headers):
            captures.append(json.loads(json.loads(body)["input"]))
            raise OSError("Captured Luna request")

        def inspect_local(request, **kwargs):
            user = json.loads(request.data)["messages"][-1]["content"]
            captures.append(json.loads(user))
            raise OSError("Captured local request")

        env = dict(
            FOOTBALL_VOICE_PROJECT="enrichment" if mode == "local" else "unused",
            FOOTBALL_VOICE_MODEL="local",
            FOOTBALL_VOICE_URL="http://localhost",
            FOOTBALL_VOICE_TOKEN="capture",
        )
        with patch.dict(os.environ, env), patch.object(
            fan_voice, "credential", return_value="capture"
        ), patch.object(
            fan_voice.http.client.HTTPSConnection, "request", inspect_luna
        ), patch.object(
            grounded_voice, "urlopen", inspect_local
        ):
            start = len(captures)
            delivered = replay(pairs, True, directory / mode)
            observed = captures[start:]
            if len(observed) != len(delivered):
                raise ValueError(f"{mode} did not receive every turn")
            for payload, row in zip(observed, delivered):
                # Both local rendering paths receive the same evidence under their native contract.
                field = "evidence" if mode == "luna" else (
                    "verified_context" if "verified_context" in payload else "facts"
                )
                if payload[field] != [row["response"]]:
                    raise ValueError(f"Lost detail before {mode}: {row['question']}")
                payload.clear()
                payload.update(
                    provider=mode,
                    question=row["question"],
                    evidence=row["response"],
                    refs=[s["ref"] for s in row["sources"]],
                )
    return captures


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch", type=Path, nargs="+", required=True)
    p.add_argument("--edition", type=Path)
    p.add_argument("--voice-check", action="store_true")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    pairs = [
        pair
        for path in args.batch
        for pair in json.loads(path.read_text(encoding="utf-8-sig"))
    ]
    stories, evidence = load_stories(args.edition) if args.edition else ({}, {})
    pack = APP / "files/pipeline/kg_rag_pipeline/packs/football"
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        stack.enter_context(
            patch.object(football_data, "utc", return_value="2026-12-05T12:00:00Z")
        )
        if (
            not args.edition
            or args.edition.resolve() != (pack / "stories-PL.json.gz").resolve()
        ):
            stack.enter_context(patch.object(fan_research, "STORIES", stories))
            stack.enter_context(patch.dict(supporter_history.EVIDENCE, evidence))
        with patch.object(fan_voice, "credential", return_value=None), patch.object(
            grounded_voice, "configured", return_value=None
        ):
            rows = replay(pairs, args.edition, Path(tmp) / "offline")
        output = dict(
            base_sha256=hashlib.sha256(
                (pack / "research-PL.json.gz").read_bytes()
            ).hexdigest(),
            rows=rows,
        )
        if args.voice_check:
            if not args.edition:
                p.error("--voice-check requires --edition")
            representatives = [
                pair for pair in pairs if int(pair["club_id"]) in (63, 71)
            ]
            output["provider_context"] = inspect_voice_pairs(representatives, Path(tmp))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(len(rows), "turns;", sum(r["exact"] for r in rows), "exact cited answers")
