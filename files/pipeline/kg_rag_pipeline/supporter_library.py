"""Conversation evidence from an opt-in, read-only club library edition."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

from . import ifa_edition, supporter_guard, supporter_history

TOPICS = (
    ("squad", r"\b(?:current squad|squad|roster|first team players|who is in the team)\b|סגל|מי משחק בקבוצה"),
    ("coach", r"^(?:who is (?:our|the) (?:current |head )?coach|who coaches us|מי המאמן(?: הנוכחי| שלנו)?)$"),
    ("derby", r"\b(?:derby|rivalry|rivalries)\b|דרבי|יריבות"),
    ("legend", r"\b(?:legends?|club heroes|all time greats)\b|אגדות|אגדה|שחקני עבר"),
    ("glory", r"\b(?:glory|glorious|greatest moment|great moments|best moment|high point|triumph|tell me a (?:club )?story)\b|רגעי תהילה|רגע גדול|רגעים גדולים|הישג גדול|ספר לי סיפור"),
    ("hardship", r"\b(?:hard times|hardest|tough times|difficult|challenging|setback|low point|dark days)\b|תקופה קשה|תקופות קשות|זמנים קשים|משבר|ירידת ליגה"),
    ("city", r"\b(?:city|neighbou?rhood|matchday tradition|local tradition)\b|עיר|שכונה|מסורת"),
)
FOLLOW = re.compile(
    r"^(?:tell me more|go on|what happened (?:next|after that)|back to (?:the|that) story|"
    r"continue(?: the story)?|ספר עוד|תמשיך(?: את הסיפור)?|מה קרה (?:אחר כך|בהמשך)|בוא נחזור לסיפור)$"
)


class Library:
    def __init__(self, path):
        self.uri = Path(path).resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
        with self.connect() as db:
            version = db.execute("pragma user_version").fetchone()[0]
            if version != 1:
                raise ValueError("Unsupported supporter library edition")
            self.profiles = {club: json.loads(data) for club, data in db.execute(
                "select club_id,data from profile"
            )}
            for ref, data in db.execute("select ref,data from source"):
                source = json.loads(data)
                if ref in supporter_history.EVIDENCE and supporter_history.EVIDENCE[ref]["source"] != source:
                    raise ValueError(f"Conflicting supporter source {ref}")
                supporter_history.EVIDENCE[ref] = {"source": source}

    def connect(self):
        return closing(sqlite3.connect(self.uri, uri=True))

    def rows(self, club):
        with self.connect() as db:
            return [json.loads(data) for data, in db.execute(
                "select data from record where club_id=? order by ordinal", (club,)
            )]

    def references(self, club):
        return {ref for row in self.rows(club) for beat in row["beats"] for ref in beat["refs"]}

    def answer(self, pack, club, question, prior):
        q = ifa_edition.normalize(question)
        he = bool(re.search("[א-ת]", question) or "in hebrew" in q)
        lang = "he" if he else "en"
        date = ifa_edition.question_date(question)
        years = set(map(int, re.findall(r"\b(?:18|19|20)\d\d\b", q)))
        other = ifa_edition.teams_in(pack, q) - {club["id"]}
        if ifa_edition.NEXT_MATCH.search(q):
            return None
        if re.search(r"\b(?:who scored|half time|halftime)\b|מי כבש|מחצית", q):
            return None
        records = self.rows(club["id"])
        focus = prior.get("library_focus")
        follow = FOLLOW.fullmatch(q) if not date and not years and not other else None
        repeat = q in ifa_edition.REPEAT
        if not follow and not repeat and re.search(r"\b(?:points|stadium|ground|founded|nickname)\b|נקודות|האצטדיון הביתי|נוסד|כינוי", q):
            return None
        named = [r for r in records if any(f" {ifa_edition.normalize(term)} " in f" {q} " for term in r.get("terms", []))]
        topic = next((kind for kind, pattern in TOPICS if re.search(pattern, q)), None)
        wants_venue = bool(re.search(ifa_edition.FIXTURE_VENUE, q))
        if date and (re.search(ifa_edition.RESULT, q) or wants_venue):
            matches = [r for r in records if r.get("fixture", {}).get("date") == date]
            if matches:
                named = matches
                topic = "match"
        if follow or repeat:
            chosen = next((r for r in records if r["id"] == focus), None)
            if chosen is None:
                return None
            prior_step = prior.get("library_step", 0)
            if repeat and prior.get("ifa_refs") != chosen["beats"][prior_step]["refs"]:
                return None
            step = prior_step + bool(follow)
        else:
            if not topic and not named:
                return None
            candidates = named or [r for r in records if r["kind"] == topic]
            candidates = [r for r in candidates if (
                (not other or r["kind"] in {"derby", "match"} and other <= set(r.get("opponents", [])))
                and (not years or years <= set(r.get("years", [])))
                and (not date or r.get("fixture", {}).get("date") == date)
            )]
            if not candidates:
                return ifa_edition.gap(he, prior) if other or topic in {"squad", "coach", "derby"} else None
            visited = prior.get("library_seen", [])
            chosen = next((r for r in candidates if r["id"] not in visited), candidates[0])
            step = 0
        beats = chosen["beats"]
        if step >= len(beats):
            text = ("זה סוף הסיפור ששמור לי. רוצה לשמוע על עוד רגע מאותה תקופה?"
                    if he else "That's the end of the story I have. Want to talk about another moment from that era?")
            return dict(ifa_edition.reply(text, []), discussion=prior, unmatched=True)
        beat = beats[step]
        visited = list(dict.fromkeys([*prior.get("library_seen", []), chosen["id"]]))[-20:]
        text = beat[lang]
        venue = chosen.get("fixture", {}).get("venue")
        if wants_venue and venue and venue not in text:
            text += f" בלוח מופיע המגרש {venue}." if he else f" The published venue is {venue}."
        return ifa_edition.reply(text, beat["refs"], dict(
            prior, library_focus=chosen["id"], library_step=step, library_seen=visited,
            research_focus=club["entity"] + "/story/" + chosen["id"],
        ))


def configured():
    path = os.getenv("FOOTBALL_SUPPORTER_LIBRARY")
    return Library(path) if path else None


def memory(question, turns):
    """Select older user context without treating previous replies as evidence."""
    tokens = {word for word in ifa_edition.normalize(question).split() if len(word) >= 3}
    earlier = []
    for user_text, _ in turns[:-6]:
        if supporter_guard.directive(user_text):
            continue
        words = set(ifa_edition.normalize(user_text).split())
        score = len(tokens & words)
        if score:
            earlier.append((score, user_text[:300]))
    return [text for _, text in sorted(earlier, key=lambda item: item[0], reverse=True)[:3]]
