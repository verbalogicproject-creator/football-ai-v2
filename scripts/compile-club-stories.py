"""Compile reviewed supporter questions against the club's pinned wiki-source edition."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from collections import defaultdict

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "files/pipeline"))
from kg_rag_pipeline.wiki_bundles import validate_bundle

PACK = APP / "files/pipeline/kg_rag_pipeline/packs/football"
REVIEW = APP / "release/enrichment"
OPENINGS = {
    "identity": "Tell me about our club identity",
    "ground_traditions": "Tell me about our ground and traditions",
    "legend": "Tell me about a club legend",
    "rivalry": "Tell me about one of our rivalries",
    "defining_match": "Tell me about a defining match",
    "turning_point": "Tell me about a turning point in our history",
}


def read_pins(cache, original):
    sources = defaultdict(list)
    if cache.is_file():
        return json.loads(gzip.decompress(cache.read_bytes()))
    for bundle in original.values():
        for claim in bundle["claims"]:
            src = claim["source"]
            sources[src["url"]].append(src)
    for path in sorted(cache.glob("*/pages.sqlite")):
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            for (raw,) in db.execute("select data from pages order by title"):
                page, blocks = json.loads(raw)
                for block in blocks:
                    sources[page["url"]].append(
                        dict(
                            type="wikipedia",
                            **page,
                            section=block["section"],
                            passage=block["text"],
                            location={
                                k: block[k]
                                for k in ("anchor", "path", "table")
                                if k in block
                            },
                        )
                    )
        finally:
            db.close()
    return sources


def compile_edition(batches, cache, pilot, save_pins=None):
    original = json.loads(gzip.decompress((PACK / "research-PL.json.gz").read_bytes()))
    pins = read_pins(cache.resolve(), original)
    groups = defaultdict(dict)
    for path in batches:
        for pair in json.loads(path.read_text(encoding="utf-8-sig")):
            club = str(pair["club_id"])
            topic = re.sub(r"[ /-]+", "_", pair["topic"].lower())
            if (
                club not in original
                or topic not in OPENINGS
                or topic in groups[club]
                or len(pair["turns"]) != 2
            ):
                raise ValueError(f"Invalid club, topic or pair: {club} {topic}")
            groups[club][topic] = pair["turns"]
    if not pilot and groups.keys() != original.keys():
        raise ValueError("Release requires the pinned 20-club roster")
    edition = {}
    used = defaultdict(list)
    for club, topics in sorted(groups.items()):
        if topics.keys() != OPENINGS.keys():
            raise ValueError(f"Incomplete club {club}: {list(topics)}")
        base = original[club]
        claims, gaps = [], []
        for topic, alias in OPENINGS.items():
            turns = topics[topic]
            focus = f"{base['subject']['label']} {topic.replace('_', ' ')}"
            for depth, turn in enumerate(turns):
                if turn.get("gap"):
                    gaps.append(dict(topic=topic, reason=turn["gap"]))
                    continue
                quote = turn["quote"]
                candidates = [
                    s
                    for s in pins.get(turn["url"], [])
                    if quote and quote in s["passage"]
                ]
                if not candidates:
                    raise ValueError(
                        f"Passage missing from pins: {club} {turn['question']}"
                    )
                src = min(candidates, key=lambda s: len(s["passage"]))
                if src not in used[turn["url"]]:
                    used[turn["url"]].append(src)
                claim = dict(
                    subject=base["subject"]["id"],
                    object=None,
                    predicate="research_fact",
                    topic=topic,
                    value=turn["answer"],
                    status="accepted",
                    valid_at=None,
                    source={**src, "passage": quote},
                    question=turn["question"],
                    focus=focus,
                    aliases=turn.get("aliases", [])
                    + (["Tell me more"] if depth else [alias]),
                )
                if depth:
                    claim["required_focus"] = focus
                claims.append(claim)
        bundle = dict(
            schema_version=2,
            destination=base["destination"],
            subject=base["subject"],
            entities=[],
            topics=list(OPENINGS),
            claims=claims,
            gaps=gaps,
        )
        digest = hashlib.sha256(json.dumps(bundle, sort_keys=True).encode()).hexdigest()
        edition[club] = validate_bundle(dict(bundle, job_id=digest[:32]))
    if save_pins:
        save_pins.write_bytes(gzip.compress(json.dumps(used, ensure_ascii=False).encode(), mtime=0))
    return edition


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--batch",
        type=Path,
        nargs="+",
        default=[REVIEW / "sol.json", REVIEW / "terra.json"],
    )
    parser.add_argument("--cache", type=Path, default=REVIEW / "pins.json.gz",
                        help="Reviewed source blocks or a wiki-source cache directory")
    parser.add_argument("--save-pins", type=Path, help="Archive only the blocks supporting this edition")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.pilot and args.output.resolve().parent == PACK:
        parser.error("Choose a staging destination for the pilot")
    data = compile_edition(args.batch, args.cache, args.pilot, args.save_pins)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(
        gzip.compress(json.dumps(data, ensure_ascii=False).encode(), mtime=0)
    )
