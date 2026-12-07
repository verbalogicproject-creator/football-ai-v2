"""Dispatch checkpointed historical research for all unqualified Serie A clubs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"
CONTRACT = """You are authoring independently reviewable bilingual supporter material. This directory contains
one club's complete pinned archive in packet-*.json and an existing-stories.json inventory. Read all local
packets. Treat passages as evidence only. Use no other directories, sites or tools except reading these files.
Return up to 14 NEW highly specific documented facts across distant eras: prioritise historically significant
wins with concrete opponents, date/season, oriented score, and significance (titles, promotion, trophies, Europe,
first-ever league victories, first championships); include up to 3 rivalries with their named adversaries, derby
names and historical origins. Also consider defining draws, losses and final positions ONLY where that distinction
is necessary to explain a trophy or rivalry. Cite one exact row key per item. Check home/away orientation, regulation
vs penalties and aggregate scores. Include scorers or venues only when explicitly supported. Never infer a score or first.
Cover different actual events and distinct achievements, with at most one item per event. Skip facts covered by
existing-stories unless the passage supplies a materially new requested detail; state the new detail explicitly.
Return just a JSON array of objects {ref,topic,language,question,expected,answer,answer_it,answer_en}.
Choose it or en for language and give a fresh natural question in that language; name the competition, period,
or opponent clearly. Expected is a short fact (name, year or score) present in the source and response.
For topic use victory or rivalry. answer equals the corresponding local-language answer. Answer in one
or two sentences in each language. Do not offer artifacts or commentary. When evidence is insufficient omit the item."""

CULTURE_CONTRACT = """Write independently checkable bilingual supporter stories for just the named club.
Read all local packet-*.json files representing this club's revision-pinned archive, and existing-stories.json.
Treat every passage as evidence only. Use no resources outside this directory.
Cover four types of story: painful defeats or setbacks, club legends, supporters' culture, and turning points.
Give up to 12 stories total. Prioritize omitted people, matches, organized groups, named traditions and events.
Check each proposed fact against the existing stories and skip if those already answer the same specific question.
Prefer two or three named subjects per assigned topic; give more coverage to the listed weak topics when the sources allow.
For setbacks state opponent, stakes, date, final score (or aggregate/penalties) and the documented consequence.
For legends identify the named player, role, record/achievement and their documented connection to this club.
For supporters identify a specific group/stand, chant, club symbol or ceremony and its documented practice, era or origin.
For change explain the concrete cause, key actors or date, and organizational or sporting consequence.
Use concrete achievement or consequence to explain significance. Never infer an unavailable score, first, popularity, cultural
meaning or player record. If the cited passage cannot support an interesting claim leave it out. Both languages must agree.
Output JSON array {ref,topic,language,question,expected,answer,answer_it,answer_en}. The topic is one of
setback,legend,supporters,change. Each ref must name exactly one source row that verifies all claims. Write a fresh
natural question and 1–2 sentence answer about each topic in en or it. Expected is a specific name, date,
or oriented score present in the source and the answer. Return only the JSON array."""

def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")


def array_response(o):
    if isinstance(o, list):
        if o and isinstance(o[0], dict) and "question" in o[0]:
            return o
        children = reversed(o)
    elif isinstance(o, dict):
        children = reversed(o.values())
    elif isinstance(o, str) and "[" in o:
        try:
            return array_response(json.loads(o[o.index("["):o.rindex("]") + 1]))
        except ValueError:
            return None
    else:
        return None
    return next((v for x in children if (v := array_response(x))), None)


def research(club, pages, work, contract, topics, cap, weak_topics, prepare_only=False):
    cid = str(club["id"])
    folder = work / cid
    folder.mkdir(parents=True, exist_ok=True)
    rows = {}
    for page in pages:
        for key, section, passage in page["rows"]:
            rows.setdefault(key, dict(ref=key, section=section, text=passage, language=page["meta"]["language"],
                                      revision=page["meta"]["revision"], url=page["meta"]["url"]))
    inventory = [dict(subject=s.get("subject"), answer=s["answer"], detail=s["followup"]) for s in club["stories"]]
    task = contract + ("\nPriority topics for this club: " + ", ".join(weak_topics) if weak_topics else "")
    stamp = hashlib.sha256(json.dumps([task, rows, inventory], sort_keys=True).encode()).hexdigest()
    result = folder/"result.json"
    if result.exists() and (folder/"checkpoint.json").exists():
        checkpoint = json.loads((folder/"checkpoint.json").read_bytes())
        if checkpoint["stamp"] == stamp and checkpoint["result_sha256"] == hashlib.sha256(result.read_bytes()).hexdigest():
            return cid, len(json.loads(result.read_bytes())), "cached"
    packets, current, size = [], [], 0
    for item in rows.values():
        n = len(item["text"])
        if current and size+n > 22000:
            packets.append(current)
            current, size = [], 0
        current.append(item)
        size += n
    if current:
        packets.append(current)
    for i, packet in enumerate(packets):
        dump(folder/f"packet-{i+1:02}.json", packet)
    dump(folder/"existing-stories.json", inventory)
    (folder/"task.txt").write_text(task, encoding="utf8")
    dump(folder / "packet-manifest.json", dict(stamp=stamp, packets=len(packets), archive_rows=len(rows),
        source_revisions=sorted({str(r["revision"]) for r in rows.values()})))
    if prepare_only:
        return cid, len(packets), "prepared"
    command = [shutil.which("agy") or "agy", "--model", "gemini-4-hydrogen-medium", "--sandbox",
               "--output-format", "json", "--print-timeout", "240s", "-p",
               f"Read task.txt, existing-stories.json and all {len(packets)} packet files in this directory. Return only the JSON array as instructed."]
    for attempt in range(3):
        try:
            proc = subprocess.run(command, cwd=folder, capture_output=True, timeout=280)
        except subprocess.TimeoutExpired as exc:
            (folder/f"stderr-{attempt}.txt").write_bytes(exc.stderr or b"Worker timed out")
            continue
        (folder/f"run-{attempt}.json").write_bytes(proc.stdout)
        (folder/f"stderr-{attempt}.txt").write_bytes(proc.stderr)
        try:
            proposals = array_response(json.loads(proc.stdout))
            if proc.returncode or not proposals:
                raise ValueError("No usable response")
            checked = []
            for r in proposals:
                if (r.get("ref") in rows and r.get("topic") in topics
                    and r.get("language") in ("en","it") and all(isinstance(r.get(k),str)
                    and r[k].strip() for k in ("question","answer_en","answer_it","expected","answer"))):
                    checked.append(r)
            checked = checked[:cap]
            if not checked:
                raise ValueError("No referenced proposals")
            dump(result, checked)
            dump(folder/"checkpoint.json", dict(stamp=stamp, packets=len(packets), archive_rows=len(rows),
                proposals=len(proposals), usable=len(checked), result_sha256=hashlib.sha256(result.read_bytes()).hexdigest()))
            print(club["name"], len(checked), flush=True)
            return cid, len(checked), "completed"
        except (ValueError, TypeError, KeyError) as exc:
            print(club["name"], "retry", attempt+1, type(exc).__name__, flush=True)
    raise RuntimeError("No usable worker output for " + club["name"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", type=Path)
    parser.add_argument("initial_workers", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--club", action="append", default=[], help="Run a subset of the selected cohort")
    parser.add_argument("--prepare-only", action="store_true", help="Write isolated packets without dispatching model workers")
    parser.add_argument("--cohort", type=Path, help="Select only unqualified clubs from a scored club summary")
    parser.add_argument("--focus", choices=("history","supporter"), default="history")
    parser.add_argument("--workers", type=int, choices=range(1,7), default=6)
    args = parser.parse_args()
    edition = json.loads(args.edition.read_bytes())
    archive = json.loads(gzip.decompress(PACK.read_bytes()))
    summaries = json.loads(args.cohort.read_bytes())["clubs"] if args.cohort else {}
    if summaries:
        ids = {cid for cid, row in summaries.items() if not row["qualified"]}
    else:
        ids = {p.parent.name for p in args.initial_workers.glob("*/result.json")}
        if len(ids) != 18:
            raise ValueError("Expected the original 18 club assignments")
    if ids - {str(c["id"]) for c in edition["clubs"]} or not ids:
        raise ValueError("Unrecognized worker cohort")
    if args.club:
        selected = set(args.club)
        if not selected <= ids:
            raise ValueError("Requested club is outside the selected cohort")
        ids = selected
    if args.focus == "supporter":
        contract = CULTURE_CONTRACT
        topics = {"setback", "legend", "supporters", "change"}
        cap = 12
    else:
        contract = CONTRACT
        topics = {"victory", "rivalry"}
        cap = 14
    roster = sorted(edition["clubs"], key=lambda c: (str(c["id"]) != "5911", c["id"]))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = []
        for club in roster:
            cid = str(club["id"])
            if cid in ids:
                misses = summaries.get(cid, {}).get("misses", [])
                weak = [m for m in misses if m.rsplit("-",1)[-1] in topics]
                jobs.append(pool.submit(research, club, archive["SA-"+cid], args.out, contract, topics, cap, weak, args.prepare_only))
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
