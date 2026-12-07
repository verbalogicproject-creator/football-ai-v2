"""Stage independently accepted stories by club and report the remaining archive coverage."""

import argparse
import gzip
import importlib.util
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from europe_dataset_evidence import local_sources

spec = importlib.util.spec_from_file_location(
    "production", Path(__file__).with_name("produce-europe.py")
)
production = importlib.util.module_from_spec(spec)
spec.loader.exec_module(production)
TOPICS = production.TOPICS


def coverage(club):
    counted = {}
    for s in club["stories"]:
        counted.setdefault(s["topic"], set()).add(
            s.get("subject", s["id"]).strip().casefold()
        )
    gaps = {
        t: n - len(counted.get(t, set()))
        for t, n in TOPICS.items()
        if len(counted.get(t, set())) < n
    }
    eras = {s.get("era") for s in club["stories"] if type(s.get("era")) is int}
    if len(eras) < 2 and not club.get("era_exception_review"):
        gaps["eras"] = 2 - len(eras)
    return gaps


def stage(code, pilot_supplement=False):
    data = production.DATA
    read = production.read
    roster = read(data / "observations" / f"{code}-teams.json")["body"]
    identities = read(data / f"{code}-identities.json")["clubs"]
    packs = production.ROOT / "files/pipeline/kg_rag_pipeline/packs/football"
    old = read(packs / f"bilingual-{code}.json")
    staged = dict(old, clubs=[], passages=dict(old["passages"]))
    archived = data / f"archive-{code}.json.gz"
    partial = not archived.exists()
    if partial and pilot_supplement:
        archived = (
            production.ROOT / ".runtime/europe-wiki" / f"archive-{code}-partial.json.gz"
        )
    sources = (
        json.loads(gzip.decompress(archived.read_bytes())) if archived.exists() else {}
    )
    supplement = data / f"supplement-{code}.json.gz"
    if (data / f"local-matches-{code}.json.gz").exists():
        players, matches = local_sources(data, code)
        for cid in sources:
            sources[cid] += players.get(cid, []) + matches.get(cid, [])
    if sources and supplement.exists():
        for cid, extra in json.loads(gzip.decompress(supplement.read_bytes())).items():
            sources[cid] = extra + sources[cid]
    folders = (
        {j[0].parent.name: j[0] for j in production.jobs_for(code, pilot=partial)}
        if sources
        else {}
    )
    reports, elapsed, accepted_count, rejected_count = {}, 0, 0, 0
    for team in roster["teams"]:
        cid = str(team["id"])
        identity = identities[cid]
        club = next(
            (
                dict(c, stories=list(c["stories"]))
                for c in old["clubs"]
                if c["id"] == team["id"]
            ),
            dict(id=team["id"], name=team["name"], stories=[]),
        )
        club.update(
            entity=identity["entity"], aliases=identity["aliases"] or [team["name"]]
        )
        club["stories"] = [
            s for s in club["stories"] if not s["id"].startswith("archive-")
        ]
        approved = folders[cid] / "accepted.json" if cid in folders else None
        passes = [] if not approved or not approved.exists() else [approved]
        if passes:
            while (
                approved.parent / f"repair-{len(passes)}" / "accepted.json"
            ).exists():
                passes.append(
                    approved.parent / f"repair-{len(passes)}" / "accepted.json"
                )
        for round_no, receipt in enumerate(passes):
            result = read(receipt)
            accepted_count += len(result["stories"])
            rejected_count += len(result["corrections"])
            elapsed += result["elapsed_s"]
            for story in result["stories"]:
                # Keep source IDs within a club and give every reviewed story a stable ID.
                row = dict(
                    story,
                    id=f"archive-{round_no}-" + story["id"],
                    refs=[cid + "-" + r for r in story["refs"]],
                )
                club["stories"].append(row)
                for p in sources[cid]:
                    if p["id"] in story["refs"]:
                        passage = {
                            k: v for k, v in p.items() if k not in ("id", "text")
                        }
                        staged["passages"][cid + "-" + p["id"]] = dict(
                            passage, passage=p["text"]
                        )
        staged["clubs"].append(club)
        reports[cid] = dict(
            name=club["name"], gaps=coverage(club), stories=len(club["stories"])
        )
    remaining = sum(
        sum(n for t, n in r["gaps"].items() if t != "eras") for r in reports.values()
    )
    rate = elapsed / accepted_count / 60 if accepted_count else None
    folder = production.ROOT / "release/europe/staging" / code
    production.write(folder / "edition.json", staged)
    production.write(
        folder / "coverage.json",
        dict(
            clubs=reports,
            roster_count=len(reports),
            archive_accepted=accepted_count,
            archive_rejected=rejected_count,
            remaining_story_slots=remaining,
            measured_worker_minutes_per_accepted_story=rate,
            remaining_worker_minutes_estimate=(
                remaining * rate if rate is not None else None
            ),
        ),
    )
    print(code, accepted_count, "reviewed stories,", remaining, "unfilled story slots")
    if pilot_supplement:
        selected = {p["id"] for p in read(data / "pilot.json")}
        stories = {
            str(c["id"]): [s for s in c["stories"] if s["id"].startswith("archive-")]
            for c in staged["clubs"]
            if f"{code}-{c['id']}" in selected
        }
        if len(stories) != 2 or not all(stories.values()):
            raise ValueError("Both pilot clubs require independently reviewed stories")
        refs = {r for batch in stories.values() for s in batch for r in s["refs"]}
        supplement = dict(
            stories=stories, passages={r: staged["passages"][r] for r in sorted(refs)}
        )
        (data / f"pilot-archive-{code}.json.gz").write_bytes(
            gzip.compress(
                json.dumps(supplement, ensure_ascii=False, sort_keys=True).encode(),
                mtime=0,
            )
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("league", nargs="+", choices=production.LANGS)
    ap.add_argument("--pilot-supplement", action="store_true")
    args = ap.parse_args()
    for league in args.league:
        stage(league, args.pilot_supplement)
