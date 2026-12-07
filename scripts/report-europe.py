"""Write measured pilot productivity and the current league qualification summary."""

import importlib.util
import hashlib
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "prod", Path(__file__).with_name("produce-europe.py")
)
prod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prod)
base = prod.ROOT / "release/europe"
pilots = {p["id"] for p in prod.read(prod.DATA / "pilot.json")}
measurements = []
milestones = []
for code in prod.LANGS:
    for folder, payload in prod.jobs_for(code):
        cid = folder.parent.name
        if f"{code}-{cid}" not in pilots:
            continue
        receipts = [folder] + sorted(folder.glob("repair-*"))
        draft_seconds = review_seconds = accepted = submitted = 0
        for part in receipts:
            if not (part / "accepted.json").exists():
                continue
            research = prod.read(part / "research.json")
            review = prod.read(part / "review.json")
            verdict = prod.read(part / "accepted.json")
            draft_seconds += research["total_s"]
            review_seconds += review["elapsed_s"]
            accepted += len(verdict["stories"])
            submitted += len(research["answer"]["stories"])
        measurements.append(
            dict(
                code=code,
                club=payload["club"],
                research_seconds=draft_seconds,
                review_seconds=review_seconds,
                accepted=accepted,
                submitted=submitted,
            )
        )
    stage = base / "staging" / code
    coverage = prod.read(stage / "coverage.json")
    replay = prod.read(stage / "replay.json")
    grouped = {}
    for row in replay["rows"]:
        grouped.setdefault(row["club"], {}).setdefault(row["language"], []).append(row)
    edition_hash = hashlib.sha256((stage / "edition.json").read_bytes()).hexdigest()
    independent_path = stage / "holdout.json"
    full_reports = {p: prod.read(p) for p in stage.glob("diagnostic-holdout-*.json")}
    if independent_path.exists():
        full_reports[independent_path] = prod.read(independent_path)
    latest = max(
        full_reports, key=lambda p: full_reports[p]["replayed_utc"], default=None
    )
    independent = full_reports.get(latest, {})
    independent_score = (
        f"{independent['passed']}/{independent['total']}" if independent else "pending"
    )
    if latest and latest != independent_path:
        independent_score += " (diagnostic)"
    elif independent and (
        independent["edition_sha256"] != edition_hash
        or not independent.get("matches_current_inputs")
    ):
        independent_score += " (earlier inputs)"
    if replay["edition_sha256"] != edition_hash:
        regression_scope = " (earlier candidate)"
    else:
        regression_scope = ""
    notes_path = stage / "supporters.json"
    notes = prod.read(notes_path) if notes_path.exists() else {}
    milestones.append(
        dict(
            code=code,
            clubs=len(grouped),
            stories=sum(c["stories"] for c in coverage["clubs"].values()),
            gaps=coverage["remaining_story_slots"],
            full_coverage=sum(not c["gaps"] for c in coverage["clubs"].values()),
            turns=len(replay["rows"]),
            passes=sum(r["passed"] for r in replay["rows"]),
            independent_score=independent_score,
            regression_scope=regression_scope,
            supporter_count=len(
                {
                    review.get("supporter_id")
                    for review in notes.get("reviews", [])
                    if review.get("supporter_id")
                }
            ),
        )
    )
count = sum(m["accepted"] for m in measurements)
draft = sum(m["research_seconds"] for m in measurements) / 60
review = sum(m["review_seconds"] for m in measurements) / 60
remaining = sum(m["gaps"] for m in milestones)
report = [
    "# European pilot measurements",
    "",
    "## Six-club production sample",
    "",
    "| League | Club | Researcher minutes | Reviewer minutes | Accepted / drafted |",
    "|---|---|---:|---:|---:|",
]
for m in measurements:
    report.append(
        f"| {m['code']} | {m['club']} | {m['research_seconds']/60:.2f} | {m['review_seconds']/60:.2f} | {m['accepted']} / {m['submitted']} |"
    )
if count:
    rate = (draft + review) / count
    report += [
        "",
        f"The six pilot club archives yielded {count} independently accepted bilingual stories in {draft:.2f} researcher-minutes and {review:.2f} reviewer-minutes. The observed rate was **{rate:.3f} worker-minutes per accepted story**. These are model execution times, including recorded draft retries. Source discovery, queueing and human review add time.",
        "",
        f"The coverage matrix has **{remaining} unfilled story slots**. At the pilot rate that represents approximately **{remaining*rate:.1f} worker-minutes**. With three researchers and one reviewer, the corresponding queue-time estimate is {remaining*max(draft/3,review)/count:.1f} minutes before fetching and supporter review. Difficult evidence gaps can take longer than this pilot average.",
    ]
report += [
    "",
    "## Staged league qualification",
    "",
    "| League | Clubs | Candidate stories | Clubs with full coverage | Shared regression turns passed | Independent holdout turns passed | Recorded supporters |",
    "|---|---:|---:|---:|---:|---:|---:|",
]
for m in milestones:
    report.append(
        f"| {m['code']} | {m['clubs']} | {m['stories']} | {m['full_coverage']}/{m['clubs']} | {m['passes']}/{m['turns']}{m['regression_scope']} | {m['independent_score']} | {m['supporter_count']} |"
    )
report += [
    "",
    "Counts reflect the frozen 2026–27 snapshots and exam. The full archived passages are available under `files/research/europe/archive-*.json.gz`. Each staged league directory contains the per-club gaps, every replayed answer and its reopened passage references.",
]
(base / "measurements.md").write_text("\n".join(report) + "\n", encoding="utf8")
