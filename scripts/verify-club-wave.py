"""Verify a staged full-league club wave and compare it with its signed predecessor."""
import argparse
from pathlib import Path
import re
import runpy

from club_workers import read, write

ROOT = Path(__file__).resolve().parents[1]
QA = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
DATA = ROOT / "files/research/europe"


def damaged_renderings(edition, previous):
    def strings(obj):
        if isinstance(obj, str):
            yield obj
        elif isinstance(obj, dict):
            for val in obj.values():
                yield from strings(val)
        elif isinstance(obj, list):
            for val in obj:
                yield from strings(val)
    old_clubs = {c["id"]:c for c in previous["clubs"]}
    errors = []
    for club in edition["clubs"]:
        old = {s["id"]:set(strings(s)) for s in old_clubs[club["id"]]["stories"]}
        for story in club["stories"]:
            for value in set(strings(story)) - old.get(story["id"], set()):
                if re.search(r"\w\?\w|\?\?\w|\ufffd", value):
                    errors.append(f"Damaged text in {club['id']}/{story['id']}: {value!r}")
    return errors


def verify(code, candidate, previous, target_ids):
    report = read(candidate / "holdout.json")
    prior = read(previous / "holdout.json")
    for doc in (report, prior):
        if (doc["scope"] != "full_league" or doc["receipt_sha256"] !=
                QA["signature"]({k: v for k, v in doc.items() if k != "receipt_sha256"})):
            raise ValueError("Invalid full-league receipt")
    if prior["edition_sha256"] != QA["sha"]((previous / "edition.json").read_bytes()):
        raise ValueError("Mismatched predecessor edition")
    # Keep publication's all-club and diagnostics requirements distinct from wave eligibility.
    gate_errors = QA["qualification_errors"](code, candidate)
    expected = {f"Independent holdout {cid} did not qualify."
                for cid, club in report["clubs"].items() if not club["qualified"]}
    allowed = expected | {"Independent holdout did not qualify the full league.",
                          "Independent top-ten retrieval diagnostics are pending."}
    errors = [e for e in gate_errors if e not in allowed]
    errors.extend(damaged_renderings(read(candidate / "edition.json"), read(previous / "edition.json")))
    frozen = read(DATA / f"holdout-{code}.json")
    for cid, club in report["clubs"].items():
        turns = frozen["clubs"][cid]["turns"]
        hits = {lang: sum(club["receipts"][t["id"]]["passed"] for t in turns if t["lang"] == lang)
                for lang in ("en", QA["LANG"][code])}
        critical = all(club["receipts"][t["id"]]["passed"] for t in turns if t["critical"])
        if (hits, critical, critical and min(hits.values()) >= 10) != (
                club["correct"], club["critical_ok"], club["qualified"]):
            errors.append(f"Club totals or qualification mismatch for {cid}")
    shared = read(candidate / "replay.json")
    exam_path = DATA / f"exam-{code}.json"
    expected_rows = {(str(cid), t["id"]): t for cid, rows in read(exam_path).items() for t in rows}
    observed = {(str(r["club"]), r["id"]): r for r in shared["rows"]}
    total = len(expected_rows)
    if (shared["runtime_sha256"] != report["runtime_sha256"] or shared["edition_sha256"] !=
            report["edition_sha256"] or shared["exam_sha256"] != QA["sha"](exam_path.read_bytes())
            or observed.keys() != expected_rows.keys() or len(shared["rows"]) != total
            or any(any(observed[k].get(f) != v for f, v in t.items()) for k, t in expected_rows.items())):
        errors.append("Shared receipt does not match the runtime, edition or complete exam")
    if errors:
        raise ValueError("; ".join(errors))
    passed = sum(r["passed"] is True and r["citations_ok"] is True for r in observed.values())
    qualified = {cid for cid, c in report["clubs"].items() if c["qualified"]}
    previously_qualified = {cid for cid, c in prior["clubs"].items() if c["qualified"]}
    lost_critical = [
        turn["id"] for cid, club in frozen["clubs"].items()
        for turn in club["turns"] if turn["critical"]
        and prior["clubs"][cid]["receipts"][turn["id"]]["passed"]
        and not report["clubs"][cid]["receipts"][turn["id"]]["passed"]
    ]
    def snapshot(doc, cid):
        return {k: doc["clubs"][cid][k] for k in ("correct", "critical_ok", "qualified")}
    return dict(competition=code, edition_sha256=report["edition_sha256"],
                receipt=report["receipt_sha256"], predecessor_receipt=prior["receipt_sha256"],
                independent=[report["passed"], report["total"]], prior_independent=[prior["passed"],prior["total"]],
                shared=[passed, total], all_reopened=sum(r["all_reopened"] for c in report["clubs"].values()
                                                        for r in c["receipts"].values()),
                qualified=sorted(qualified), previously_qualified=sorted(previously_qualified),
                lost_qualifications=sorted(previously_qualified-qualified),
                lost_critical_cases=sorted(lost_critical),
                targets={cid: {"before":snapshot(prior,cid), "after":snapshot(report,cid)} for cid in target_ids},
                identical_grading_inputs=sum(c["grader"]["input_sha256"] == prior["clubs"][cid]["grader"]["input_sha256"]
                                             for cid,c in report["clubs"].items()),
                wave_passed=passed == total and previously_qualified.union(target_ids) <= qualified and not lost_critical,
                league_release_errors=gate_errors)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("league", choices=("SA", "DED"))
    p.add_argument("stage", type=Path)
    p.add_argument("previous", type=Path)
    p.add_argument("--target", action="append", required=True)
    args = p.parse_args()
    result = verify(args.league, args.stage, args.previous, args.target)
    write(args.stage / "wave-verification.json", result)
    print(result["targets"], "shared", result["shared"], "wave passed", result["wave_passed"])
    raise SystemExit(0 if result["wave_passed"] else 1)
