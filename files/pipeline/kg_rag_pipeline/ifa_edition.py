"""Scope offline IFA preview answers to the selected club and cited observation."""

from datetime import date, datetime
import re
import unicodedata

BEST_PLAYER = re.compile(
    r"^(?:who (?:is|was) (?:our |the )?(?:best|greatest) player(?: ever| of all time)?"
    r"|who (?:is )?(?:your|our) favou?rite player|מי השחקן (?:הכי טוב|הטוב ביותר)(?: בכל הזמנים)?|מי השחקן האהוב עליך)$"
)
NEXT_MATCH = re.compile(
    r"\bnext (?:league )?(?:match|game|fixture)\b|\bwho (?:do|will) we play next\b|"
    r"המשחק הבא|מתי משחקים שוב|נגד מי (?:אנחנו )?משחקים (?:הבא|בהמשך)"
)


HISTORY = {
    "identity": r"who are we|which (?:club|team) (?:do you support|is)|באיזה מועדון מדובר|איזה מועדון הוא|איזו קבוצה היא|מי אנחנו|לאיזו קבוצה",
    "founded": r"\bfound(?:ed|ing|ation)\b|(?:team|club|division) (?:was |were )?established|הוקמ|הוקם|הקמת|נוסד|ייסו[דס]",
    "ground": r"ground|stadium|where (?:do|does|did) .*?(?:play|host)|אצטדי[ו]?נ|אצטדיון|מגרש הבי|היכן אירח",
    "nickname": r"nicknames?|כינוי",
    "championship": r"(?:first|maiden|only)(?: ever)? (?:(?:israeli|palestine) )?(?:league )?(?:title|championship)|אליפות (?:(?:ה)?ליגה )?(?:ה)?(?:ראשונה|יחידה)|(?:זכייה|זכיתה|זכית[הם]) הראשונה|אליפויות הראשונות",
    "coach": r"coach(?:ed)?|who managed|אימן|אימון|מאמן",
    "title_manager": r"general manager|מנהל כללי",
    "title_date": r"exact date|what date|תאריך מדויק|באיזה תאריך",
    "title_scorers": r"league goals|how many goals|שערי ליגה|כמה שערים",
    "title_decider": r"who did .*?(?:defeat|beat)|which (?:team|club).*?(?:beat|defeat)|את מי ניצח",
    "cup": r"(?:state|first) cup|cup (?:double|final)|silverware|which trophy|what trophy|גביע המדינה|הגביע הראשון|באיזה תואר",
    "honours": r"how many .*?(?:championships|league titles)|(?:בכמה|כמה) אליפויות",
}
TABLE = r"\b(?:table|standings|league position|rank|points total)\b|טבל[הת]|דירוג|מקום בליגה|נקודות|מאזן.*(?:ניצחונ|תיקו|הפסד)"
RESULT = r"\b(?:scores?|scoreline|results?|full time|half time|scorers?|scored|goals?)\b|תוצא|מחצית|כבש|הבקיע"
OPPONENT = r"\b(?:opponent|who .*?(?:face|play))\b|יריב[הת]"
FIXTURE_VENUE = r"\b(?:where|venue)\b.*\b(?:game|match|fixture|scheduled)\b|(?:איפה|היכן|באיזה אצטדיון).*(?:משחק|נערך|התקיים)"
HALF = r"half time|halftime|מחצית"
REPEAT = {"in english", "say it in english", "in hebrew", "בעברית", "אפשר בעברית", "תגיד בעברית"}
MONTHS = (
    "january ינואר", "february פברואר", "march מרץ", "april אפריל",
    "may מאי", "june יוני", "july יולי", "august אוגוסט",
    "september ספטמבר", "october אוקטובר", "november נובמבר", "december דצמבר",
)


def normalize(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", plain))


def question_date(text):
    parts = re.search(r"(?<!\d)(20\d\d)[-־](\d\d?)[-־](\d\d?)(?!\d)", text)
    if parts:
        nums = list(map(int, parts.groups()))
    elif parts := re.search(r"(?<!\d)(\d\d?)/(\d\d?)/(20\d\d)(?!\d)", text):
        day, month, year = map(int, parts.groups())
        nums = [year, month, day]
    else:
        for number, variants in enumerate(MONTHS, start=1):
            en, he = variants.split()
            parts = re.search(rf"\b(\d{{1,2}})\s+(?:{en}|ב?{he})(?:\s+(20\d\d))?\b", text, re.I)
            if parts:
                day, year = parts.groups()
                nums = [int(year) if year else (2027 if number < 7 else 2026), number, int(day)]
                break
            parts = re.search(rf"\b{en}\s+(\d{{1,2}}),?\s+(20\d\d)\b", text, re.I)
            if parts:
                day, year = map(int, parts.groups())
                nums = [year, number, day]
                break
        else:
            return None
    try:
        return date(*nums).isoformat()
    except ValueError:
        return ""


def season_year(question):
    range_start = re.search(r"(?<!\d)((?:18|19|20)\d\d)\s*[-–—־/]\s*(\d{4}|\d\d)(?!\d)", question)
    return int(range_start[1]) if range_start else None


def teams_in(pack, q):
    return {
        team for team, names in pack["membership"].items()
        if any(f" {normalize(name)} " in f" {q} " for name in names)
    }


def reply(text, refs, focus=None):
    refs = list(dict.fromkeys(refs))
    return dict(
        response=text, facts=[dict(text=text, refs=refs)],
        discussion=dict(focus or {}, ifa_refs=refs), mood="neutral", opponent=None,
    )


def gap(he, prior):
    return reply(
        "יש פער ראייתי. הטענה לא מבוססת במקורות המאומתים עבור המועדון והתקופה המבוקשים."
        if he else "There is an evidence gap. The requested claim is not established by a verified source for that club and period.",
        [], prior,
    )


def scoreline(score):
    return "–".join(map(str, score))


def fixture_reply(fixture, lang, venue_requested=False):
    he = lang == "he"
    played = fixture["date"]
    clubs = " – ".join(fixture["names"][lang])
    score = scoreline(fixture["score"])
    text = f"{played} · {clubs} · {score}"
    if venue_requested:
        text += (
            f" · האצטדיון בלוח המשחקים הוא {fixture['venue'][lang]}."
            if he else f" · Scheduled venue is {fixture['venue'][lang]}."
        )
    if fixture["conflicts"]:
        header = scoreline(fixture["conflicts"]["header"])
        text += (
            f". לוח המשחקים ורשימת הכובשים תומכים בתוצאה הזו. בכותרת המשחק מופיע {header}."
            if he else
            f". The team schedule and named scorers support this score. The match header shows {header}."
        )
    return reply(text, fixture["refs"], {"ifa_focus": "result", "ifa_date": played})


def table_reply(club, lang):
    s = club["standing"]
    if lang == "he":
        text = (
            f"בטבלת מחזור {s['round']} שנצפתה ב־{s['checked']}, {club['he']} במקום {s['position']} "
            f"עם {s['points']} נקודות מוצגות אחרי {s['played']} משחקים. המאזן: "
            f"{s['won']} ניצחונות, {s['drawn']} תוצאות תיקו, {s['lost']} הפסדים ושערים "
            f"{s['goals_for']}–{s['goals_against']}."
        )
    else:
        text = (
            f"In the Round {s['round']} table observed on {s['checked']}, {club['name']} are "
            f"{s['position']} in the table with {s['points']} displayed points after {s['played']} games. "
            f"The record is {s['won']} wins, {s['drawn']} draws, {s['lost']} losses and "
            f"{s['goals_for']}–{s['goals_against']} goals."
        )
    refs = [s["ref"]]
    if s.get("round_ref"):
        refs.append(s["round_ref"])
    return reply(text, refs, {"ifa_focus": "table"})


def archived_reply(pack, club, topic, lang):
    m = pack["match"]
    he = lang == "he"
    clubs = {c["id"].rsplit("-", 1)[1]: c for c in pack["clubs"]}
    home, away = (clubs[m[k]]["he" if he else "name"] for k in ("home", "away"))
    when = m["kickoff"][:10]
    discussion = {"ifa_focus": topic, "ifa_date": when, "research_focus": f"{pack['code']}/match/{m['game']}"}
    if topic == "half":
        field = scoreline(m["half_score"])
        if not m["half_conflict"]:
            return reply(f"{home} – {away} · {field}", [m["half_ref"]], discussion)
        events = [e for e in m["events"] if e["ref"] in m["first_half_refs"]]
        timeline = scoreline([sum(e["side"] == side for e in events) for side in ("home", "away")])
        text = (
            f"יש סתירה. שדה תוצאת המחצית מציג {home} – {away} {field}, "
            f"ואילו השערים הרשומים במחצית מרמזים על {timeline}. אין הכרעה בין המקורות."
            if he else
            f"The half-time field and timeline disagree. The field shows {home} – {away} {field}. "
            f"The listed first-half goals imply {timeline}. The records leave the half-time score unresolved."
        )
        return reply(text, [m["half_ref"], *m["first_half_refs"]], discussion)
    if topic == "scorers":
        side = "home" if club["id"].endswith("-" + m["home"]) else "away"
        events = [e for e in m["events"] if e["side"] == side]
        scorers = ", ".join(f"{event[lang]} ({event['minute']}′)" for event in events)
        label = club["he" if he else "name"]
        return reply(f"{label} · {scorers}", [e["ref"] for e in events], discussion)
    refs = [m["score_ref"]]
    if m.get("date_ref"):
        refs.append(m["date_ref"])
    return reply(f"{when} · {home} – {away} · {scoreline(m['score'])}", refs, discussion)


def history_reply(club, topics, lang, correction=False, compared=()):
    answers = club["answers"]
    he = lang == "he"
    values = []
    refs = []
    for topic in topics:
        if lang in answers.get(topic, {}):
            text, evidence = answers[topic][lang]
            values.append(text)
            refs.extend(evidence)
    if not values:
        return None
    disputed_title = any(g["topic"] == "championship" for g in club["gaps"])
    if topics == ["championship"] and not disputed_title:
        name = club["he" if he else "name"]
        values = [f"האליפות הראשונה של {name} הייתה בעונת {values[0]}." if he
                  else f"{name} won their first league championship in {values[0]}."]
        for other in compared:
            if lang in other["answers"].get("championship", {}):
                year, evidence = other["answers"]["championship"][lang]
                other_name = other["he" if he else "name"]
                values.append(f"{other_name} זכתה לראשונה בעונת {year}." if he
                              else f"{other_name} won their first league championship in {year}.")
                refs.extend(evidence)
    text = " · ".join(values)
    if correction:
        text = ("לא. " if he else "No. ") + text
    return reply(text, refs, {
        "ifa_focus": topics[0], "research_focus": club["entity"] + (
            "/first-title" if topics[0].startswith(("championship", "title_", "coach")) else "/" + topics[0]
        ),
    })


def answer(pack, club, question, prior):
    """Return None for a legacy topic when the archived fixture is in scope."""
    q = normalize(question)
    he = bool(re.search("[א-ת]", question) or "in hebrew" in q)
    lang = "he" if he else "en"
    mentioned = teams_in(pack, q)
    other = mentioned - {club["id"]}
    when = question_date(question)
    season = season_year(question)
    prior_topic = prior.get("ifa_focus")
    title = bool(re.search(HISTORY["championship"], q))
    cup = bool(re.search(HISTORY["cup"], q))
    identifies = re.search(HISTORY["identity"], q) or re.search(
        r"club identified|does ifa team .* identify|^is ifa team|הקבוצה שמזוהה|^האם קבוצה", q,
    )
    team_id = re.search(r"\b(?:team(?: id)?|id|קבוצה|ב?מספר|מזהה)\s+(\d{3,})\b", q)
    if team_id and identifies:
        if not club["id"].endswith("-" + team_id[1]) or season not in (None, 2026):
            return gap(he, prior)
        season_id = re.search(r"\b(?:season|עונה)\s+(\d+)\b", q)
        if season_id and season_id[1] not in ("28", "2026"):
            return gap(he, prior)
        name = club["he" if he else "name"]
        text = (
            f"בעונה 28 של ההתאחדות, מזהה קבוצה {team_id[1]} שייך ל{name}."
            if he else f"IFA team {team_id[1]} in season 28 is {name}."
        )
        if other:
            text = ("לא. " if he else "No. ") + text
        refs = club["answers"]["identity"][lang][1]
        team_records = club["fixtures"][0]["refs"][:2] if club["fixtures"] else []
        if club.get("identity_ref"):
            refs = [*refs, club["identity_ref"]]
        return reply(text, [*refs, *team_records], {"ifa_focus": "identity"})
    is_repeat = q in REPEAT or bool(re.search(r"say that in english|תגיד.*בעברית|אפשר.*בעברית", q))
    if prior.get("ifa_refs") and re.fullmatch(
        r"(?:what|which) (?:is the |were the )?(?:source|sources|citation)(?: supports? (?:it|that|this))?|מה המקור(?: לכך)?",
        q,
    ):
        text = "אפשר לפתוח את המקורות לתשובה הקודמת." if he else "Open the sources for the previous answer."
        return reply(text, prior["ifa_refs"], prior)
    if is_repeat and prior_topic:
        when = prior.get("ifa_date")

    if NEXT_MATCH.search(q) or is_repeat and prior_topic == "next":
        fixture = club.get("next_fixture")
        if (not fixture or season not in (None, pack["season"])
                or datetime.fromisoformat(fixture["kickoff"]) <= datetime.now().astimezone()
                or other and (not re.search(r"\bagainst\b|\bvs\b|מול|נגד", q)
                              or other - teams_in(pack, normalize(fixture["opponent"]["en"])))
                or when is not None and when != fixture["date"]):
            text = "אין לי משחק קרוב מאומת בלוח השמור." if he else "The saved schedule has no verified upcoming fixture."
            return reply(text, [], prior)
        kickoff = datetime.fromisoformat(fixture["kickoff"])
        teams = " – ".join(fixture["names"][lang])
        venue = fixture["venue"][lang]
        text = (
            f"לפי לוח ההתאחדות השמור, המשחק הבא הוא {teams} ב־{kickoff:%d/%m/%Y} בשעה {kickoff:%H:%M} שעון ישראל. מגרש: {venue}."
            if he else f"The saved IFA schedule lists {teams} on {kickoff:%d %B %Y} at {kickoff:%H:%M} Israel time at {venue}."
        )
        return reply(text, fixture["refs"], {"ifa_focus": "next", "ifa_date": fixture["date"]})
    if BEST_PLAYER.fullmatch(q) and not other:
        return history_reply(club, ["favorite_player"], lang)

    snapshot_stats = "snapshot" in q and bool(re.search(r"position|points|played|wins?|won|games", q))
    round_stats = bool(re.search(r"(?:round|מחזור)\s+\d+", q) and re.search(r"goals for|goals against", q))
    if re.search(TABLE, q) or snapshot_stats or round_stats or is_repeat and prior_topic == "table":
        standing = club["standing"]
        round_number = re.search(r"(?:round|מחזור)\s+(\d+)", q)
        games = re.search(r"(?:after|אחרי|לאחר)\s+(\d+)\s+(?:games|matches|משחקים)", q)
        if (other or when is not None and when != standing["checked"] or season not in (None, 2026)
                or round_number and int(round_number[1]) != standing["round"]
                or games and int(games[1]) != standing["played"]):
            return gap(he, prior)
        return table_reply(club, lang)

    historical_goals = bool(re.search(HISTORY["title_scorers"], q) and title)
    venue = bool(re.search(FIXTURE_VENUE, q))
    if (not (title or cup) and (re.search(RESULT, q) or when and (venue or re.search(OPPONENT, q)))
            or is_repeat and prior_topic in {"result", "half", "scorers"}):
        match = pack["match"]
        archived = {f"ifa-28-{match[k]}" for k in ("home", "away")}
        archived_date = match["kickoff"][:10]
        use_archive = club["id"] in archived and other <= archived and (
            when == archived_date or when is None and (
                prior.get("ifa_date") == archived_date
                or not re.search(r"\b(?:last|latest|recent)\b|אחרונ", q)
            )
        )
        if season not in (None, 2026):
            return gap(he, prior)
        half = re.search(HALF, q) or is_repeat and prior_topic == "half"
        scorers = re.search(r"who scored|מי (?:כבש|הבקיע)|scorers", q) or is_repeat and prior_topic == "scorers"
        legacy = re.search(r"equalizer|equaliser|bench|שוויון|מחליפ", q)
        if use_archive and (not legacy or when is None):
            if legacy:
                return None
            return archived_reply(pack, club, "half" if half else "scorers" if scorers else "result", lang)
        for fixture in club["fixtures"]:
            if fixture["score"] is not None and (when is None or when == fixture["date"]):
                fixture_teams = teams_in(pack, normalize(" ".join(fixture["names"]["en"])))
                if other <= fixture_teams and not (half or scorers or legacy):
                    if venue and lang not in fixture.get("venue", {}):
                        return gap(he, prior)
                    return fixture_reply(fixture, lang, venue)
        return gap(he, prior)

    correction = title and bool(re.search(r"^(?:was|did|is|האם)\b", q))
    city = normalize(club["he" if he else "name"]).split()[-1]
    comparison = correction and (
        club["id"] in mentioned or (
            len(re.findall(HISTORY["championship"], q)) > 1 and f" {city} " in f" {q} "
            and all(city not in normalize(name).split() for team in other for name in pack["membership"][team])
        )
    )
    if other and not comparison:
        return gap(he, prior)
    disputed = f"championship/{season}"
    if disputed in club["answers"] and re.search(r"championship|league title|אליפות", q):
        return history_reply(club, [disputed], lang) or gap(he, prior)
    topics = []
    coach = re.search(HISTORY["coach"], q)
    ground = re.search(HISTORY["ground"], q)
    title_context = title or prior_topic == "championship" or (
        season and str(season) in club["answers"].get("championship", {}).get("en", [""])[0]
    )
    if coach and title_context:
        topics.append("coach")
    if ground:
        topics.append("title_ground" if title_context and not re.search(r"listed|רשום|הרשום", q) else "ground")
    for topic in ("identity", "founded", "nickname"):
        if re.search(HISTORY[topic], q):
            topics.append(topic)
    if cup and "cup" in club["answers"]:
        topics.append("cup")
    if re.search(HISTORY["honours"], q):
        topics.append("honours")
    if title_context:
        for topic in ("title_date", "title_manager", "title_scorers", "title_decider"):
            if (topic == "title_scorers" and historical_goals) or re.search(HISTORY[topic], q):
                topics.append(topic)
    if title and topics in ([], ["cup"]):
        topics.insert(0, "championship")
    if is_repeat and prior_topic in club["answers"]:
        topics.append(prior_topic)
    if not topics:
        return None
    # Distinguish a proposed first-title season from a request for details in another season.
    first = club["answers"].get("championship", {}).get("en", [""])[0]
    title_topics = any(t in ("coach", "championship") or t.startswith("title_") for t in topics)
    if season is not None and title_topics and not correction and str(season) not in first:
        return gap(he, prior)
    if "cup" in topics:
        years = club.get("history_years", {}).get("cup", [])
        explicit = re.search(r"\b(?:18|19|20)\d{2}\b", question)
        if explicit and int(explicit[0]) not in years:
            return gap(he, prior)
    compared = []
    if correction:
        compared = [
            c for c in pack["clubs"] if c["id"] != club["id"] and (
                c["id"] in other or season is not None
                and str(season) in c["answers"].get("championship", {}).get("en", [""])[0]
                and any(f" {word} " in f" {q} " for word in normalize(c["he" if he else "name"]).split()[1:])
            )
        ]
    negative = correction and bool(season is not None and str(season) not in first or other)
    answer = history_reply(club, topics, lang, negative, compared)
    if answer and season is not None and topics == ["coach"]:
        text = (f"בעונת {first} המאמן היה " if he else f"In {first}, the coach was ") + answer["response"] + "."
        return reply(text, answer["facts"][0]["refs"], answer["discussion"])
    return answer or gap(he, prior)
