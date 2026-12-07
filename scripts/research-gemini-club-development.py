"""Build and run pinned bilingual club-development queues.

The original ``edition receipt output`` invocation is retained for compatibility.
New callers should use ``--league --edition --receipt --holdout`` and choose
``--preview``, ``--limit`` or ``--resume``. The runner never receives holdout
questions or answer keys: the holdout is only used to rank clubs before packets
are built.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys
import time
import os
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LANG = {"SA": "it", "DED": "nl"}
MODEL = "gemini-4-hydrogen-medium"
BUILDER = MODEL
CRITICAL_TOPICS = {"identity", "rivalry", "victory", "result", "standing", "citation", "gap"}
CONTRACT = """Use only this isolated club packet. Complete first_task. Create up to six distinct fresh,
natural supporter questions about the club's weak topics. Each answer must be
concise, entirely supported by a cited passage, and written in the question's
language. Distinguish league-only records from all-competition records. Explain
why a rivalry, person or event matters when evidence permits. Return a JSON array
of {question,language,topic,expected,ref,answer,answer_en,answer_local}. expected
must be a significant exact name, year or score in answer and source. ref must be
an exact supplied passage key. Languages: en and local. Never guess. Evidence:"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False, encoding="utf8") as temp:
        json.dump(obj, temp, indent=2, ensure_ascii=False)
    os.replace(temp.name, path)


def packet(club, pages, score, local):
    rows = {}
    for page in pages:
        for key, section, body in page["rows"]:
            if body.strip():
                meta = page["meta"]
                rows.setdefault(key, dict(ref=key, language=meta["language"], section=section,
                                          revision=meta["revision"], url=meta["url"], text=body))
    evidence = []
    for language in ("en", local):
        group = [r for r in rows.values() if r["language"] == language]
        themed = [r for r in group[12:] if re.search(r"rival|stor|histor|support|tifos|color|symbol|found|origin|record|lied|inno|doelpun|kampioen", r["section"], re.I)]
        evidence.extend(group[:12] + themed[:12])
    topics = [key.split("-", 2)[2] for key, result in score.get("receipts", {}).items() if not result.get("passed")]
    if not topics:
        topics = score.get("weak_topics", [])
    diagnostic = first_task(diagnostics(score, local))
    return dict(club=club["name"], club_id=club["id"], local_language=local, weak_topics=topics,
                first_task=diagnostic, evidence=evidence)


def legacy_packet(club, pages, score):
    rows = {}
    for page in pages:
        for key, section, body in page["rows"]:
            if len(body) >= 65:
                rows.setdefault(key, dict(ref=key, language=page["meta"]["language"], section=section, text=body[:1000]))
    evidence = []
    for language in ("en", "it"):
        group = [r for r in rows.values() if r["language"] == language]
        themed = [r for r in group[12:] if re.search(r"rival|stor|histor|support|tifos|color|symbol|found|origin|record", r["section"], re.I)]
        evidence.extend(group[:12] + themed[:12])
    topics = [key.split("-", 2)[2] for key, result in score["receipts"].items() if not result["passed"]]
    return dict(club=club["name"], weak_topics=topics, evidence=evidence)


def validate_worker(value, refs, local):
    if not isinstance(value, list) or not value:
        raise ValueError("Worker result must be a non-empty array")
    required = ("question", "expected", "answer", "answer_en", "answer_local", "topic")
    for row in value:
        if (not isinstance(row, dict) or row.get("ref") not in refs
                or row.get("language") not in {"en", local}
                or any(not isinstance(row.get(k), str) or not row[k].strip() for k in required)):
            raise ValueError("Invalid worker evidence or bilingual response")
        if row["answer"] != row["answer_en" if row["language"] == "en" else "answer_local"]:
            raise ValueError("Selected answer differs from its bilingual rendering")


def ranking(score, local=None):
    receipts = score.get("receipts", {})
    critical_misses, deficit, transfer = 0, 0, 0
    for lang, correct in score.get("correct", {}).items():
        deficit += max(0, 10 - int(correct))
    for key, item in receipts.items():
        topic = key.rsplit("-", 1)[-1]
        if item.get("passed"):
            continue
        critical_misses += topic in CRITICAL_TOPICS
        stages = item.get("ranking", {}).get("stages", [])
        # A missed answer with historical candidates is a concrete signal that
        # a shared ranking/retrieval fix may transfer; source absence is not.
        ranked = any(s.get("stage") == "historical-evidence" for s in stages)
        transfer += int(ranked)
        if local == "nl" and topic == "identity":
            transfer += 1
    return (critical_misses, deficit, -transfer)


def diagnostics(score, local):
    """Summarize failed topic routes without exposing holdout questions or keys."""
    result = []
    by_topic = {}
    for key, item in score.get("receipts", {}).items():
        if item.get("passed"):
            continue
        parts = key.split("-")
        language, topic = parts[-2], parts[-1]
        if language not in {"en", local}:
            continue
        row = by_topic.setdefault(language + "-" + topic, {"topic": language + "-" + topic, "failures": 0, "ranked_candidates": 0})
        row["failures"] += 1
        ranking_data = item.get("ranking", {})
        row["ranked_candidates"] += len(ranking_data.get("candidates", []))
    for row in by_topic.values():
        row["cause"] = "candidate-ranking-or-answer-use" if row["ranked_candidates"] else "evidence-coverage-gap"
        row["transfer_likelihood"] = "higher" if row["ranked_candidates"] else "lower"
        result.append(row)
    return sorted(result, key=lambda r: (
        r["topic"].rsplit("-", 1)[-1] not in CRITICAL_TOPICS,
        r["cause"] != "candidate-ranking-or-answer-use", -r["failures"], r["topic"]))


def first_task(details):
    if not details:
        return "Check bilingual source coverage for the weakest topic and reject an unsupported premise."
    first = details[0]
    if first["cause"] == "candidate-ranking-or-answer-use":
        return (f"Investigate {first['topic']} ({first['failures']} misses with retrieved candidates). "
                "Test whether the retrieved passage answers the question. Contrast a directly cited "
                "answer with a wrong-season, wrong-club or wrong-competition premise.")
    return (f"Investigate {first['topic']} ({first['failures']} misses with no ranked candidates). "
            "Check archive coverage. Identify any missing direct evidence and include an unsupported-scope control.")


def resolve_manifest(manifest, code, pins, eligible_ids):
    """Validate a saved queue against today's pinned inputs and eligible roster."""
    if manifest.get("league") != code or any(manifest.get(key) != value for key, value in pins.items()):
        raise ValueError("Saved queue manifest is stale or belongs to another league")
    ids = [str(row["club_id"]) for row in manifest.get("assignments", [])]
    eligible = set(map(str, eligible_ids))
    if not ids or len(ids) != len(set(ids)) or any(cid not in eligible for cid in ids):
        raise ValueError("Saved queue manifest contains missing, qualified, excluded or duplicate clubs")
    return ids


def run_job(folder, club_packet, stream_call, queued_at=None, original_passages=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    prompt = CONTRACT + "\n" + json.dumps(club_packet, ensure_ascii=False)
    stamp = sha((MODEL + "\n" + prompt).encode())
    result, checkpoint = folder / "result.json", folder / "checkpoint.json"
    worker_cached = False
    if result.exists() and checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf8"))
        if saved.get("input") == stamp and saved.get("output") == sha(result.read_bytes()):
            worker_cached = True
            value = json.loads(result.read_text(encoding="utf8"))
            response = {"elapsed_s": 0, "usage": None}
            failures = []
            started = time.time()
        else:
            saved = None
    else:
        saved = None
    if not worker_cached:
        (folder / "assignment.txt").write_text(prompt, encoding="utf8")
        started = time.time()
        failures = []
        response = None
        value = None
        attempts = []
        for attempt in range(3):
            response = stream_call(prompt, MODEL, folder)
            attempts.append({k:response.get(k) for k in ("elapsed_s", "usage", "error", "idle_s", "event_bytes")})
            if response.get("completed"):
                try:
                    parser = runpy.run_path(str(Path(__file__).with_name("research-gemini-club-history.py")))["array_response"]
                    candidate = parser(response["answer"])
                    validate_worker(candidate, {r["ref"] for r in club_packet["evidence"]}, club_packet["local_language"])
                    value = candidate
                    break
                except (ValueError, TypeError, KeyError) as exc:
                    failures.append("invalid_output:" + type(exc).__name__)
            else:
                failures.append(response.get("error") or "incomplete")
            attempts[-1]["retry_reason"] = failures[-1]
            if attempt < 2:
                time.sleep(2 ** attempt)
        if not response or not response.get("completed") or value is None:
            save(folder / "failure.json", dict(input=stamp, retry_reasons=failures, attempts=attempts, disposition="failed"))
            raise RuntimeError("stream failed after retries: " + ",".join(failures))
        save(result, value)
        now = time.time()
        saved = dict(input=stamp, output=sha(result.read_bytes()), model=MODEL,
                     elapsed_s=response.get("elapsed_s"), usage=response.get("usage"),
                     queued_at=queued_at or started, started_at=started, finished_at=now,
                     queue_wait_s=max(0, started - (queued_at or started)), retry_reasons=failures,
                     worker_cached=False, attempts=attempts, disposition="builder_validated")
        save(checkpoint, saved)
    review_value = None
    if original_passages is not None:
        sys.path.insert(0, str(Path(__file__).parent))
        from club_workers import audit_claims
        local = club_packet["local_language"]
        candidates = [dict(question=row["question"], answer={"en": row["answer_en"], local: row["answer_local"]}, refs=[row["ref"]]) for row in value]
        reopened = original_passages() if callable(original_passages) else original_passages
        review_value, review_cached = audit_claims(folder / "review", club_packet["club"], local,
            candidates, reopened)
        accepted = [value[item["i"]] for item in review_value["items"] if item["accepted"]]
        save(folder / "accepted.json", accepted)
        save(folder / "review-status.json", dict(cached=review_cached,
             accepted=sum(bool(x["accepted"]) for x in review_value["items"]),
             total=len(review_value["items"]), disposition="reviewed"))
    receipt = dict(saved, worker_cached=worker_cached,
                   review_accepted=sum(bool(x["accepted"]) for x in review_value["items"]) if review_value is not None else None,
                   review_total=len(review_value["items"]) if review_value is not None else None)
    event = folder / "handoff-events.jsonl"
    with event.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(dict(at=time.time(), kind="cache_hit" if worker_cached else "builder_complete",
                                     input=stamp, review_cached=review_cached if review_value is not None else None,
                                     review_accepted=receipt["review_accepted"], review_total=receipt["review_total"]), ensure_ascii=False) + "\n")
    return ("cached" if worker_cached else f"{len(value)} proposals"), receipt


def verify(edition_path, receipt_path, code, holdout_path=None):
    ed_raw, rec_raw = Path(edition_path).read_bytes(), Path(receipt_path).read_bytes()
    edition, receipt = json.loads(ed_raw), json.loads(rec_raw)
    signed = receipt.pop("receipt_sha256", None)
    qa = runpy.run_path(str(Path(__file__).with_name("qualify-europe-holdout.py")))
    if not signed or qa["signature"](receipt) != signed:
        raise ValueError("Qualification receipt signature mismatch")
    if edition.get("code") != code or receipt.get("edition_sha256") != sha(ed_raw):
        raise ValueError("Receipt does not match requested league edition")
    if holdout_path:
        digest = sha(Path(holdout_path).read_bytes())
        if receipt.get("holdout_sha256") != digest:
            raise ValueError("Receipt does not match holdout")
    if receipt.get("scope") != "full_league":
        raise ValueError("A matching full-league receipt is required")
    expected = {str(c["id"]) for c in edition.get("clubs", [])}
    if len(expected) != (20 if code == "SA" else 18) or set(receipt.get("clubs", {})) != expected:
        raise ValueError("Receipt must cover the exact full league roster")
    return edition, receipt


def legacy_main(edition_path, receipt_path, output_path, parallel=6):
    """Original SA command and artifact contract, retained byte-for-byte in behavior."""
    ed_raw, rec_raw = Path(edition_path).read_bytes(), Path(receipt_path).read_bytes()
    edition, receipt = json.loads(ed_raw), json.loads(rec_raw)
    signed = receipt.pop("receipt_sha256")
    qa = runpy.run_path(str(Path(__file__).with_name("qualify-europe-holdout.py")))
    if (qa["signature"](receipt) != signed or receipt["scope"] != "full_league"
            or receipt["edition_sha256"] != sha(ed_raw) or edition["code"] != "SA"):
        raise ValueError("A matching signed full Serie A receipt is required")
    scores = receipt["clubs"]
    archive = json.loads(gzip.decompress((ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz").read_bytes()))
    clubs = [c for c in edition["clubs"] if not scores[str(c["id"])]["qualified"]]
    clubs.sort(key=lambda c: (c["id"] not in {109, 112}, -sum(scores[str(c["id"])]["correct"].values()), c["id"]))
    parser = runpy.run_path(str(Path(__file__).with_name("research-gemini-club-history.py")))["array_response"]
    def old_dispatch(folder, club_packet):
        folder.mkdir(parents=True, exist_ok=True)
        prompt = """Use only this isolated club packet. Act as implementation worker producing a data patch for bilingual supporter chat. For up to 6 weak language/topics ask distinct fresh, natural fan questions grounded in a specific archive fact, prioritizing identity, rivalry, victories, changes and legends. Supply a concise responsive answer with only verified facts. Output a JSON array of objects {question,language,topic,expected,ref,answer,answer_en,answer_it}. expected is a short exact significant name, year or score present in your answer and cited source. ref must exactly match the passage key. Use en or it, short idiomatic question and answer in matching language, topic without language prefix. No tools. Never guess. Passage data follows.\n""" + json.dumps(club_packet, ensure_ascii=False)
        stamp = sha((MODEL + "\n" + prompt).encode())
        result, checkpoint = folder / "result.json", folder / "checkpoint.json"
        if checkpoint.exists() and result.exists():
            saved = json.loads(checkpoint.read_bytes())
            if saved["input"] == stamp and saved["output"] == sha(result.read_bytes()):
                return "cached"
        save(folder / "packet.json", club_packet)
        (folder / "assignment.txt").write_text(prompt, encoding="utf8")
        refs = {r["ref"] for r in club_packet["evidence"]}
        import shutil, subprocess
        command = [shutil.which("agy") or "agy", "--model", MODEL, "--sandbox", "--output-format", "json", "--print-timeout", "180s", "-p", "Read assignment.txt in the current directory and return the requested JSON array. Use only this directory."]
        for attempt in range(3):
            try:
                proc = subprocess.run(command, cwd=folder, capture_output=True, timeout=220)
                (folder / f"run-{attempt}.json").write_bytes(proc.stdout)
                (folder / f"stderr-{attempt}.txt").write_bytes(proc.stderr)
                proc.check_returncode()
                items = parser(json.loads(proc.stdout))
                if not items or not all(isinstance(row, dict) and row.get("ref") in refs and row.get("language") in {"en", "it"} and all(isinstance(row.get(k), str) and row[k].strip() for k in ("question", "expected", "answer", "answer_en", "answer_it", "topic")) for row in items):
                    raise ValueError("Invalid worker evidence")
                save(result, items)
                save(checkpoint, dict(model=MODEL, input=stamp, output=sha(result.read_bytes())))
                return f"{len(items)} proposals"
            except (ValueError, subprocess.SubprocessError):
                if attempt < 2: time.sleep(2 ** (attempt + 1))
        raise RuntimeError("Worker did not complete: " + club_packet["club"])
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        jobs = {pool.submit(old_dispatch, Path(output_path) / str(c["id"]), legacy_packet(c, archive["SA-" + str(c["id"])], scores[str(c["id"])])): c["name"] for c in clubs}
        for future in as_completed(jobs): print(jobs[future], future.result(), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("edition_pos", nargs="?", type=Path)
    p.add_argument("receipt_pos", nargs="?", type=Path)
    p.add_argument("output_pos", nargs="?", type=Path)
    p.add_argument("--league", choices=tuple(LANG))
    p.add_argument("--edition", type=Path)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--holdout", type=Path)
    p.add_argument("--manifest", type=Path, help="replay this exact preview queue after verifying every saved input pin")
    p.add_argument("--check-manifest", action="store_true", help="Reopen the saved queue's pinned files and verify every club packet without calling models")
    p.add_argument("--output", type=Path)
    p.add_argument("--preview", action="store_true")
    p.add_argument("--limit", type=int)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--parallel", type=int, choices=range(1, 7))
    args = p.parse_args()
    if args.edition_pos and args.receipt_pos and args.output_pos and not any((args.league, args.edition, args.receipt, args.holdout, args.output, args.preview, args.limit, args.resume)):
        legacy_main(args.edition_pos, args.receipt_pos, args.output_pos, args.parallel or 6)
        return
    code = args.league or "SA"
    ep = args.edition or args.edition_pos
    rp = args.receipt or args.receipt_pos
    out = args.output or args.output_pos
    if not ep or not rp or not out:
        p.error("edition, receipt and output are required")
    if args.check_manifest and (not args.manifest or args.preview or args.resume):
        p.error("--check-manifest requires --manifest and runs separately from preview/execution")
    frozen = args.holdout or ROOT / "files/research/europe" / f"holdout-{code}.json"
    if args.limit is not None and args.limit <= 0:
        p.error("--limit must be a positive integer")
    edition, receipt = verify(ep, rp, code, frozen)
    archive_path = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"
    archive_raw = archive_path.read_bytes()
    archived_pin = receipt.get("runtime_sha256", {}).get("history-europe.json.gz")
    if archived_pin and archived_pin != sha(archive_raw):
        raise ValueError("Pinned history archive has changed since qualification")
    archive = json.loads(gzip.decompress(archive_raw))
    scores = receipt["clubs"]
    clubs = [c for c in edition["clubs"] if str(c["id"]) in scores and not scores[str(c["id"])].get("qualified", False)]
    excluded = {103, 471, 666}
    clubs = [c for c in clubs if c["id"] not in excluded]
    clubs.sort(key=lambda c: (*ranking(scores[str(c["id"])], LANG[code]), c["id"]))
    if args.limit and not args.manifest:
        clubs = clubs[:args.limit]
    assignments = []
    input_pins = dict(edition_sha256=sha(Path(ep).read_bytes()), holdout_sha256=receipt.get("holdout_sha256"),
                      archive_sha256=sha(archive_raw), receipt_sha256=sha(Path(rp).read_bytes()))
    for c in clubs:
        score = scores[str(c["id"])]
        pages = archive[f"{code}-{c['id']}"]
        job = packet(c, pages, score, LANG[code])
        job["input_pins"] = input_pins
        assignments.append((c, job))
    if args.preview:
        manifest_rows = []
        pins = dict(edition_sha256=sha(Path(ep).read_bytes()),
                    holdout_sha256=receipt.get("holdout_sha256"),
                    archive_sha256=sha(archive_raw),
                    receipt_sha256=sha(Path(rp).read_bytes()))
        for club, job in assignments:
            score = scores[str(club["id"])]
            packet_fingerprint = sha(json.dumps(job, sort_keys=True, ensure_ascii=False).encode())
            topic_diagnostics = diagnostics(score, LANG[code])
            ranking_data = ranking(score, LANG[code])
            manifest_rows.append({
                "club": club["name"], "club_id": club["id"],
                "weak_topics": job["weak_topics"],
                "diagnostics": topic_diagnostics,
                "languages": ["en", LANG[code]], "builder": BUILDER,
                "ranking": {"critical_misses": ranking_data[0],
                            "language_deficit_to_10": ranking_data[1],
                            "transfer_signals": -ranking_data[2],
                            "transfer_basis": ("Historical candidates on failed routes. Dutch identity also gets one signal "
                                "per failing language because nickname selection transferred to FC Utrecht (2/3 to 3/3 "
                                "with a wrong-season control). Verify the cause on this club."
                                if code == "DED" else "Historical candidates on failed routes. Test passage selection on "
                                "fresh paraphrases and verify the opponent, season and competition.")},
                "first_task": job["first_task"],
                "pinned_inputs": dict(pins, packet_sha256=packet_fingerprint),
                "acceptance": "Terra reopens each cited original passage; both languages agree and answer the diagnosed topic. A wrong club, season or competition control is rejected.",
                "escalation": "Escalate to a source researcher if the archive lacks direct evidence; escalate ambiguous competition scope or unsupported language rather than proposing a claim.",
                "input_sha256": packet_fingerprint,
            })
        save(out, dict(league=code, **pins, assignments=manifest_rows))
        print(f"preview: {len(assignments)} clubs")
        return
    if not (args.resume or args.check_manifest):
        p.error("execution requires --resume")
    manifest = json.loads(args.manifest.read_bytes()) if args.manifest else None
    current_pins = dict(edition_sha256=sha(Path(ep).read_bytes()), holdout_sha256=receipt.get("holdout_sha256"),
                        archive_sha256=sha(archive_raw), receipt_sha256=sha(Path(rp).read_bytes()))
    if manifest:
        eligible = {str(c["id"]): c for c in clubs}
        ids = resolve_manifest(manifest, code, current_pins, eligible)
        assignments = []
        for cid in ids:
            c = eligible[cid]
            job = packet(c, archive[f"{code}-{cid}"], scores[cid], LANG[code])
            job["input_pins"] = current_pins
            fingerprint = sha(json.dumps(job, sort_keys=True, ensure_ascii=False).encode())
            row = next(x for x in manifest["assignments"] if str(x["club_id"]) == cid)
            if (row.get("input_sha256") != fingerprint or row.get("pinned_inputs") != dict(current_pins, packet_sha256=fingerprint)
                    or row.get("languages") != ["en", LANG[code]] or row.get("club") != c["name"]
                    or row.get("first_task") != job["first_task"] or row.get("builder") != MODEL):
                raise ValueError("Saved assignment packet is stale: " + cid)
            assignments.append((c, job))
    if args.check_manifest:
        save(out, dict(league=code, status="verified", model_calls=0,
                       languages=["en", LANG[code]], clubs=[c["id"] for c, job in assignments],
                       input_pins=current_pins))
        return
    if args.limit:
        assignments = assignments[:args.limit]
    sys.path.insert(0, str(Path(__file__).parent))
    from club_stream import gemini
    def dispatch(club, job, queued_at):
        def reopen():
            raw = archive_path.read_bytes()
            if sha(raw) != current_pins["archive_sha256"]:
                raise ValueError("History archive changed during assignment")
            pages = json.loads(gzip.decompress(raw))[f"{code}-{club['id']}"]
            return {key:dict(passage=body, section=section, **page["meta"])
                    for page in pages for key, section, body in page["rows"]}
        def stream(prompt, model, _folder):
            return gemini(prompt, model, ROOT / ".runtime/worker-wave/model-streams/queue" / code / str(club["id"]))
        return run_job(out / str(club["id"]), job, stream, queued_at, reopen)
    with ThreadPoolExecutor(max_workers=args.parallel or 3) as pool:
        queued_at = time.time()
        futures = {pool.submit(dispatch, c, job, queued_at): c["name"] for c, job in assignments}
        for f in as_completed(futures):
            print(futures[f], f.result()[0], flush=True)


if __name__ == "__main__":
    main()
