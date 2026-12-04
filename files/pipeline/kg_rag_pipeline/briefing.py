"""Local interpretation and evidence-backed operations for a match briefing."""

import re
from dataclasses import dataclass
from .football_data import aliases, club_name, fixture, ref, utc
from .football import score


@dataclass(frozen=True)
class Intent:
    operations: tuple
    unknown: tuple
    both: bool
    meetings: int


# Unconsumed constraints must trigger clarification. A club, date, competition,
# or filter outside this vocabulary cannot silently broaden the result.
GRAMMAR = frozenset(
    """a about against and apart are as at be been between big both by can
clash close club clubs compare did difference do does done each encounter face faces
far fare five fixture fixtures for form from game games gap give happened has have
higher how i in is last late lately latest league many match matches me meet meeting
meetings most much next of on opponent out over picked places play played playing
please points position positions previous rank recent recently result results s
schedule see separate show side sides sit stand standings table take team teams
the their them they time to two upcoming up v versus vs was we were what when where
which who whom will with won would 2 5""".split()
)


def interpret(text, named_count, previous=None):
    words = set(
        re.findall(r"\w+", text.replace("@club", " ").replace("premier league", " "))
    )
    nxt = bool(words & {"upcoming", "next", "opponent"})
    form = (
        bool(words & {"form", "lately", "recently", "five", "5"})
        or "recent results" in text
    )
    meeting = (
        bool(words & {"meeting", "meetings", "encounter", "clash", "meet"})
        or "head-to-head" in text
        or (
            named_count == 2
            and bool(words & {"between", "against", "versus", "played", "v", "vs"})
            and bool(words & {"last", "previous", "latest"})
        )
    )
    standings = bool(
        words
        & {"standings", "table", "positions", "position", "apart", "gap", "places"}
    ) or ("difference" in words and "points" in words)
    operations = tuple(
        k
        for k, on in (
            ("next", nxt),
            ("standings", standings),
            ("form", form),
            ("meeting", meeting),
        )
        if on
    )
    if (
        not operations
        and previous
        and previous.get("pending") == "form"
        and (text in {"both", "both clubs", "both teams"} or text == "@club")
    ):
        operations = ("form",)
    if not operations:
        return None
    if "head-to-head" in text:
        words.discard("head")
    if nxt and words & {"last", "previous", "latest"} and not (form or meeting):
        words.add("conflicting fixture order")
    return Intent(
        operations,
        tuple(sorted(words - GRAMMAR)),
        "both" in words,
        2 if words & {"two", "2"} else 1,
    )


def clarify(text, context=None, choices=()):
    return dict(
        status="clarification_needed",
        text=text,
        refs=[],
        context=context,
        choices=choices,
    )


def run(intent, ids, teams, feeds, rows, links, conflicts, previous):
    matches = feeds.get("matches", {})
    if not matches:
        return dict(
            status="insufficient_evidence",
            text="Sync Premier League fixtures to start a briefing.",
            refs=[],
        )
    if intent.unknown:
        return clarify(
            "I couldn’t resolve “"
            + " ".join(intent.unknown)
            + "”. Which Premier League club or match detail do you mean?",
            previous,
        )
    ids = list(dict.fromkeys(ids))
    prior = previous or {}
    pair = [i for i in (prior.get("focus"), prior.get("opponent")) if i in teams]
    if len(ids) > 2 or ("next" in intent.operations and len(ids) > 1):
        return clarify("Which one club’s next fixture do you want?", previous)
    focus = ids[0] if ids else next(iter(pair), None)
    if focus not in teams:
        return clarify("Which Premier League club do you mean?")
    # A named club starts a new focus. An explicit pair overrides the old pair.
    opponent = ids[1] if len(ids) == 2 else None
    resolving = (
        prior.get("pending") == "form"
        and len(ids) == 1
        and ids[0] in pair
        and len(pair) == 2
    )
    if resolving:
        opponent = next(i for i in pair if i != focus)
    if not ids and len(pair) == 2:
        opponent = pair[1]
    games = matches["rows"]
    relevant = [
        m for m in games.values() if focus in (m["homeTeam"]["id"], m["awayTeam"]["id"])
    ]
    blocked = {c["matchId"] for c in conflicts}

    def side_ids(m):
        return [m["homeTeam"]["id"], m["awayTeam"]["id"]]

    def evidence(m):
        keys = [ref(matches, m["id"])]
        if m["id"] in links:
            keys.append(links[m["id"]])
        return keys

    def effective(m):
        return rows[links[m["id"]]] if m["id"] in links else fixture(m)

    current = games.get(prior.get("fixture")) if not ids or resolving else None
    if current and set(side_ids(current)) != set(pair):
        current = None
    if "next" in intent.operations:
        opponent = None
    if "next" in intent.operations or (
        opponent is None and "standings" in intent.operations
    ):
        candidates = [
            m
            for m in relevant
            if m["status"] in {"TIMED", "SCHEDULED"}
            and m["utcDate"] >= utc()
            and (opponent is None or opponent in side_ids(m))
        ]
        current = min(candidates, key=lambda m: m["utcDate"], default=None)
        if current:
            opponent = next(i for i in side_ids(current) if i != focus)
    context = dict(
        focus=focus,
        opponent=opponent,
        fixture=current["id"] if current else None,
        season=matches["season"]["id"],
        versions={
            k: v["version"] for k, v in feeds.items() if k in {"matches", "standings"}
        },
    )
    if not ids and opponent and "form" in intent.operations and not intent.both:
        context["pending"] = "form"
        choices = [
            dict(
                label=club_name(teams[i]),
                question=club_name(teams[i]),
            )
            for i in [focus, opponent]
        ]
        choices.append(dict(label="Both", question="Both"))
        return clarify("Whose recent form would you like?", context, choices)
    if "meeting" in intent.operations and not opponent:
        return clarify("Which two clubs’ last meeting should I look up?", context)
    wanted = {focus, opponent}
    if any(
        m["id"] in blocked for m in games.values() if wanted.intersection(side_ids(m))
    ):
        return dict(
            status="insufficient_evidence",
            text="Review overlapping fixture evidence first.",
            refs=[],
        )
    facts = []
    missing = []

    def add(label, value, refs, **data):
        facts.append(
            dict(label=label, value=value, refs=list(dict.fromkeys(refs)), data=data)
        )

    if current:
        add(
            "Fixture",
            f"{club_name(current['homeTeam'])} v {club_name(current['awayTeam'])} · {current['utcDate']}",
            evidence(current),
            home=club_name(current["homeTeam"]),
            away=club_name(current["awayTeam"]),
            kickoff=current["utcDate"],
        )
    elif "next" in intent.operations:
        missing.append("No upcoming fixture in the saved schedule.")
    if "standings" in intent.operations:
        table = feeds.get("standings")
        if not opponent:
            missing.append("The opponent is missing.")
        elif not table or table["season"]["id"] != matches["season"]["id"]:
            missing.append("Matching season standings are missing.")
        else:
            ranked = []
            for i in side_ids(current) if current else [focus, opponent]:
                r = table["rows"].get(i)
                if r is None:
                    missing.append(
                        "Missing standings row for " + club_name(teams[i]) + "."
                    )
                    continue
                key = ref(table, i)
                ranked.append((r, key))
                add(
                    club_name(teams[i]),
                    f"position {r['position']} ({r['points']} pts)",
                    [key],
                    team=i,
                    position=r["position"],
                    points=r["points"],
                )
            if len(ranked) == 2:
                (a, ka), (b, kb) = ranked
                places = abs(a["position"] - b["position"])
                points = abs(a["points"] - b["points"])
                add(
                    "Gap",
                    f"{places} place{'s' if places != 1 else ''} and {points} point{'s' if points != 1 else ''}",
                    [ka, kb],
                    places=places,
                    points=points,
                )
    if "form" in intent.operations:
        for i in dict.fromkeys(
            ids
            if len(ids) == 2
            else ([focus, opponent] if intent.both and opponent else [focus])
        ):
            finished = sorted(
                (
                    m
                    for m in games.values()
                    if i in side_ids(m) and m["status"] == "FINISHED"
                ),
                key=lambda m: m["utcDate"],
                reverse=True,
            )[:5]
            points = []
            keys = []
            for m in finished:
                r = effective(m)
                diff = r["ft_home"] - r["ft_away"]
                if m["awayTeam"]["id"] == i:
                    diff = -diff
                points.append(3 if diff > 0 else int(diff == 0))
                keys.extend(evidence(m))
            if points:
                n = sum(points)
                add(
                    club_name(teams[i]) + " form",
                    f"{n} point{'s' if n != 1 else ''} from {len(points)} finished matches ({' + '.join(map(str, points))})",
                    keys,
                    points=n,
                    available=len(points),
                    requested=5,
                )
                for m in finished:
                    add(m["utcDate"][:10], score(effective(m)), evidence(m))
            else:
                missing.append("No finished matches for " + club_name(teams[i]) + ".")
    if "meeting" in intent.operations:
        a, b = aliases(teams[focus]), aliases(teams[opponent])
        meetings = sorted(
            (
                (r["match_date"], key, r)
                for key, r in rows.items()
                if r.get("status", "FINISHED") == "FINISHED"
                and any(
                    r["home_team"].casefold() in h and r["away_team"].casefold() in v
                    for h, v in [(a, b), (b, a)]
                )
            ),
            reverse=True,
        )[: intent.meetings]
        for day, key, r in meetings:
            add("Meeting · " + day, score(r), [key])
        if len(meetings) < intent.meetings:
            missing.append(
                f"{len(meetings)} of {intent.meetings} requested meetings available."
            )
    refs = list(dict.fromkeys(k for fact in facts for k in fact["refs"]))
    summary = " · ".join(f["label"] + ": " + f["value"] for f in facts)
    if "meeting" in intent.operations and intent.meetings == 2:
        summary = f"{len(meetings)} stored meetings: " + summary
    stamps = ["fixtures checked " + matches["checked"]]
    if "standings" in intent.operations and feeds.get("standings"):
        stamps.append("standings checked " + feeds["standings"]["checked"])
    return dict(
        status="insufficient_evidence" if missing else "answered",
        text=" · ".join(filter(None, [summary, *missing, *stamps])),
        refs=refs,
        context=context,
        briefing=dict(
            operations=intent.operations, facts=facts, missing=missing, as_of=stamps
        ),
    )
