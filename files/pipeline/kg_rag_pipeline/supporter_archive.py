"""Resolve dated supporter questions against the project's materialized match rows."""

import calendar
import re
from .football import _time_constraints

SOCIAL = re.compile(
    r"^(?:a point away[.?!, ]*)?(?:would you take (?:it|that|a point|the point|the draw).*|how (?:does that sit|do you feel about that).*|frustrating[, ]*eh|what do you reckon|good name.*|why do you like that nickname)[?!. ]*$",
    re.I,
)


def answer(club, question, rows, prior):
    q = question.lower()
    matches = {
        k: r
        for k, r in rows.items()
        if club in (r.get("home_team"), r.get("away_team"))
        and r.get("division") == "E0"
    }
    if not matches:
        return None
    opponents = {
        r[side]
        for r in matches.values()
        for side in ("home_team", "away_team")
        if r[side] != club
    }
    named = [n for n in opponents if re.search(r"\b" + re.escape(n.lower()) + r"\b", q)]
    old = prior.get("archive", {})
    opponent = named[0] if len(named) == 1 else old.get("opponent")
    if not opponent or len(named) > 1:
        return None
    month = next(
        (str(i).zfill(2) for i in range(1, 13) if calendar.month_name[i].lower() in q),
        None,
    )
    pair = {
        k: r for k, r in matches.items() if opponent in (r["home_team"], r["away_team"])
    }
    relevant = re.search(
        r"\b(shot|corner|score|scored|win|won|beat|draw|result|game|half|return|against|minute|target|lost|point|lead)\w*\b",
        q,
    )
    if (
        not relevant
        and not month
        and q.strip(" ?.").lower() not in ("and them", "and us", "and at full time")
    ):
        return None
    if (
        not month
        and not old
        and not re.search(r"archive|in march|in november|did we win", q)
    ):
        return None
    pair, _, _ = _time_constraints(pair, q)
    if "at home" in q or "home game" in q or "came to us" in q:
        pair = {k: r for k, r in pair.items() if r["home_team"] == club}
    if "away" in q:
        pair = {k: r for k, r in pair.items() if r["away_team"] == club}
    if not month and not named and old.get("ref") in pair:
        pair = {old["ref"]: pair[old["ref"]]}
    state = dict(opponent=opponent)
    refs = []
    if len(pair) != 1:
        text = (
            "Which fixture do you mean? Give me the date or month."
            if pair
            else "I can't find that fixture in our saved results."
        )
    else:
        ref, r = next(iter(pair.items()))
        refs = [ref]
        state.update(ref=ref)
        field = next(
            (
                f
                for pattern, f in [
                    (r"on target", "target"),
                    (r"shots?|outshoot", "shots"),
                    (r"corners?", "corners"),
                ]
                if re.search(pattern, q)
            ),
            None,
        )
        if q.strip(" ?.").lower() in ("and them", "and us"):
            field = old.get("field")
        if field:
            state["field"] = field
            text = (
                f"{r['home_team']} had {r['home_'+field]} {field} and {r['away_team']} had {r['away_'+field]}."
                if r.get("home_" + field) is not None
                and r.get("away_" + field) is not None
                else "The saved row doesn't include that statistic."
            )
        elif re.search(r"who (?:scored|got)|scorer|minute|late on", q):
            text = (
                "The saved match record gives the score, but no scorers or goal times."
            )
        else:
            prefix = "ht" if re.search(r"half[ -]?time", q) else "ft"
            text = f"{r['match_date']} · {r['home_team']} {r[prefix+'_home']}–{r[prefix+'_away']} {r['away_team']} ({'half-time' if prefix=='ht' else 'full time'})."
    return dict(
        response=text,
        facts=[dict(text=text, refs=refs)],
        opponent=opponent,
        mood="neutral",
        discussion=dict(archive=state),
    )
