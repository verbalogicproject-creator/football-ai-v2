"""Audit, activate or roll back a complete staged European league edition."""

import argparse
from collections import defaultdict
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "files/pipeline/kg_rag_pipeline/packs/football"
DATA = ROOT / "files/research/europe"
STAGING = ROOT / "release/europe/staging"
ORDER = ("SA", "PD", "DED")
LOCAL = dict(SA="it", PD="es", DED="nl")
REPLAYS = {
    "corrected_score",
    "canceled_fixture",
    "superseded_injury",
    "late_old_article",
    "promoted_club",
    "historical_receipt",
}
spec = importlib.util.spec_from_file_location(
    "stage_europe", Path(__file__).with_name("stage-europe.py")
)
stager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stager)


def read(p):
    return json.loads(p.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = f.name
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def audit(code, stage, data=DATA, packs=PACKS):
    candidate = stage / "edition.json"
    edition = read(candidate)
    checksum = digest(candidate)
    roster = read(data / "observations" / f"{code}-teams.json")["body"]
    ids = {str(c["id"]) for c in roster["teams"]}
    clubs = {str(c["id"]): c for c in edition["clubs"]}
    errors = []
    if (
        edition["code"] != code
        or edition["language"] != LOCAL[code]
        or str(edition["season"]) != roster["season"]["startDate"][:4]
        or set(clubs) != ids
        or len(clubs) != len(edition["clubs"])
    ):
        errors.append("Provider roster or competition mismatch")
    crosswalk = read(data / f"{code}-identities.json")["clubs"]
    for cid, club in clubs.items():
        gaps = stager.coverage(club)
        if club.get("entity") != crosswalk.get(cid, {}).get("entity") or not club.get(
            "aliases"
        ):
            gaps["identity_binding"] = 1
        refs = edition["passages"]
        for story in club["stories"]:
            if (
                not story.get("refs")
                or any(
                    r not in refs
                    or not all(
                        refs[r].get(k)
                        for k in ("url", "revision", "checked", "passage", "language")
                    )
                    for r in story["refs"]
                )
                or any(
                    not story.get(k, {}).get(l)
                    for k in ("answer", "questions", "followup")
                    for l in ("en", LOCAL[code])
                )
            ):
                gaps["incomplete_evidence_or_renderings"] = 1
        if gaps:
            errors.append(f"{cid} {club['name']}: {gaps}")
    exam = data / f"exam-{code}.json"
    ex = read(exam)
    feed = digest(packs / "matchday-europe.json.gz")
    archive_path = packs / "history-europe.json.gz"
    archive_sha = digest(archive_path) if archive_path.exists() else None
    results_path = packs / "results-europe.json.gz"
    results_sha = digest(results_path) if results_path.exists() else None
    if digest(exam) != read(data / "exam-freeze.json")[exam.name] or set(ex) != ids:
        errors.append("Frozen exam or roster mismatch")
    if (stage / "replay.json").exists():
        result = read(stage / "replay.json")
        rows = {r["id"]: r for r in result["rows"]}
        if (
            result["edition_sha256"] != checksum
            or result["exam_sha256"] != digest(exam)
            or result["feed_sha256"] != feed
            or result.get("archive_sha256") != archive_sha
            or result.get("historical_results_sha256") != results_sha
            or result.get("bulletins_sha256") != digest(packs / "club-bulletins.json")
            or result.get("identities_sha256")
            != digest(packs / "identities-europe.json")
            or len(rows) != len(result["rows"])
            or len(rows) != 24 * len(ids)
        ):
            errors.append("Replay scope mismatch")
        for cid, turns in ex.items():
            for lang in ("en", LOCAL[code]):
                items = [t for t in turns if t["language"] == lang]
                if len(items) != 12 or len({t["question"] for t in items}) != 12:
                    errors.append(f"{cid}/{lang}: invalid frozen questions")
                    continue
                good = []
                for t in items:
                    r = rows.get(t["id"], {})
                    if r.get("citations_ok") is not True:
                        errors.append(f"{t['id']}: critical citation check")
                    ok = (
                        r.get("passed") is True
                        and all(r.get(k) == v for k, v in t.items())
                        and r.get("club") == cid
                        and bool(r.get("response"))
                        and (bool(r.get("opened_refs")) or t["behavior"] == "news")
                    )
                    good.append(ok)
                    if t["critical"] and not ok:
                        errors.append(f"{t['id']}: critical {t['behavior']}")
                if sum(good) < 10:
                    errors.append(f"{cid}/{lang}: {sum(good)}/12")
    else:
        errors.append("Missing frozen conversation replay")
    checks = (
        read(stage / "regressions.json")
        if (stage / "regressions.json").exists()
        else {}
    )
    if (
        checks.get("edition_sha256") != checksum
        or checks.get("feed_sha256") != feed
        or checks.get("archive_sha256") != archive_sha
        or checks.get("historical_results_sha256") != results_sha
        or checks.get("bulletins_sha256") != digest(packs / "club-bulletins.json")
        or checks.get("identities_sha256") != digest(packs / "identities-europe.json")
        or checks.get("pl_exact") != 240
        or checks.get("pl_total") != 240
        or any(checks.get("cases", {}).get(k) is not True for k in REPLAYS)
    ):
        errors.append(
            "Missing passing lifecycle and PL regressions bound to this candidate"
        )
    notes = (
        read(stage / "supporters.json") if (stage / "supporters.json").exists() else {}
    )
    reviews = [
        r
        for r in notes.get("reviews", [])
        if r.get("language") == LOCAL[code]
        and r.get("supporter_id")
        and str(r.get("club_id")) in ids
        and str(r.get("sampled_club_id")) in ids
        and r.get("rivalry")
        and r.get("legend_or_victory")
        and r.get("current_event")
        and r.get("open_consequential_errors") == []
    ]
    if (
        notes.get("edition_sha256") != checksum
        or len({r["club_id"] for r in reviews}) < 2
        or len({r["supporter_id"] for r in reviews}) < 2
        or not any(r.get("smaller_club") is True for r in reviews)
    ):
        errors.append("Local-language supporter interviews incomplete")
    holdout_spec = importlib.util.spec_from_file_location(
        "europe_holdout", Path(__file__).with_name("qualify-europe-holdout.py")
    )
    holdout = importlib.util.module_from_spec(holdout_spec)
    holdout_spec.loader.exec_module(holdout)
    errors.extend(holdout.qualification_errors(code, stage, data))
    return errors


@contextmanager
def lock(directory):
    # Advisory OS lock releases on process exit, including an interrupted publication.
    path = directory / "publish.lock"
    with open(path, "a+b") as f:
        if os.name == "nt":
            import msvcrt

            if f.tell() == 0:
                f.write(b"0")
                f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def switch(code, stage, archive, rollback):
    archive.mkdir(parents=True, exist_ok=True)
    with lock(archive):
        pointer = archive / "active.json"
        active = read(pointer) if pointer.exists() else {}
        old = active.get(code)
        if rollback:
            if not old:
                raise ValueError("No active edition to roll back")
            previous = read(archive / f"{code}-{old}-previous.json")
            if previous:
                if digest(archive / f"{previous}.json") != previous:
                    raise ValueError("Predecessor digest mismatch")
                active[code] = previous
            else:
                del active[code]
        else:
            source = stage / "edition.json"
            content = source.read_bytes()
            new = hashlib.sha256(content).hexdigest()
            errors = audit(code, stage)
            if errors:
                raise ValueError("\n".join(errors))
            if (
                new != read(stage / "replay.json")["edition_sha256"]
                or digest(source) != new
            ):
                raise ValueError("Candidate changed during qualification")
            if any(prev not in active for prev in ORDER[: ORDER.index(code)]):
                raise ValueError("Earlier league release is pending")
            if old == new:
                return
            # An edition and its predecessor remain available after the atomic pointer update.
            publish(archive / f"{new}.json", content)
            publish(archive / f"{code}-{new}-previous.json", json.dumps(old).encode())
            active[code] = new
        publish(pointer, json.dumps(active, sort_keys=True, indent=2).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("audit", "activate", "rollback"))
    parser.add_argument("league", choices=ORDER)
    args = parser.parse_args()
    stage = STAGING / args.league
    if args.action == "audit":
        findings = audit(args.league, stage)
        print("\n".join(findings) or "Ready")
        raise SystemExit(bool(findings))
    switch(args.league, stage, PACKS / "bilingual-editions", args.action == "rollback")
