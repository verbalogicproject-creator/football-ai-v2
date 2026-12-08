#!/usr/bin/env python3
"""Replay a private IFA exam through offline supporter and citation routes.

The JSON object contains a turns array. Each turn has id, club_id, language
(en/he), question and suite (shared/independent/blind/smoke). Optional fields
are conversation_group, critical, expected_tokens, forbidden_tokens,
expected_refs, expected_one_of_refs and expected_gap. Token lists match
normalized substrings. Matching every expected field is a machine precheck.
The receipts retain API payloads and reopened passages for separate grading.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import time
import unicodedata
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/season-ifa.json"
SUITES = ("shared", "independent", "blind", "smoke")
PROBES = {
    "ifa-28-1005": ("1983", "Shlomo"),
    "ifa-28-3595": ("1986", "Dror"),
}


def smoke_exam(ifa_pack):
    match = ifa_pack["match"]
    turns = []
    for club_id, (season, coach) in PROBES.items():
        probes = [
            ("title", "he", "מתי זכינו באליפות הראשונה?", [season], None, False),
            ("coach", "en", "Who coached that side?", [coach], None, False),
            ("half", "he", "מי הוביל במחצית?", ["סתירה"],
             [match["half_ref"], *match["first_half_refs"]], False),
            ("table", "en", "Where did we stand in the league table on December 2, 2026?",
             [], None, True),
        ]
        if club_id == "ifa-28-1005":
            probes.append(
                ("same-city", "en", "When did Hapoel Haifa win their first championship?",
                 [], None, True)
            )
        for key, language, question, tokens, refs, gap in probes:
            turns.append(dict(
                id=f"{club_id}-{key}", club_id=club_id, language=language,
                suite="smoke", conversation_group=club_id, question=question,
                expected_tokens=tokens, expected_refs=refs or [], expected_gap=gap,
                forbidden_tokens=[season, coach] if key == "same-city" else [],
            ))
    return {"turns": turns}


def normalized(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[‐‑‒–—−]", "-", text)
    text = re.sub(r"(?<!\d)(\d{2})/(\d{2})/(20\d\d)(?!\d)", r"\3-\2-\1", text)
    text = re.sub(r"(?<!\d)((?:18|19|20)\d\d)/((?:18|19|20)\d\d)(?!\d)",
                  lambda m: f"{m[1]}-{m[2][-2:]}" if int(m[2]) == int(m[1]) + 1 else m[0], text)
    return " ".join(text.split())


def question_key(text):
    return tuple(re.findall(r"\w+", normalized(text)))


def read_exam(exam):
    turns = exam.get("turns") if isinstance(exam, dict) else None
    if not isinstance(turns, list) or not turns:
        raise ValueError("Exam must contain a nonempty turns array")
    seen = set()
    for turn in turns:
        if not isinstance(turn, dict):
            raise ValueError("Every turn must be a JSON object")
        for key in ("id", "club_id", "question"):
            if not isinstance(turn.get(key), str) or not turn[key].strip():
                raise ValueError(f"Every turn needs a nonempty {key}")
        if turn["id"] in seen:
            raise ValueError(f"Duplicate turn ID {turn['id']}")
        seen.add(turn["id"])
        if turn.get("suite") not in SUITES or turn.get("language") not in ("en", "he"):
            raise ValueError(f"Invalid suite or language for {turn['id']}")
        for key in ("critical", "expected_gap"):
            if key in turn and type(turn[key]) is not bool:
                raise ValueError(f"Invalid {key} for {turn['id']}")
        for key in ("expected_tokens", "expected_refs", "expected_one_of_refs", "forbidden_tokens"):
            values = turn.get(key, [])
            if not isinstance(values, list) or any(
                not isinstance(value, str) or not value.strip() for value in values
            ):
                raise ValueError(f"Invalid {key} for {turn['id']}")
        group = turn.get("conversation_group")
        if group is not None and (not isinstance(group, str) or not group.strip()):
            raise ValueError(f"Invalid conversation_group for {turn['id']}")
    return turns


def encode(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temporary = Path(f.name)
        f.write(encode(data))
        f.flush()
        os.fsync(f.fileno())
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def group_key(turn):
    group = turn.get("conversation_group")
    return turn["suite"], turn["club_id"], group, None if group else turn["id"]


def request(client, method, path, **kwargs):
    import httpx

    started = time.perf_counter()
    try:
        response = client.request(method, path, **kwargs)
    except httpx.HTTPError as exc:
        return dict(error=str(exc), elapsed_ms=1000 * (time.perf_counter() - started))
    out = dict(status=response.status_code, elapsed_ms=1000 * (time.perf_counter() - started))
    try:
        out["body"] = response.json()
    except ValueError:
        out["body"] = response.text
    return out


def valid_chat(result):
    body = result.get("body")
    return result.get("status") == 200 and isinstance(body, dict) and (
        isinstance(body.get("response"), str) and isinstance(body.get("sources"), list)
        and bool(body.get("conversation_id"))
    )


def replay_turn(client, turn, project, thread):
    prefix = f"/api/projects/{project}"
    chat = request(client, "POST", prefix + "/fans/chat", json=dict(
        club_id=turn["club_id"], message=turn["question"], conversation_id=thread
    ))
    if not valid_chat(chat):
        return dict(chat=chat, sources=[], issues=["transport.chat"], verdict="error")

    body = chat["body"]
    reopened = []
    issues = set()
    refs = set()
    for citation in body["sources"]:
        ref = citation.get("ref", "") if isinstance(citation, dict) else ""
        url = citation.get("url", "") if isinstance(citation, dict) else ""
        if not isinstance(ref, str) or not ref or url != f"{prefix}/source/{quote(ref, safe='')}":
            issues.add("source.invalid_link")
            continue
        refs.add(ref)
        result = request(client, "GET", url)
        reopened.append(dict(ref=ref, **result))
        if "status" not in result or result["status"] >= 500:
            issues.add("transport.source")
        elif not source_contains_passage(result, ref):
            issues.add("source.reopen")

    text = normalized(body["response"])
    # Explicit gap answers may themselves carry evidence of the coverage boundary.
    gap = (not refs or any(marker in text for marker in (
        "i need a verified source", "אין לי מקור מאומת", "coverage gap",
        "not available in the pinned", "no verified source", "פער בכיסוי",
    )))
    missing_tokens = [s for s in turn.get("expected_tokens", []) if normalized(s) not in text]
    forbidden_tokens = [s for s in turn.get("forbidden_tokens", []) if normalized(s) in text]
    missing_refs = sorted(set(turn.get("expected_refs", [])) - refs)
    alternatives = set(turn.get("expected_one_of_refs", []))
    missing_alternatives = sorted(alternatives) if alternatives and not alternatives & refs else []
    if missing_refs or missing_alternatives:
        issues.add("retrieval.expected_refs_missing")
    if "expected_gap" in turn and gap != turn["expected_gap"]:
        issues.add("retrieval.unexpected_gap" if gap else "answer.expected_gap_missing")
    if missing_tokens or forbidden_tokens:
        issues.add("answer.tokens")
    if any(c.isalpha() for c in text) and (
        any("\u05d0" <= c <= "\u05ea" for c in text) != (turn["language"] == "he")
    ):
        issues.add("answer.language")
    if body.get("mode") != "offline":
        issues.add("answer.offline_mode")
    checked = (
        bool(turn.get("expected_tokens") or turn.get("expected_refs") or alternatives)
        or "expected_gap" in turn
    )
    verdict = "error" if any(i.startswith("transport.") for i in issues) else (
        "fail" if issues else "pass" if checked else "ungraded"
    )
    return dict(chat=chat, sources=reopened, issues=sorted(issues), verdict=verdict,
                observed_gap=gap, missing_tokens=missing_tokens, forbidden_tokens=forbidden_tokens,
                missing_refs=missing_refs, missing_one_of_refs=missing_alternatives)


def source_contains_passage(result, ref):
    body = result["body"]
    if result["status"] != 200 or not isinstance(body, dict) or body.get("ref") != ref:
        return False
    cite = body.get("citation")
    return isinstance(cite, dict) and bool(cite.get("passage"))


def signature(receipt):
    data = receipt["chat"]["body"]
    return {key: data.get(key) for key in ("response", "mode", "facts", "discussion")}


def run(output, turns, metadata):
    from fastapi.testclient import TestClient
    from kg_rag_pipeline import fan_voice, pack_server, pack_store
    from unittest.mock import patch

    receipts = output / "receipts"
    receipts.mkdir(exist_ok=True)
    rows = []
    threads = {}
    history = defaultdict(list)
    blocked = set()

    def offline(*args, **kwargs):
        raise AssertionError("Provider request during offline IFA replay")

    with tempfile.TemporaryDirectory(prefix="ifa-workspace-", dir=output) as temp:
        workspace = Path(temp)
        pack_store.install("football", workspace)
        os.environ["FOOTBALL_DATA_ENV_FILE"] = str(workspace / "no-env")
        with patch.object(fan_voice, "credential", return_value=None), TestClient(
            pack_server.create_app(workspace, fetch_resource=offline), raise_server_exceptions=False
        ) as client:
            roster = request(client, "GET", "/api/projects/ifa-roster/fans/rosters")
            save(output / "roster.json", roster)
            active = {
                c["id"] for league in roster.get("body", []) if isinstance(league, dict)
                for c in league["clubs"] if c["id"].startswith("ifa-")
            } if roster.get("status") == 200 else set()
            if active != set(metadata["clubs"]):
                raise RuntimeError("Supporter roster did not load the specified IFA pack")
            openings = {}
            for club in sorted(active):
                path = f"/api/projects/ifa-roster/fans/{club}/matchday"
                result = request(client, "GET", path, params={"timezone": "Asia/Jerusalem"})
                openings[club] = result
            save(output / "opening.json", openings)

            for index, turn in enumerate(turns):
                path = receipts / f"{index + 1:04d}.json"
                group = group_key(turn)
                previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
                if previous and previous["verdict"] != "error":
                    rows.append(previous)
                    history[group].append(previous)
                    continue
                if group in blocked:
                    rows.append(dict(turn=turn, verdict="pending", issues=["transport.group_blocked"]))
                    continue
                if turn["club_id"] not in active:
                    result = dict(verdict="fail", issues=["retrieval.club_not_in_pack"])
                else:
                    project = "ifa-" + sha256(encode(group)).hexdigest()[:20]
                    if group not in threads:
                        thread = None
                        for earlier in history[group]:
                            restored = replay_turn(client, earlier["turn"], project, thread)
                            if restored["verdict"] == "error" or signature(restored) != signature(earlier):
                                raise RuntimeError(f"Cannot restore conversation before {turn['id']}")
                            thread = restored["chat"]["body"]["conversation_id"]
                        threads[group] = thread
                    result = replay_turn(client, turn, project, threads[group])
                attempts = [] if previous is None else previous["transport_attempts"] + [
                    {key: previous[key] for key in ("chat", "sources", "issues") if key in previous}
                ]
                row = dict(turn=turn, transport_attempts=attempts, **result)
                save(path, row)
                rows.append(row)
                if row["verdict"] == "error":
                    blocked.add(group)
                elif "chat" in row:
                    threads[group] = row["chat"]["body"]["conversation_id"]
    return rows


def summarize(rows, clubs):
    groups = defaultdict(list)
    for row in rows:
        turn = row["turn"]
        groups[(turn["club_id"], turn["suite"])].append(row)
    gates = []
    for club in clubs:
        earlier = set()
        for suite in ("shared", "independent", "blind"):
            club_rows = groups[(club, suite)]
            for language in ("en", "he") if suite != "blind" else (None,):
                sample = [r for r in club_rows if language is None or r["turn"]["language"] == language]
                distinct = {question_key(r["turn"]["question"]) for r in sample}
                fresh = suite != "blind" or not distinct.intersection(earlier)
                total, required = {"shared": (12, 12), "independent": (12, 10), "blind": (4, 0)}[suite]
                passed = sum(r["verdict"] == "pass" for r in sample)
                complete = all(r["verdict"] in ("pass", "fail") for r in sample)
                balanced = suite != "blind" or Counter(r["turn"]["language"] for r in sample) == {"en": 2, "he": 2}
                gates.append(dict(club_id=club, suite=suite, language=language, total=len(sample),
                                  expected_total=total, distinct=len(distinct), fresh=fresh,
                                  passed=passed, required=required, complete=complete,
                                  passed_gate=len(sample) == len(distinct) == total and fresh and balanced
                                  and complete and passed >= required))
            earlier.update(question_key(r["turn"]["question"]) for r in club_rows)
    critical = [r["turn"]["id"] for r in rows
                if r["turn"].get("critical") and r["verdict"] != "pass"]
    batch_passed = bool(clubs) and not critical and all(g["passed_gate"] for g in gates)
    return dict(
        verdicts=dict(Counter(r["verdict"] for r in rows)),
        issues=dict(Counter(i for r in rows for i in r["issues"])),
        retry_count=sum(len(r.get("transport_attempts", [])) for r in rows),
        reported_gaps=[r["turn"]["id"] for r in rows if r.get("observed_gap")],
        critical_failures=critical, gates=gates,
        batch_gate_passed=batch_passed,
        machine_gate_passed=len(clubs) == 10 and batch_passed,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    exam = parser.add_mutually_exclusive_group(required=True)
    exam.add_argument("--exam", type=Path, help="Private JSON file with a turns array")
    exam.add_argument("--smoke", action="store_true", help="Run built-in packaged baseline")
    parser.add_argument("--pack", type=Path, help="Preview season-ifa.json file or its directory")
    parser.add_argument("--output", type=Path, required=True, help="Private results directory")
    args = parser.parse_args()
    pack = args.pack or PACK
    if pack.is_dir():
        pack = pack / "season-ifa.json"
    pack_bytes = pack.read_bytes()
    staged = json.loads(pack_bytes)
    exam_bytes = args.exam.read_bytes() if args.exam else encode(smoke_exam(staged))
    turns = read_exam(json.loads(exam_bytes))
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    metadata = dict(
        pack_sha256=sha256(pack_bytes).hexdigest(), exam_sha256=sha256(exam_bytes).hexdigest(),
        clubs=sorted(club["id"] for club in staged["clubs"]), preview=bool(args.pack),
        runner_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        server_sha256={
            name: sha256((PACK.parents[2] / name).read_bytes()).hexdigest()
            for name in ("season_supporters.py", "ifa_edition.py", "fan.py", "pack_server.py",
                         "supporter_history.py", "supporter_library.py", "fan_voice.py")
        },
    )
    if library := os.environ.get("FOOTBALL_SUPPORTER_LIBRARY"):
        metadata["library_sha256"] = sha256(Path(library).read_bytes()).hexdigest()
    lock = output / ".running"
    # Stop concurrent writers. A stale lock after abnormal exit must be cleared explicitly.
    try:
        lock.mkdir()
    except FileExistsError:
        parser.error(f"Run already locked at {lock}; clear it only after confirming the process stopped")
    try:
        path = output / "run.json"
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) != metadata:
            parser.error("Results belong to a different exam, pack, or runner. Use a new directory.")
        save(path, metadata)
        os.environ.pop("FOOTBALL_PREVIEW_IFA_PACK", None)
        os.environ.pop("FOOTBALL_PREVIEW_EDITIONS", None)
        for key in ("OPENAI_API_KEY", "FOOTBALL_DATA_API", "FOOTBALL_BILINGUAL_LUNA"):
            os.environ.pop(key, None)
        if args.pack:
            os.environ["FOOTBALL_PREVIEW_IFA_PACK"] = str(pack.resolve())
        started = time.perf_counter()
        rows = run(output, turns, metadata)
        if any(row["verdict"] == "error" for row in rows):
            rows = run(output, turns, metadata)
        summary = dict(**metadata, **summarize(rows, metadata["clubs"]),
                       elapsed_seconds=time.perf_counter() - started)
        openings = json.loads((output / "opening.json").read_bytes())
        summary["opening_failures"] = [
            club for club, result in openings.items() if result.get("status") != 200
            or not isinstance(result.get("body"), dict) or not isinstance(result["body"].get("opening"), list)
        ]
        if summary["opening_failures"]:
            summary.update(batch_gate_passed=False, machine_gate_passed=False)
        save(output / "summary.json", summary)
        print(json.dumps({k: summary[k] for k in (
            "verdicts", "issues", "opening_failures", "retry_count", "batch_gate_passed", "machine_gate_passed", "elapsed_seconds"
        )}, ensure_ascii=False))
        if args.smoke:
            return int(bool(summary["opening_failures"]) or any(r["verdict"] != "pass" for r in rows))
        return int(not summary["batch_gate_passed"])
    finally:
        lock.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
