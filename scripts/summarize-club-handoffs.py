"""Summarize measured handoffs separately from the time between club integration milestones."""
from pathlib import Path
from statistics import median

from club_workers import read, write

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "release/europe/staging/worker-wave"


def usage(entries, field):
    return sum((entry.get("usage") or {}).get(field, 0) for entry in entries)


def main():
    teams = {}
    for club in sorted((STAGE / "development").iterdir()):
        paths = [club / "questions-gemini-4-neon-low", club / "facts-gemini-4-hydrogen-medium"]
        if not all((p / "accepted.json").exists() for p in paths):
            continue
        first, last = None, None
        total_draft, total_review = 0, 0
        tasks = []
        for p in paths:
            draft = read(p / "draft/checkpoint.json")
            audit = read(p / "review/checkpoint.json")
            accepted = read(p / "accepted.json")
            first = draft["started"] if first is None else min(draft["started"], first)
            last = audit["finished"] if last is None else max(audit["finished"], last)
            total_draft += draft["elapsed_s"]
            total_review += audit["elapsed_s"]
            tasks.append(dict(task=p.name, model=draft["model"], accepted=len(accepted),
                              draft_s=draft["elapsed_s"], review_s=audit["elapsed_s"],
                              transition_s=max(0, audit["started"]-draft["finished"]),
                              builder_wait_s=draft.get("queue_wait_s"), review_wait_s=audit.get("review_wait_s"),
                              builder_attempts=len(draft.get("attempts",[1])), review_attempts=len(audit.get("attempts",[1])),
                              retry_reasons=[a["retry_reason"] for record in (draft,audit)
                                             for a in record.get("attempts",[]) if a.get("retry_reason")],
                              builder_input=usage([draft],"input_tokens"), builder_output=usage([draft],"output_tokens"),
                              auditor_input=usage([audit],"input_tokens"), auditor_output=usage([audit],"output_tokens"),
                              source_pin=audit["dependencies"][-1], disposition="independently_reviewed"))
        out = dict(tasks=tasks, initial_research_s=total_draft, initial_review_s=total_review,
                   first_assignment_epoch=first, audited_inputs_ready_epoch=last, elapsed_to_audited_inputs_s=last-first)
        exam = STAGE / club.name.split("-")[0] / "exam-timing.json"
        if exam.exists():
            timing = read(exam)
            out.update(seconds_from_audit_to_final_exam_start=timing["started"]-last,
                       shared_replay_s=timing["shared_seconds"], independent_replay_s=timing["independent_seconds"],
                       final_receipt_epoch=timing["finished"],
                       elapsed_assignment_to_league_receipt_s=timing["finished"]-first)
        teams[club.name] = out
    # First-wave workers ran concurrently, so these are handoff seconds and per-club elapsed times.
    write(STAGE / "handoff-scorecard.json", dict(clubs=teams,
          human_input={"DED-666":"Supporter confirmed one Dutch merger sentence.",
                       "SA":"No volunteers supplied. Two invitations drafted. Both sessions outstanding."},
          median_builder_s=median(t["draft_s"] for c in teams.values() for t in c["tasks"]),
          median_auditor_s=median(t["review_s"] for c in teams.values() for t in c["tasks"]),
          integration_window="Includes coordinator/reviewer work, development replays, retries, and waiting for a common runtime freeze; not pure coding time."))

if __name__ == "__main__":
    main()
