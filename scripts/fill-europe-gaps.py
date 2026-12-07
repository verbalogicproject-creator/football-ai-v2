"""Give remaining slots and reviewer feedback to three researchers, then audit each repair."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import importlib.util
import json
from pathlib import Path
from europe_dataset_evidence import local_sources, matching_results

spec = importlib.util.spec_from_file_location(
    "production", Path(__file__).with_name("produce-europe.py")
)
production = importlib.util.module_from_spec(spec)
spec.loader.exec_module(production)


def repair_job(folder, original, archive):
    if not (folder / "accepted.json").exists():
        return None
    rounds = [folder]
    while (folder / f"repair-{len(rounds)}" / "accepted.json").exists():
        rounds.append(folder / f"repair-{len(rounds)}")
    current = [production.read(p / "accepted.json") for p in rounds]
    existing = [
        {"topic": s["topic"], "subject": s["subject"]}
        for r in current
        for s in r["stories"]
    ]
    counts = Counter(s["topic"] for s in existing)
    needed = {t: n - counts[t] for t, n in production.TOPICS.items() if counts[t] < n}
    if not needed:
        return None
    last = current[-1]
    draft = production.read(rounds[-1] / "research.json")["answer"]["stories"]
    repairs = [
        dict(story=s, issue=last["corrections"][s["id"]])
        for s in draft
        if s["id"] in last["corrections"]
    ]
    # Include relevant previously excluded paragraphs before repeating the original packet.
    known = {p["id"] for p in original["passages"]}
    new = [p for p in archive if p["id"] not in known]
    added = []
    size = 0
    for p in new:
        if size + len(p["text"]) < 42000:
            added.append(
                {
                    k: p[k]
                    for k in ("id", "title", "section", "text", "language", "publisher")
                }
            )
            size += len(p["text"])
    payload = dict(
        original,
        passages=added + original["passages"],
        needed=needed,
        existing_subjects=existing,
        corrections=repairs,
        previous_gaps=last.get("gaps", []),
        dataset_scope="Player rows confirm season appearances and goals. Match rows confirm dated scores. Cite a narrative passage for each claim of historical significance.",
    )
    return folder / f"repair-{len(rounds)}", payload


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("league", choices=production.LANGS, nargs="+")
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--club", type=int, action="append")
    args = ap.parse_args()
    jobs = []
    for code in args.league:
        players, matches = local_sources(production.DATA, code)
        archive = json.loads(
            gzip.decompress((production.DATA / f"archive-{code}.json.gz").read_bytes())
        )
        supplement = production.DATA / f"supplement-{code}.json.gz"
        if supplement.exists():
            for cid, extra in json.loads(
                gzip.decompress(supplement.read_bytes())
            ).items():
                archive[cid] = extra + archive[cid]
        for folder, payload in production.jobs_for(code):
            cid = folder.parent.name
            if args.club and int(cid) not in args.club:
                continue
            documentary = archive[cid]
            results = matching_results(matches.get(cid, []), payload["passages"])
            # Figures corroborate names, seasons and scores. Club significance
            # still requires a historical account under the review contract.
            evidence = players.get(cid, []) + results + documentary
            job = repair_job(folder, payload, evidence)
            if job:
                jobs.append(job)
    with ThreadPoolExecutor(1) as reviews, ThreadPoolExecutor(3) as researchers:
        pending = [
            researchers.submit(production.researcher, j, args.timeout) for j in jobs
        ]
        audited = [
            reviews.submit(production.reviewer, f.result(), args.timeout)
            for f in as_completed(pending)
        ]
        for f in audited:
            f.result()


if __name__ == "__main__":
    main()
