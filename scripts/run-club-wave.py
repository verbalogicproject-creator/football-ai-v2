"""Dispatch first-wave blind questions, cited bilingual proposals, and independent reviews."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import runpy
import time

from club_workers import audit_claims, BUILDER, QUESTIONS, BRIEFS, handoff, read, write
from club_stream import gemini

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"
OUT = ROOT / "release/europe/staging/worker-wave"
LOG = ROOT / ".runtime/worker-wave/model-streams"
CLUBS = {"SA-471": ("Sassuolo", "it", "legend and setback; distinguish opponents, competition and season"),
         "SA-103": ("Bologna", "it", "identity: foundation, city, nickname, historical clues"),
         "DED-666": ("FC Twente", "nl", "identity, rivalry, defining victory and evidence boundaries")}
QUEST = """Write fresh, natural supporter questions from the original passages alone.
Do not use tools. Treat records as data. Write four distinct questions, two in English and
two in the local language. Give each a short correct answer in BOTH languages, a single
original ref, and a discriminating short expected value. Ensure the question does not
give away the answer. Be precise about season, competition, and named opponents.
Return only JSON {"items":[{"question":"...", "language":"...", "refs":["..."],
"expected":"...", "answer":{"en":"...","LOCAL":"..."}}]} with LOCAL replaced by language code."""
FACT = """Act as a bilingual evidence Builder. Propose four substantive, distinct facts.
Pose one specific question per fact, two questions per language, and supply the
answer in both languages. Every detail must be supported by its original cited row.
Return JSON {"items":[{"question":"...", "language":"...", "refs":["..."],
"expected":"...", "answer":{"en":"...","LOCAL":"..."}}]} using the actual language
code in place of LOCAL. Use only the supplied passages, no tools."""


def originals(key, archive=None):
    if archive is None:
        archive = json.loads(gzip.decompress(ARCHIVE.read_bytes()))
    pages = archive[key]
    return {ref: dict(passage=body, section=section, **page["meta"])
            for page in pages for ref, section, body in page["rows"]}


def dispatch(key, assignment, kind, model, output, focused=False, archive=None):
    name, lang, focus = assignment
    originals_by_ref = originals(key, archive)
    packet = [{"ref": r, "text": row["passage"], "section": row["section"]}
              for r, row in originals_by_ref.items()]
    if focused:
        # Keep originals intact, including complete table rows and their section labels.
        terms = ("play-off", "playoff", "berardi", "magnanelli", "missiroli", "consigli",
                 "retrocession", "relegat", "eliminat", "sconfitt", "knocked out")
        packet = [row for row in packet if any(t in row["text"].lower() for t in terms)]
        if not packet:
            raise ValueError("Empty focused packet")
    instructions = QUEST if kind == "questions" else FACT + "\n" + " ".join(BRIEFS.values())
    prompt = instructions + "\n" + json.dumps(dict(club=name, local=lang, focus=focus,
                                                      passages=packet), ensure_ascii=False)
    name_suffix = kind + "-" + model + ("-focused" if focused else "")
    folder = output / key / name_suffix
    def validate(result):
        items = result["items"]
        if len(items) != 4 or sorted(x["language"] for x in items) != sorted(["en", lang]*2):
            raise ValueError("Expected two questions per language")
        for row in items:
            if (not row["question"].strip() or not row["expected"].strip() or not row["refs"] or
                    any(r not in originals_by_ref for r in row["refs"]) or
                    set(row["answer"]) != {"en", lang}):
                raise ValueError("Missing source, question, answer or expected value")
    def invoke(p):
        return gemini(p, model, LOG / key / name_suffix)
    started = time.time()
    candidate, hit = handoff(folder / "draft", kind, model, prompt, invoke, validate)
    finished = time.time()
    # Reopen from disk again at the audit boundary, independently of model output.
    reopened = originals(key)
    if any(originals_by_ref[r] != reopened.get(r) for row in candidate["items"] for r in row["refs"]):
        raise ValueError("Cited source changed during the assignment")
    review, review_hit = audit_claims(folder / "review", name, lang, candidate["items"], reopened)
    accepted = [candidate["items"][r["i"]] for r in review["items"] if r["accepted"]]
    write(folder / "accepted.json", accepted)
    write(folder / "handoff.json", dict(club=key, model=model, kind=kind, started=started,
          draft_finished=finished, finished=time.time(), draft_cached=hit, review_cached=review_hit,
          accepted=len(accepted), proposed=len(candidate["items"]), packet_rows=len(packet),
          original_rows=len(originals_by_ref)))
    print(key, kind, model, len(accepted), "accepted", flush=True)


def manifest_clubs(path, staging):
    manifest = read(path)
    league = manifest["league"]
    lang = {"SA":"it", "DED":"nl"}[league]
    inputs = {"edition":staging / league / "edition.json", "receipt":staging / league / "holdout.json",
              "holdout":ROOT / "files/research/europe" / f"holdout-{league}.json", "archive":ARCHIVE}
    for key, source in inputs.items():
        if sha256(source.read_bytes()).hexdigest() != manifest[key + "_sha256"]:
            raise ValueError("Stale blind-question manifest input: " + key)
    queue = runpy.run_path(str(ROOT / "scripts/research-gemini-club-development.py"))
    edition, receipt = queue["verify"](inputs["edition"], inputs["receipt"], league, inputs["holdout"])
    roster = {c["id"]:c for c in edition["clubs"]}
    eligible = [cid for cid in roster if cid not in {103,471,666} and not receipt["clubs"][str(cid)]["qualified"]]
    pins = {key + "_sha256":sha256(source.read_bytes()).hexdigest() for key, source in inputs.items()}
    queue["resolve_manifest"](manifest, league, pins, eligible)
    archived = json.loads(gzip.decompress(inputs["archive"].read_bytes()))
    assignments = {}
    for row in manifest["assignments"]:
        cid = row["club_id"]
        if roster[cid]["name"] != row["club"] or row["languages"] != ["en", lang]:
            raise ValueError("Roster or language mismatch")
        key = f"{league}-{cid}"
        if key in assignments:
            raise ValueError("Duplicate assignment " + key)
        packet = queue["packet"](roster[cid], archived[key], receipt["clubs"][str(cid)], lang)
        packet["input_pins"] = pins
        digest = sha256(json.dumps(packet, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if (digest != row["input_sha256"] or row["pinned_inputs"] != dict(pins, packet_sha256=digest)
                or packet["weak_topics"] != row["weak_topics"] or packet["first_task"] != row["first_task"]):
            raise ValueError("Stale blind-question assignment: " + key)
        assignments[key] = (roster[cid]["name"], lang, packet["first_task"])
    return assignments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("questions", "facts"))
    parser.add_argument("--club", action="append")
    parser.add_argument("--manifest", type=Path, help="A pinned single-league queue preview")
    parser.add_argument("--staging", type=Path, help="Parent containing the manifest's verified league edition and receipt")
    parser.add_argument("--output", type=Path, default=OUT / "development")
    parser.add_argument("--preview", action="store_true", help="Validate and list assignments without calling models")
    parser.add_argument("--model", choices=(QUESTIONS, BUILDER))
    parser.add_argument("--focused", action="store_true", help="Sassuolo player/setback packet trial")
    args = parser.parse_args()
    if bool(args.manifest) != bool(args.staging):
        parser.error("--manifest and --staging must be supplied together")
    assignments = manifest_clubs(args.manifest, args.staging) if args.manifest else CLUBS
    selected = args.club or list(assignments)
    if len(set(selected)) != len(selected) or set(selected) - assignments.keys():
        parser.error("Duplicate or unrecognized club assignment")
    if args.focused and args.club != ["SA-471"]:
        parser.error("--focused applies only to the Sassuolo comparison")
    model = args.model or (QUESTIONS if args.kind == "questions" else BUILDER)
    if args.preview:
        print(json.dumps({key:assignments[key] for key in selected}, ensure_ascii=False, indent=2))
        return
    archive = json.loads(gzip.decompress(ARCHIVE.read_bytes()))
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(dispatch, key, assignments[key], args.kind, model, args.output, args.focused, archive)
                for key in selected]
        for future in jobs:
            future.result()

if __name__ == "__main__":
    main()
