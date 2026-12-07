"""Resolve historical fixtures by verified club identity and reopened SQLite row."""

from datetime import date
from functools import lru_cache
import gzip
from hashlib import sha256
import json
import re

from . import bilingual_intents, supporter_history
from .bilingual_archive import AGGREGATE_MARGIN, AGGREGATE_SCOPE, words


@lru_cache(maxsize=4)
def load(path, stamp):
    return json.loads(gzip.decompress(path.read_bytes()))


@lru_cache(maxsize=12)
def league_index(path, stamp, code):
    ledger = load(path, stamp)[code]
    names, teams, by_club = {}, {}, {}
    for row in ledger["matches"]:
        for idx, side in enumerate(("home", "away")):
            local_id = row[side + "_local_id"]
            names.setdefault(" ".join(words(row[side])), set()).add(local_id)
            provider_id = row["provider_ids"][idx]
            if provider_id is not None:
                teams.setdefault(provider_id, set()).add(local_id)
                by_club.setdefault(provider_id, []).append(row)
    return ledger, names, teams, by_club


SCORE = r"score\w*|result\w*|match\w*|played|play|beat|win|won|lost|draw|full time|against|versus|vs|risultat\w*|partit\w*|punteggi\w*|contro|vinse|marcador|enfrent\w*|partid\w*|contra|empate|uitslag|eindstand|wedstrijd\w*|duel|tegen|versloeg|won|verloor|gelijkspel"
HOME = r"at home|home (?:game|fixture|match|result|leg)|(?:our|the) home|in casa|casaling\w*|en casa|como local|thuis\w*"
AWAY = r"away|trasferta|fuori casa|visitante|fuera de casa|uitwedstrijd|op bezoek|buitenshuis"
SCORER = r"who (?:scored|netted)|goalscorers?|marcator\w*|chi segn\w*|quien(?:es)? (?:marc\w*|anot\w*)|goleador\w*|wie scoorde|doelpuntenmakers?"
GAP = {
    "en": "The saved league results contain no matching fixture",
    "it": "Nei risultati di campionato conservati non trovo una partita corrispondente",
    "es": "Los resultados de liga guardados no contienen un partido que coincida",
    "nl": "De opgeslagen competitiegegevens bevatten geen passende wedstrijd",
}
NARROW = {
    "en": "Which opponent, date or home/away leg do you mean?",
    "it": "Di quale avversario, data o partita in casa o in trasferta parli?",
    "es": "¿A qué rival, fecha o partido de ida o vuelta te refieres?",
    "nl": "Welke tegenstander, datum of thuis- of uitwedstrijd bedoel je?",
}
NO_SCORERS = {
    "en": "The match row records the final score. It doesn't identify the scorers.",
    "it": "La scheda riporta il risultato finale, senza indicare i marcatori.",
    "es": "La ficha registra el marcador final, sin identificar a los goleadores.",
    "nl": "De wedstrijdregistratie geeft de eindstand, zonder doelpuntenmakers.",
}
MATCH_MARGIN = {
    "en": ("The margin was {n} goal.", "The margin was {n} goals."),
    "it": ("Lo scarto fu di {n} gol.", "Lo scarto fu di {n} gol."),
    "es": ("La diferencia fue de {n} gol.", "La diferencia fue de {n} goles."),
    "nl": ("Het verschil was {n} doelpunt.", "Het verschil was {n} doelpunten."),
}
NUMERIC_DAY = re.compile(r"(?<![\d/.-])(\d{1,2})([./-])(\d{1,2})\2((?:19|20)\d{2})(?!\d|[./-]\d)")


def single_fixture_margin(question):
    if bilingual_intents.mentions(
        question, rf"{AGGREGATE_SCOPE}|two legged|tweeluik|both (?:matches|games|legs)|(?:beide|twee) (?:wedstrijden|duels)"
    ):
        return False
    return bool(AGGREGATE_MARGIN.search(question) or bilingual_intents.mentions(
        question, r"doelmarge|met (?:welk|hoeveel) verschil|met hoeveel goals|hoeveel doelpunten verschil|hoe (?:groot|veel) was het verschil"
    ))


def source(ledger, title, data, locator):
    source = dict(
        publisher="Local football-datasets SQLite archive",
        title=title,
        section=ledger["league"],
        revision=ledger["database_sha256"],
        url=f"urn:sha256:{ledger['database_sha256']}#{locator}",
        checked=ledger.get("captured_utc"),
        language="mul",
        attribution="User-supplied historical match database",
        passage=json.dumps(data, ensure_ascii=False, sort_keys=True),
    )
    ref = (
        "history-eu-"
        + sha256(
            json.dumps(
                source, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
    )
    supporter_history.EVIDENCE[ref] = dict(ref=ref, source=source)
    return ref


def query(pilot, question, lang):
    binding = pilot.get("results")
    if not binding:
        return None
    code, group, club = pilot["member"]
    date_text = question
    for team in group["clubs"]:
        for name in (team["name"], team["short"]):
            if re.search(r"\b(?:18|19|20)\d\d\b", name):
                date_text = re.sub(re.escape(name), "", date_text, flags=re.I)
    year_match = re.search(
        r"\b((?:19|20)\d\d)(?:\s*[/–—-]\s*(\d{4}|\d{2})(?![\d-]))?\b", date_text
    )
    q = " ".join(words(question))
    wants_margin = single_fixture_margin(q)
    non_league = bilingual_intents.mentions(
        q,
        r"play offs?|playoffs?|play outs?|postseason|spareggi\w*|cup|coppa|copa|beker|champions|uefa|europa league|european|nacompetitie",
    )
    if not year_match or non_league or not (wants_margin or bilingual_intents.mentions(q, SCORE)):
        return None
    year = int(year_match[1])
    if not 2008 <= year <= 2016:
        return None
    ledger, historical_names, identities, by_club = league_index(*binding, code)
    own_id = str(club["id"])
    rows = by_club.get(own_id, [])
    day = bilingual_intents.observation_day(question)
    invalid_date = False
    if wants_margin and not day:
        numeric_days = list(NUMERIC_DAY.finditer(date_text))
        if numeric_days:
            first, second, numeric_year = (int(numeric_days[0][i]) for i in (1, 3, 4))
            try:
                # Day-first dates are standard in the three local-language archives.
                # English numeric dates need the month spelled out when both orders fit.
                if len(numeric_days) != 1 or lang == "en" and first <= 12 and second <= 12:
                    invalid_date = True
                else:
                    month, day_of_month = (first, second) if lang == "en" and second > 12 else (second, first)
                    day = date(numeric_year, month, day_of_month)
            except ValueError:
                invalid_date = True
    season = None
    if year_match[2] and not day:
        end = int(year_match[2])
        if end < 100:
            end += 100 * (year // 100)
        season = f"{year}/{end}"
    when = str(day) if day else season or str(year)
    period = [
        row
        for row in rows
        if (
            row["date"] == str(day)
            if day
            else row["season"] == season if season else row["date"][:4] == str(year)
        )
    ]
    # A name may come from the historical Team table or from its verified modern provider ID.
    alias_ids = {name: set(ids) for name, ids in historical_names.items()}
    for team in group["clubs"]:
        targets = identities.get(str(team["id"]), ())
        if targets:
            for alias in (team["short"], team["name"], team["initials"]):
                alias_ids.setdefault(" ".join(words(alias)), set()).update(targets)
    own_ids = identities.get(own_id, set())
    named = set()
    for name, ids in alias_ids.items():
        if len(name) >= 2 and f" {name} " in f" {q} ":
            named.update(ids - own_ids)
    if not (
        named
        or day
        or bilingual_intents.mentions(
            q,
            r"scores?|scoreline|result\w*|risultat\w*|punteggi\w*|marcador|uitslag|eindstand",
        )
    ):
        return None
    selected = [] if invalid_date else period
    if named:
        selected = [
            r for r in selected if named & {r["home_local_id"], r["away_local_id"]}
        ]
    if bilingual_intents.mentions(q, HOME):
        selected = [r for r in selected if r["provider_ids"][0] == own_id]
    elif bilingual_intents.mentions(q, AWAY):
        selected = [r for r in selected if r["provider_ids"][1] == own_id]
    significance = []
    if wants_margin and len(named) == 1 and len(selected) > 1:
        from .supporter_match_story import decisive_fixture

        decisive = decisive_fixture(pilot, q, selected)
        if decisive:
            row, significance = decisive
            selected = [row]
    scope = dict(
        competition=ledger["league"],
        season=when,
        club=club["name"],
        provider_id=own_id,
        first_season=ledger["matches"][0]["season"],
        last_season=ledger["matches"][-1]["season"],
        selected_rows=len(selected),
        verified_local_club_ids=sorted(own_ids),
    )
    if not selected or (not named and not day) or len(selected) > 4 or (wants_margin and len(selected) != 1):
        scope_ref = source(
            ledger,
            f"{club['name']} · {when}",
            scope,
            f"league={code}&club={own_id}&period={when}",
        )
        message = (
            (GAP[lang] + f" · {club['name']} ({when}).")
            if not selected
            else NARROW[lang]
        )
        return [dict(text=message, refs=[scope_ref])]
    facts = []
    for row in selected:
        title = f"{row['date']} · {row['home']} {row['home_goals']}–{row['away_goals']} {row['away']}"
        ref = source(ledger, title, row, f"match_api_id={row['match_api_id']}")
        facts.append(dict(text=title + f" ({row['season']}).", refs=[ref, *significance]))
    if bilingual_intents.mentions(q, SCORER):
        facts.append(
            dict(text=NO_SCORERS[lang], refs=[fact["refs"][0] for fact in facts])
        )
    if wants_margin:
        (row,) = selected
        margin = abs(row["home_goals"] - row["away_goals"])
        facts.append(dict(text=MATCH_MARGIN[lang][margin != 1].format(n=margin), refs=facts[0]["refs"]))
    return facts
