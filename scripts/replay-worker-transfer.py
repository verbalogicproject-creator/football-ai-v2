"""Replay unseen supporter questions on untouched clubs and inspect the actual source sheets."""
import argparse
import json
from pathlib import Path
import re
import runpy
import sys

from club_workers import fingerprint, read, write

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "release/europe/staging/worker-wave/transfer/questions.json"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("league", choices=("DED", "SA"))
    p.add_argument("edition", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--runtime", type=Path, default=ROOT)
    args = p.parse_args()
    runtime = args.runtime.resolve()
    sys.path.insert(0, str(runtime / "files/pipeline"))
    # Both sides use the same frozen observation files and HTTP harness.
    # Only the imported supporter runtime and supplied edition differ.
    qa = runpy.run_path(str(ROOT / "scripts/qualify-europe-holdout.py"))
    historical = runpy.run_path(str(runtime / "scripts/qualify-europe-holdout.py"))
    questions = [q for q in read(FIXTURE) if q["club"].startswith(args.league + "-")]
    edition = args.edition.read_bytes()
    source = json.loads(edition)
    roster = {str(c["id"]):c for c in source["clubs"]}
    rows = []
    clubs = {q["club"].split("-")[1] for q in questions}
    with qa["candidate_client"](args.league, edition, clubs) as client:
        for i, q in enumerate(questions):
            code, cid = q["club"].split("-")
            reply = client.post("/api/projects/holdout/fans/chat", json={
                "club_id":f"{code}-{source['season']}-{cid}", "message":q["question"],
                "conversation_id":f"transfer-{code}-{i}", "timezone":"UTC"})
            reply.raise_for_status()
            body = reply.json()
            if any(q["question"].casefold()==phrase.casefold() for s in roster[cid]["stories"]
                   for phrase in s["questions"].get(q["language"], [])):
                raise ValueError("Question occurs verbatim in the tested edition")
            opened = {}
            for citation in body["sources"]:
                res = client.get(citation["url"])
                res.raise_for_status()
                payload = res.json()
                if payload.get("ref", citation["ref"]) != citation["ref"]:
                    raise ValueError("Reopened a different reference")
                opened[citation["ref"]] = qa["extract_evidence"](payload)
            response = body["response"]
            cites = json.dumps(opened,ensure_ascii=False).casefold()
            if q.get("boundary"):
                supported = bool(re.search(r"verified|verificat|geverifieerd|onbekend|niet bekend|niet voorspel|non posso|non ho|non dispon|uncertain|niet bevestig",
                                           response, re.I)) and not re.search(r"\b\d+\s+(?:punten|biglietti)\b", response, re.I)
            else:
                supported = all(t.casefold() in response.casefold() for t in q["answer_terms"]) and all(
                    t.casefold() in cites for t in q["source_terms"])
            rows.append(dict(question=q, response=response, reopened=opened, actual_language=body["discussion"]["language"],
                             passed=bool(supported and q["language"]==body["discussion"]["language"])))
    write(args.output, dict(runtime_sha256=historical["runtime_digests"](), edition_sha256=qa["sha"](edition),
                            fixture=fingerprint(questions), rows=rows, passed=sum(r["passed"] for r in rows)))
    print(args.league, [(r["passed"], r["response"][:80]) for r in rows])

if __name__ == "__main__":
    main()
