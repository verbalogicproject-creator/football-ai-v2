"""Football v1: exact match operations and evidence-backed graph declarations."""

import csv
from datetime import date, datetime
import io
import re
import sqlite3
from contextlib import closing
from .declare import declare

FIELDS = ["match_date", "home_team", "away_team", "ft_home", "ft_away", "source"]


def fixtures(pack):
    with closing(
        sqlite3.connect((pack / "v1.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.row_factory = sqlite3.Row
        return {
            str(r["id"]): dict(r) for r in db.execute("select * from match_history")
        }


def score(row):
    if row.get("status") and row.get("ft_home") is None:
        return f"{row['home_team']} v {row['away_team']} ({row['status']})"
    return f"{row['home_team']} {row['ft_home']}–{row['ft_away']} {row['away_team']}"


def graph(rows):
    nodes, edges = {}, []
    for key, r in rows.items():
        match = "match:" + key
        nodes[match] = r["match_date"] + " · " + score(r)
        for field in ("home_team", "away_team"):
            club = "club:" + r[field]
            nodes[club] = r[field]
            for src, dst, label in [(club, match, "played_in"), (match, club, field)]:
                edges.append(
                    dict(source=src, target=dst, relation=label, ref=key, field=field)
                )
    declare(nodes, edges)
    return dict(nodes=nodes, edges=edges)


MONTH = r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
DATE = re.compile(
    rf"\b(?:(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})|(?:(?P<month>{MONTH})\.? (?P<day>\d{{1,2}})|(?P<day_first>\d{{1,2}}) (?P<month_last>{MONTH})\.?)(?:,? (?P<year>\d{{4}}))?)\b"
)
YEAR_RANGE = re.compile(r"\b((?:19|20)\d{2})\s*(?:[–—/-]|to|through)\s*(\d{4}|\d{2})\b")
# Unconsumed words can be clubs, competitions or constraints. Never drop them
# to obtain an apparently matching row.
QUERY_WORDS = set(
    """a an and across against aggregate all are as at away beat between
both by can club clubs combined did do draw end ended final fixture fixtures for from
full fulltime game games goal goals goalscorer home host hosted how in is it league
legs many match matches meeting meetings more of on only outcome played please
recorded result results s score scored scorer season show stored team teams tell
the their these this tie time to total two using v versus vs was were what when
which who whom win winner winning won you me had did get finish finished""".split()
)


def _time_constraints(matches, remaining):
    for part in DATE.finditer(remaining):
        if part["iso"]:
            matches = {
                k: r for k, r in matches.items() if r["match_date"] == part["iso"]
            }
        else:
            month = datetime.strptime(
                (part["month"] or part["month_last"])[:3], "%b"
            ).month
            day = int(part["day"] or part["day_first"])
            matches = {
                k: r
                for k, r in matches.items()
                if r["match_date"].endswith(f"-{month:02}-{day:02}")
                and (not part["year"] or r["match_date"][:4] == part["year"])
            }
    remaining = DATE.sub(" ", remaining)
    # A month alone can narrow the archive, including a scorer follow-up.
    for part in re.finditer(rf"\b({MONTH})\b", remaining):
        month = datetime.strptime(part[0][:3], "%b").month
        matches = {k: r for k, r in matches.items()
                   if r["match_date"][5:7] == f"{month:02}"}
    remaining = re.sub(rf"\b({MONTH})\b", " ", remaining)
    period = YEAR_RANGE.search(remaining)
    broad_range = False
    if period:
        start = int(period[1])
        end = (
            int(period[2])
            if len(period[2]) == 4
            else start // 100 * 100 + int(period[2])
        )
        season = end == start + 1 and not re.search(r"through| to ", period[0])
        broad_range = not season
        lower = f"{start}-07-01" if season else f"{start}-01-01"
        upper = f"{end}-06-30" if season else f"{end}-12-31"
        matches = {
            k: r for k, r in matches.items() if lower <= r["match_date"] <= upper
        }
        remaining = remaining.replace(period[0], " ", 1)
    year_pattern = r"\b(?:19|20)\d{2}\b"
    for year in re.findall(year_pattern, remaining):
        matches = {k: r for k, r in matches.items() if r["match_date"][:4] == year}
    remaining = re.sub(year_pattern, " ", remaining)
    return matches, remaining, broad_range


def answer(rows, question, selected=None):
    q = " ".join(question.casefold().split())
    remaining = q

    def missing(text):
        return dict(status="insufficient_evidence", text=text, refs=[])

    clubs = {r[k].casefold() for r in rows.values() for k in ("home_team", "away_team")}
    named = set()
    host = None
    for club in sorted(clubs, key=len, reverse=True):
        pattern = r"(?<!\w)" + re.escape(club) + r"(?!\w)"
        if re.search(pattern, remaining):
            named.add(club)
            remaining = re.sub(pattern, " ", remaining)
            if re.search(pattern + r"\s+hosted\b(?! by)", q) or re.search(
                r"hosted by\s+" + pattern, q
            ):
                host = club
    matches = {
        k: r
        for k, r in rows.items()
        if named
        and named <= {r["home_team"].casefold(), r["away_team"].casefold()}
        and (not host or r["home_team"].casefold() == host)
    }
    if "premier league" in remaining:
        matches = {k: r for k, r in matches.items() if r.get("division") == "E0"}
        remaining = remaining.replace("premier league", " ")
    matches, remaining, broad_range = _time_constraints(matches, remaining)
    unknown = [
        word for word in re.findall(r"\w+", remaining) if word not in QUERY_WORDS
    ]
    if re.search(
        r"\b(predic\w*|will|odds|assist\w*|minutes?|half.?time|half|penalt\w*|corners?|shots?|attendance|possession)\b",
        q,
    ):
        return missing(
            "This query is outside the supported full-time score operations.",
        )
    if unknown:
        return missing(
            "No matching fixture for this part of the question: "
            + " ".join(unknown)
            + ". Try a club, fixture date, and full-time score."
        )
    if selected:
        matches = {k: r for k, r in matches.items() if k == selected}

    def result(status, text):
        return dict(status=status, text=text, refs=list(matches))

    if not matches:
        return result(
            "insufficient_evidence",
            "No matching fixture in this project. Include a club and fixture date.",
        )
    if broad_range and "stored fixtures" not in q:
        return dict(
            status="clarification_needed",
            text=f"This project has {len(matches)} matching fixtures in that period. Use only the stored fixtures?",
            refs=[],
            followup=question.rstrip(" ?") + " using only the stored fixtures?",
        )
    total = broad_range or any(
        w in q for w in ("aggregate", "in total", "across", "combined")
    )
    if len(matches) > 1 and not total:
        return result("clarification_needed", "Which fixture do you mean?")
    if re.search(r"who scored(?! more)|goal ?scorer|scoring player", q):
        description = "These rows record the final score."
        if len(matches) == 1:
            row = next(iter(matches.values()))
            description = f"{row['match_date']} · {score(row)}. The source records the final score."
        return result("insufficient_evidence", description + " Scorer events are missing.")
    if not re.search(r"score|result|won|win|goals|aggregate|beat|draw|outcome", q):
        return result(
            "insufficient_evidence",
            "This pack supports fixture scores and aggregate goals. The requested evidence is unavailable.",
        )
    if total:
        totals = {}
        for r in matches.values():
            for team, field in [("home_team", "ft_home"), ("away_team", "ft_away")]:
                club = r[team]
                totals[club] = totals.get(club, 0) + r[field]
        return result(
            "answered",
            f"Across {len(matches)} stored fixture{'s' if len(matches) != 1 else ''}: "
            + ", ".join(
                f"{c} {n}" for c, n in sorted(totals.items(), key=lambda t: -t[1])
            )
            + ".",
        )
    return result("answered", score(next(iter(matches.values()))))


def parse_csv(text, existing):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    if reader.fieldnames != FIELDS:
        raise ValueError("Use the column headers in the CSV template.")
    seen = {
        (r["match_date"], r["home_team"].casefold(), r["away_team"].casefold())
        for r in existing.values()
    }
    records = []
    for raw in reader:
        try:
            if None in raw or any(not v or not v.strip() for v in raw.values()):
                raise ValueError("Missing or extra cell")
            row = {k: v.strip() for k, v in raw.items()}
            d = date.fromisoformat(row["match_date"])
            if d.isoformat() != row["match_date"]:
                raise ValueError("Use YYYY-MM-DD")
            for k in ("ft_home", "ft_away"):
                if not row[k].isascii() or not row[k].isdigit():
                    raise ValueError(f"{k} requires a whole nonnegative score")
                row[k] = int(row[k])
            key = (
                d.isoformat(),
                row["home_team"].casefold(),
                row["away_team"].casefold(),
            )
            if key[1] == key[2] or key in seen:
                raise ValueError("Repeated club or duplicate fixture")
            seen.add(key)
            records.append(dict(row=row, original=raw, line=reader.line_num))
        except ValueError as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    if not records:
        raise ValueError("CSV contains no matches")
    return records
