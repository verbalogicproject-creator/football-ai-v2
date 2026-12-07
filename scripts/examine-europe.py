"""Replay a staged candidate through offline HTTP handlers and reopen each cited source."""

import argparse
from collections import Counter
from datetime import datetime, time
from contextlib import ExitStack
import gzip
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo
import shutil
import sys
import tempfile
import runpy
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "files/pipeline"), str(ROOT / "files/pipeline/tests")]
from kg_rag_pipeline import bilingual_supporters as bilingual, football_data, fan_voice
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install
from test_league_import import ASGIClient

PACK = ROOT / "files/pipeline/kg_rag_pipeline/packs/football"
DATA = ROOT / "files/research/europe"
AS_OF = "2026-12-06T00:00:00Z"


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check(turn, result, club, pack, group, opened_sources, bulletins, pilot):
    lang, topic = turn["language"], turn["behavior"]
    text = result["response"]
    refs = opened_sources.keys()
    if result.get("discussion", {}).get("language") != lang:
        return False
    if pilot["roster_ref"] in refs and topic in {"ground", "identity"}:
        team = next(t for t in group["clubs"] if t["id"] == club["id"])
        if topic == "ground" and team.get("venue") and team["venue"] in text:
            return True
        if topic == "identity" and team["name"] in text:
            for fact in result["facts"]:
                verified = set()
                if pilot.get("identity_ref") in fact["refs"]:
                    verified.update(pilot.get("aliases", []))
                if pilot["roster_ref"] in fact["refs"]:
                    verified.update([team["short"], team["initials"]])
                additional = fact["text"].replace(team["name"], "", 1).casefold()
                if any(a and a.casefold() in additional for a in verified):
                    return True
    if topic in {
        "identity",
        "ground",
        "tradition",
        "rivalry",
        "legend",
        "defining_victory",
        "painful_defeat",
        "turning_point",
    }:
        # Any approved story of the requested kind can establish the behavior.
        for s in club["stories"]:
            if s["topic"] == topic and text in (
                s["answer"][lang],
                s["answer"][lang] + " " + s["followup"][lang],
            ):
                return bool(refs) and all(
                    "history-eu-" + bilingual.digest(pack["passages"][r]) in refs
                    for r in s["refs"]
                )
        return False
    feeds = group["feeds"]
    matches = sorted(
        (
            m
            for m in feeds["matches"]["data"]["matches"]
            if club["id"] in (m["homeTeam"]["id"], m["awayTeam"]["id"])
            and m["status"] == "FINISHED"
            and m["utcDate"] <= AS_OF
        ),
        key=lambda m: (m["utcDate"], m["id"]),
    )
    if topic == "news":
        news = list(club.get("news", [])) + bulletins
        latest = {}
        for event in news:
            if event["kind"] != "availability":
                continue
            published = event["published"]
            stamp = (
                datetime.combine(
                    datetime.fromisoformat(published).date(),
                    time.max,
                    tzinfo=ZoneInfo(event["published_tz"]),
                )
                if len(published) == 10
                else datetime.fromisoformat(published)
            )
            if stamp <= datetime.fromisoformat(AS_OF):
                key = event["subject"].casefold()
                if key not in latest or stamp > latest[key][0]:
                    latest[key] = stamp, event
        live = [
            event
            for stamp, event in latest.values()
            if not any(datetime.fromisoformat(m["utcDate"]) > stamp for m in matches)
        ]
        if not live:

            def is_scoped_register(ref, document):
                source = document.get("citation", {})
                try:
                    payload = json.loads(source["passage"])
                    return (
                        source["publisher"] == "Supporter bulletin register"
                        and source["title"] == payload["club"] == club["name"]
                        and payload["competition"] == pack["code"]
                        and payload["season"] == pack["season"]
                        and datetime.fromisoformat(payload["as_of"]) == datetime.fromisoformat(AS_OF)
                        and source["revision"] == bilingual.digest(payload)
                        and ref == "history-eu-" + bilingual.digest(source)
                    )
                except (KeyError, TypeError, ValueError):
                    return False

            return (text == bilingual.COPY[lang]["no_news"] and bool(opened_sources)
                    and all(is_scoped_register(ref, doc) for ref, doc in opened_sources.items()))
        return all(event["text"][lang] in text for event in live) and bool(refs)
    if not refs:
        return False
    if topic == "table":
        for table in feeds["standings"]["data"]["standings"]:
            for r in table["table"]:
                if table["type"] == "TOTAL" and r["team"]["id"] == club["id"]:
                    points, position = bilingual.TABLE_LABELS[lang][:2]
                    expected = f"{points} {r['points']} · {position} {r['position']} ("
                    return (
                        bilingual.COPY[lang]["table_label"].format(**r) in text
                        or expected in text
                    ) and any(ref.endswith(f"-{club['id']}") for ref in refs)
        return False
    if not matches:
        return False
    score = matches[-1]["score"]["fullTime"]
    last = (
        f"{score['home']}–{score['away']}" in text
        and matches[-1]["utcDate"][:10] in text
    )
    if topic == "last":
        return last
    form = Counter()
    for m in matches[-5:]:
        s = m["score"]["fullTime"]
        margin = (s["home"] - s["away"]) * (
            1 if m["homeTeam"]["id"] == club["id"] else -1
        )
        form["w" if margin > 0 else "l" if margin < 0 else "d"] += 1
    required = bilingual.COPY[lang]["form"].format(
        n=min(5, len(matches)), w=form["w"], l=form["l"], d=form["d"]
    )
    # A short reaction may show the latest result in the programme's cited mood detail.
    # Require the same independently calculated match, form AND an actual supporter reaction.
    result_details = [
        i["text"]
        for i in result["persona"].get("inputs", [])
        if i["kind"] == "result" and i["refs"]
    ]
    evidence_last = any(
        f"{score['home']}–{score['away']}" in detail
        and matches[-1]["utcDate"][:10] in detail
        for detail in result_details
    )
    reaction = bilingual.COPY[lang].get(result["persona"]["mood"])
    return (
        topic == "mood"
        and evidence_last
        and required in text
        and reaction
        and reaction in text
    )


def examine(code, stage):
    runtime_digests = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))["runtime_digests"]
    runtime_before = runtime_digests()
    candidate = stage / "edition.json"
    pack = read(candidate)
    exam_path = DATA / f"exam-{code}.json"
    if digest(exam_path) != read(DATA / "exam-freeze.json")[exam_path.name]:
        raise ValueError("Frozen exam changed")
    exam = read(exam_path)
    with gzip.open(PACK / "matchday-europe.json.gz", "rt", encoding="utf8") as f:
        group = json.load(f)[code]
    rows = []
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as ctx:
        root = Path(tmp)
        shutil.copyfile(candidate, root / f"bilingual-{code}.json")
        shutil.copyfile(
            PACK / "matchday-europe.json.gz", root / "matchday-europe.json.gz"
        )
        shutil.copyfile(PACK / "club-bulletins.json", root / "club-bulletins.json")
        shutil.copyfile(
            PACK / "identities-europe.json", root / "identities-europe.json"
        )
        bulletins = read(root / "club-bulletins.json")
        archive_path = PACK / "history-europe.json.gz"
        if archive_path.exists():
            shutil.copyfile(archive_path, root / archive_path.name)
        results_path = PACK / "results-europe.json.gz"
        if results_path.exists():
            shutil.copyfile(results_path, root / results_path.name)
        edition = bilingual.Editions(root)
        ctx.enter_context(patch.object(bilingual, "Editions", return_value=edition))
        ctx.enter_context(patch.object(football_data, "utc", return_value=AS_OF))
        ctx.enter_context(patch.object(fan_voice, "credential", return_value=None))
        workspace = root / "workspace"
        install("football", workspace)

        def offline(*args):
            raise OSError("Frozen matchday")

        client = ASGIClient(create_app(workspace, fetch_resource=offline))
        cache = {}
        for club in pack["clubs"]:
            cid = str(club["id"])
            for turn in exam[cid]:
                response = client.post(
                    "/api/projects/exam/fans/chat",
                    json={
                        "club_id": f"{code}-{pack['season']}-{cid}",
                        "message": turn["question"],
                        "timezone": "UTC",
                    },
                )
                result = response.json()
                opened_sources = {}
                for link in result.get("sources", []):
                    if link["url"] not in cache:
                        opened = client.get(link["url"])
                        cache[link["url"]] = opened.json() if opened.status_code == 200 else None
                    if cache[link["url"]]:
                        opened_sources[link["ref"]] = cache[link["url"]]
                passed = response.status_code == 200 and check(
                    turn,
                    result,
                    club,
                    pack,
                    group,
                    opened_sources,
                    [
                        n["event"]
                        for n in bulletins
                        if n["club"] == f"{code}-{pack['season']}-{cid}"
                    ],
                    edition.clubs[f"{code}-{pack['season']}-{cid}"],
                )
                refs = list(opened_sources)
                citations_ok = len(refs) == len(result.get("sources", []))
                if turn["behavior"] == "mood":
                    for ref in result.get("persona", {}).get("sources", []):
                        uri = "/api/projects/exam/source/" + ref
                        if uri not in cache:
                            opened = client.get(uri)
                            cache[uri] = opened.json() if opened.status_code == 200 else None
                        citations_ok = citations_ok and bool(cache[uri])
                if result.get("discussion", {}).get("research_focus"):
                    story = next(
                        (
                            s
                            for s in club["stories"]
                            if s["id"] == result["discussion"]["research_focus"]
                        ),
                        None,
                    )
                    citations_ok = (
                        citations_ok
                        and bool(story)
                        and all(
                            "history-eu-" + bilingual.digest(pack["passages"][r])
                            in refs
                            for r in story["refs"]
                        )
                    )
                rows.append(
                    dict(
                        **turn,
                        club=cid,
                        passed=passed and citations_ok,
                        citations_ok=citations_ok,
                        response=result.get("response"),
                        opened_refs=refs,
                    )
                )
    if runtime_digests() != runtime_before:
        raise ValueError("Runtime changed during replay")
    report = dict(
        runtime_sha256=runtime_before,
        edition_sha256=digest(candidate),
        exam_sha256=digest(exam_path),
        feed_sha256=digest(PACK / "matchday-europe.json.gz"),
        bulletins_sha256=digest(PACK / "club-bulletins.json"),
        identities_sha256=digest(PACK / "identities-europe.json"),
        archive_sha256=digest(archive_path) if archive_path.exists() else None,
        historical_results_sha256=(
            digest(results_path) if results_path.exists() else None
        ),
        as_of=AS_OF,
        rows=rows,
    )
    (stage / "replay.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(code, sum(r["passed"] for r in rows), "/", len(rows), "turns passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("league", choices=["SA", "PD", "DED"], nargs="+")
    for league in parser.parse_args().league:
        examine(league, ROOT / "release/europe/staging" / league)
