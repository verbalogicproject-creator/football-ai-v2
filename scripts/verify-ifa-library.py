"""Replay two independent 20-turn supporter threads against a local preview."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen
from uuid import uuid4


SOCIAL = [
    "I used to watch football with my dad, and I miss that sometimes.",
    "זה היה שבוע ארוך ואני שמח שיש רגע לנוח.",
    "I finally made time to cook dinner tonight.",
    "תודה",
    "I think that little bit of quiet is what I needed.",
    "מה נשמע?",
    "I wish I could share one more matchday with my dad.",
]


def request(url, data=None):
    body = json.dumps(data).encode() if data is not None else None
    with urlopen(Request(url, body, {"Content-Type": "application/json"}), timeout=75) as reply:
        return json.load(reply)


def verify(base, output, club_id, rival, legend, glory, hardship, perspective):
    project = f"ifa-library-{club_id.rsplit('-', 1)[1]}-{uuid4().hex[:8]}"
    api = f"{base}/api/projects/{project}"
    exam = [
        ("שלום", None), ("Who is in our current squad?", "7 December 2026"),
        ("מי המאמן שלנו?", "נבדק"), ("Tell me about a club legend", legend),
        ("ספר לי על העיר", "בלומפילד"), ("Tell me about a glorious moment", glory),
        ("ספר על תקופה קשה", hardship), ("What happened next?", " "),
        ("Tell me about the Tel Aviv derby", perspective),
        *[(s, None) for s in SOCIAL],
        ("בוא נחזור לסיפור", "1–4"), ("What was the final score on 2026-09-14?", "4–1"),
        ("Tell me about the derby in 2025–26", None),
        (f"Who is in {rival}'s squad?", None),
    ]
    conversation = None
    rows = []
    for index, (question, expected) in enumerate(exam, 1):
        start = time.monotonic()
        response = request(api + "/fans/chat", dict(
            club_id=club_id, message=question, conversation_id=conversation
        ))
        if conversation:
            assert conversation == response["conversation_id"], question
        conversation = response["conversation_id"]
        text = response["response"]
        reopens = [request(base + source["url"])["citation"] for source in response["sources"]]
        rows.append(dict(turn=index, question=question, answer=text, mode=response["mode"],
                         evidence=reopens, seconds=round(time.monotonic() - start, 3)))
        (output / (club_id + ".json")).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
        if expected is not None:
            assert expected.casefold() in text.casefold() and reopens, (index, question, text)
            assert all(cite["passage"] for cite in reopens)
        else:
            assert not reopens, (index, question, text)
        if index == 14:
            snapshot = request(f"{api}/fans/{club_id}/latest-conversation")
            assert snapshot["conversation_id"] == conversation and len(snapshot["turns"]) == 14
    social = [row for row in rows if row["turn"] in [1, *range(10, 17)]]
    assert sum(row["mode"] == "gpt-6-luna" for row in social) >= 7, social
    print(club_id, len(rows), "turns", sum(len(x["evidence"]) for x in rows), "citations", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(verify, args.url, args.output, *club) for club in (
            ("ifa-28-1061", "Hapoel Tel Aviv", "Avi Nimni", "1991", "הפסדנו", "Maccabi beat"),
            ("ifa-28-2176", "Maccabi Tel Aviv", "Dror Kashtan", "1967", "הירידה", "Hapoel Tel Aviv lost"),
        )]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
