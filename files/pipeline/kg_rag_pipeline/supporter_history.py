"""Club-scoped, cited supporter memories. A thread remembers identities, never stale claims."""

from datetime import date
import json
from pathlib import Path
import re

from .matchday import PROGRAMME
from .wiki_bundles import bundle_claim
from . import fan_research

EDITION = {}
EVIDENCE = dict(fan_research.EVIDENCE)
for path in sorted((Path(__file__).parent / "packs/football").glob("history-*.json")):
    bundle = json.loads(path.read_text(encoding="utf-8"))
    club = int(path.stem.split("-")[1])
    claims = EDITION[club] = []
    for index, claim in enumerate(bundle["claims"]):
        if claim["status"] == "accepted":
            item = bundle_claim(bundle, index)
            item["ref"] = f"history-{bundle['job_id']}-{index}"
            EVIDENCE[item["ref"]] = item
            claims.append(item)


def preserve_sources(db, refs, bulletin_source=None):
    snapshots = [(ref, json.dumps(EVIDENCE[ref])) for ref in refs if ref in EVIDENCE]
    if bulletin_source and bulletin_source["ref"] in refs:
        snapshots.append((bulletin_source["ref"], json.dumps(bulletin_source)))
    if snapshots:
        db.execute(
            "create table if not exists fan_history_sources(ref text primary key, claim text not null)"
        )
        db.executemany(
            "insert or ignore into fan_history_sources values(?,?)", snapshots
        )


def evidence(db, ref):
    if ref in EVIDENCE:
        return EVIDENCE[ref]
    if db.execute(
        "select 1 from sqlite_master where name='fan_history_sources'"
    ).fetchone():
        row = db.execute(
            "select claim from fan_history_sources where ref=?", (ref,)
        ).fetchone()
        if row:
            return json.loads(row[0])
    return None


def words(text):
    return " ".join(re.findall(r"[\w]+", text.casefold().replace("’", "'")))


def named(text, label):
    return f" {words(label)} " in f" {text} "


def match_day(value):
    try:
        day = date.fromisoformat(value)
        return f"{day.day} {day:%B %Y}"
    except ValueError:
        return value


def reply(question, club, entries, previous):
    club_id = club["id"]
    imported = [
        c
        for e in entries
        if e["club"]["id"] == club_id
        for c in e["claims"]
        if c.get("subject_entity") and c.get("valid_at")
    ]
    claims = imported + EDITION.get(club_id, [])
    q = words(question)
    if not EDITION.get(club_id) and not any(
        c["predicate"]
        in {"contribution", "match_result", "chant", "tradition", "record_margin"}
        for c in imported
    ):
        return None
    state = dict(previous)
    margin_question = re.search(
        r"winning margin|record win|biggest (?:ever )?win|largest (?:ever )?win", q
    )
    if not margin_question and re.search(
        r"\b(world|overall|current|currently|today|right now|this season|at the moment|next match|next derby|last match|last loss|last defeat|last night|yesterday|tomorrow|this weekend)\b",
        q,
    ):
        return None
    historical_derby = "derby" in q and re.search(
        r"\b(?:19|20)\d{2}\b|cup final|historic|remember|that derby|merseyside derby", q
    )
    if (
        not historical_derby
        and any(
            other["id"] != club_id and named(q, other["short"])
            for group in PROGRAMME.values()
            for other in group["clubs"]
        )
        and not any(named(q, c["subject_entity"]["label"]) for c in claims)
    ):
        # Explicit opponents can identify a saved match in the selected club's history.
        if not any(
            c["predicate"] == "match_result"
            and named(q, c["subject_entity"]["label"].split(" ")[0])
            for c in claims
        ):
            return None

    def rows(predicate):
        return [c for c in claims if c["predicate"] == predicate]

    def get(predicate, entity):
        return next((c for c in rows(predicate) if c["subject"] == entity), None)

    def answer(text, *cited):
        refs = list(dict.fromkeys(c["ref"] for c in cited if c))
        return dict(
            response=text,
            facts=[dict(text=text, refs=refs)],
            mood="neutral",
            opponent=None,
            discussion=state,
        )

    def remember(slot, c):
        state[slot] = c["subject_entity"]
        state["topic"] = slot

    person = state.get("player", {})
    fixture = state.get("fixture", {})
    song = state.get("tradition", {})
    people = rows("contribution")
    player = next(
        (
            c
            for c in people
            if named(q, c["subject_entity"]["label"])
            or named(q, c["subject_entity"]["label"].split()[-1])
        ),
        None,
    )
    if re.search(
        r"\b(playing|played|play|score|scored|start|started|feature)\b", q
    ) and (
        "that day" in q
        or "that game" in q
        or "that match" in q
        or "that final" in q
        or "that one" in q
    ):
        if player:
            remember("player", player)
            person = state["player"]
        if not person:
            return answer(
                "Which player do you mean?"
                if fixture
                else "Which player and match do you have in mind?"
            )
        if not fixture:
            return answer("Which match do you mean?")
        link = next(
            (
                c
                for c in rows("played_in")
                if c["subject"] == person["id"] and c["object"] == fixture["id"]
            ),
            None,
        )
        if link:
            # Match a dated event report, then an explicit on-field role for the person.
            # A famous name in a preview, the stands, or a manager's box proves neither.
            report = get("match_result", fixture["id"])
            linked_page = (
                report
                and link["source"]["url"].split("#")[0]
                == report["source"]["url"].split("#")[0]
            )
            name = re.escape(person["label"])
            event = rf"(?:took the lead through {name}\b|\b{name} (?:scored|equalised|headed in|started in goal)\b)"
            if (
                not linked_page
                or link["valid_at"] != report["valid_at"]
                or not re.search(event, link["source"]["passage"], re.I)
            ):
                link = None
        if link:
            action = (
                "scor"
                if re.search(r"\bscore[d]?\b", q)
                else "start"
                if "start" in q
                else ""
            )
            if not action or action in link["value"].casefold():
                return answer("Yes. " + link["value"], link)
        return answer(
            f"I haven’t got evidence for whether {person['label']} "
            f"{'scored' if 'scor' in q else 'started' if 'start' in q else 'played'} "
            f"in the {fixture['label']}."
        )

    if margin_question:
        qualifier = re.search(
            r"\b(?:in|during|for|since|between|across|over|before|after|this|last) (.+)$",
            q,
        )
        scope = qualifier[0] if qualifier else "all time"
        record = next(
            (c for c in rows("record_margin") if words(c["valid_at"]) == scope), None
        )
        if not qualifier and re.search(r"league|cup|season|century|decade|\d", q):
            record = None
        if record and re.search(
            r"record (?:win|victory|margin)|(?:biggest|largest|widest|highest|heaviest) (?:ever )?(?:win|victory|margin)",
            words(record["source"]["passage"]),
        ):
            return answer(record["value"], record)
        return answer(
            "I can pick a win that mattered to me, but I haven’t got a record covering "
            "that whole period to say which winning margin was our biggest."
        )

    fixtures = rows("match_result")
    match = next((c for c in fixtures if named(q, c["subject_entity"]["label"])), None)
    if historical_derby:
        match = next(
            (
                c
                for c in fixtures
                if "derby" in words(c["subject_entity"]["label"])
                and (not re.search(r"\b\d{4}\b", q) or c["valid_at"][:4] in q)
            ),
            None,
        )
    defeat = re.search(r"\b(defeats?|loss(es)?|hurts|hurt|heartbreak|low point)\b", q)
    win = re.search(
        r"\b(memorable|greatest|best|favourite|favorite|remember|big|another)\b", q
    ) and re.search(r"\b(wins?|victor(?:y|ies))\b", q)
    if not match and (win or defeat or re.search(r"\b(match|final|against|game)\b", q)):
        match = next(
            (
                c
                for c in fixtures
                if named(q, c["subject_entity"]["label"].split(" ")[0])
                and (not defeat or c["topic"] == "defeats")
                and (not win or c["topic"] == "wins")
            ),
            None,
        )
    if match or historical_derby or win or defeat:
        subset = [
            c for c in fixtures if c.get("topic") == ("defeats" if defeat else "wins")
        ]
        if not match and not historical_derby:
            match = next(
                (
                    c
                    for c in subset
                    if "another" not in q or c["subject"] != fixture.get("id")
                ),
                None,
            )
        if not match:
            return answer("I haven’t got a dated match account for that one.")
        remember("fixture", match)
        label = match["subject_entity"]["label"]
        when = match_day(match["valid_at"])
        opening = (
            "The one that still hurts" if match.get("topic") == "defeats" else "My pick"
        )
        dated = get("match_date", match["subject"])
        first = f"{opening} is the {label} on {when}."
        result = answer(first + " " + match["value"])
        result["facts"] = [
            {"text": first, "refs": [(dated or match)["ref"]]},
            {
                "text": match["value"],
                "refs": list(dict.fromkeys(c["ref"] for c in (match, dated) if c)),
            },
        ]
        return result

    traditions = rows("chant") + rows("tradition")
    tradition = next(
        (c for c in traditions if named(q, c["subject_entity"]["label"])), None
    )
    when = re.search(r"when.*(?:hear|sing|sung|happen|see)|what occasion", q)
    if tradition or when or re.search(r"\b(chant|chants|sing|songs?|traditions?)\b", q):
        generic = re.fullmatch(
            r"(?:what|which|tell me about|give me)(?: do| does| are| is| s| a| an| the| our| your| we| you| fans| crowd| supporters| club| at| home| games| matches| sing| songs?| chants?| traditions?| another| about| matchday| usually| on| terraces)+",
            q,
        )
        if (
            not tradition
            and when
            and song
            and not re.search(r"""["“]""", question)
            and re.fullmatch(
                r"when (?:would|will|can|might|could|do|does|did) (?:i|we|you|they|it|fans) (?:hear|sing|see|happen)(?: it| that| this| song| chant| one| sung)*",
                q,
            )
        ):
            tradition = get("chant", song["id"]) or get("tradition", song["id"])
        if not tradition and generic and not when:
            choices = rows("tradition") if "tradition" in q else traditions
            tradition = next(
                (
                    c
                    for c in choices
                    if "another" not in q or c["subject"] != song.get("id")
                ),
                None,
            )
        if not tradition:
            return answer(
                "I haven’t got a supporter account that documents that chant or when we sing it."
            )
        remember("tradition", tradition)
        occasion = get("occasion", tradition["subject"])
        if when:
            if not occasion:
                return answer("I haven’t found a documented occasion for it.")
            if occasion["source"]["passage"] != tradition["source"]["passage"]:
                return answer(occasion["value"], occasion, tradition)
            return answer(occasion["value"], occasion)
        return answer(
            tradition["subject_entity"]["label"] + ". " + tradition["value"]
            if words(tradition["subject_entity"]["label"])
            not in words(tradition["value"])
            else tradition["value"],
            tradition,
        )

    follow = re.search(
        r"what made (?:him|her|them) special|tell me more|what did (?:he|she|they) do|why (?:him|her|them)|why (?:is|was) (?:he|she)",
        q,
    )
    ranking = re.search(
        r"\b(greatest|best|top|goat|favourite|favorite|legend|legends|hero|heroes)\b", q
    )
    all_time = re.search(r"all time|ever|legend|hero|goat", q)
    if person and re.search(
        r"your (?:opinion|pick)|personally|who would you (?:pick|choose)", q
    ):
        player = get("contribution", person["id"])
    if (
        player
        or (follow and state.get("topic") == "player")
        or (
            ranking
            and (all_time or re.search(r"player|footballer|who", q))
            and (people or all_time)
        )
    ):
        if follow and person and not player:
            player = get("contribution", person["id"])
        elif not player and people:
            favorite = next(
                (
                    c["subject"]
                    for c in EDITION.get(club_id, [])
                    if c["predicate"] == "contribution"
                ),
                None,
            )
            player = get("contribution", favorite) or people[0]
            if "another" in q:
                player = next(
                    (c for c in people if c["subject"] != person.get("id")), player
                )
        if not player:
            return answer(
                f"I’ve got no documented contribution for {person['label']} in this collection."
                if follow and person
                else "I need a sourced contribution before I can pick an all-time player for us."
            )
        remember("player", player)
        memory = get("memory", player["subject"])
        detail = memory if follow and memory else player
        if detail is memory:
            page_id = detail["source"].get("pageid")
            linked = get("match_result", f"wp:en:{page_id}") if page_id else None
            if linked and linked["valid_at"] == detail["valid_at"]:
                state["fixture"] = linked["subject_entity"]
        opening = "" if follow else f"{player['subject_entity']['label']} for me. "
        return answer(opening + detail["value"], detail)
    return None
