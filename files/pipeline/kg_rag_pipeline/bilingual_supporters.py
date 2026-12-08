"""Read bilingual story editions and answer from their pinned passages and match feeds."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import unicodedata

from . import (
    bilingual_archive,
    bilingual_evidence,
    bilingual_hybrid,
    bilingual_identity,
    bilingual_open,
    bilingual_results,
    bilingual_intents,
    football_data,
    matchday,
    supporter_history,
)

PACKS = Path(__file__).parent / "packs/football"
LANGUAGES = {"SA": "it", "PD": "es", "DED": "nl"}
COPY = {
    "en": {
        "follow": [
            "Tell me more",
            "What happened next?",
            "Why did that matter?",
            "What made it special?",
        ],
        "ground": ["Where do we play at home?", "What's our home ground?"],
        "identity": ["Which club do you support?", "Who are we?"],
        "repeat": ["In English", "Can you say that in English?"],
        "mood": [
            "How are you feeling?",
            "What's the mood?",
            "How do you feel today?",
            "How is our form?",
        ],
        "last": ["What was our last result?", "Who won our last match?"],
        "table": ["Where are we in the table?", "What are the table stakes?"],
        "news": [
            "What is the latest club news?",
            "Who is unavailable?",
            "Any club news?",
        ],
        "next": ["When is our next match?", "Who do we play next?"],
        "next_label": "Next match",
        "no_next": "I don't have a confirmed upcoming fixture.",
        "pleased": "I'm encouraged by what I've seen.",
        "disappointed": "I'm worried about where we're heading.",
        "neutral": "I've got mixed feelings.",
        "gap": "I need another verified passage for that detail.",
        "no_news": "I don’t have a current confirmed bulletin for that.",
        "last_label": "Last result",
        "form": "Last {n} league games: {w} wins, {d} draws, {l} losses.",
        "table_label": "We're in position {position} with {points} points.",
        "gap_points": "The gap to {name} is {gap} points.",
        "no_result": "I don't have a confirmed result.",
    },
    "it": {
        "follow": [
            "Dimmi di più",
            "Perché è stato importante?",
            "Cosa è successo dopo?",
            "Raccontami di più",
        ],
        "ground": ["Dove giochiamo in casa?", "Qual è il nostro stadio?"],
        "identity": ["Per quale squadra tifi?", "Chi siamo?"],
        "repeat": ["In italiano", "Puoi dirlo in italiano?"],
        "mood": [
            "Come ti senti?",
            "Che umore c’è?",
            "Come stiamo andando?",
            "Come ti senti oggi?",
        ],
        "last": ["Qual è stato l’ultimo risultato?", "Come è finita l’ultima partita?"],
        "table": ["Dove siamo in classifica?", "Qual è la situazione in classifica?"],
        "news": ["Quali sono le ultime notizie?", "Chi è indisponibile?"],
        "next": [
            "Quando giochiamo la prossima partita?",
            "Chi affrontiamo nella prossima partita?",
        ],
        "next_label": "Prossima partita",
        "no_next": "Non ho una prossima partita confermata.",
        "pleased": "Quello che vedo mi dà fiducia.",
        "disappointed": "La situazione mi preoccupa.",
        "neutral": "Ho sentimenti contrastanti.",
        "gap": "Mi serve un’altra fonte verificata per questo dettaglio.",
        "no_news": "Non ho un comunicato aggiornato che lo confermi.",
        "last_label": "Ultimo risultato",
        "form": "Ultime {n} partite di campionato: {w} vittorie, {d} pareggi, {l} sconfitte.",
        "table_label": "Siamo al posto numero {position} con {points} punti.",
        "gap_points": "La distanza da {name} è di {gap} punti.",
        "no_result": "Non ho un risultato confermato.",
    },
    "es": {
        "follow": [
            "Cuéntame más",
            "¿Por qué fue importante?",
            "¿Qué pasó después?",
            "Dime más",
        ],
        "ground": ["¿Dónde jugamos en casa?", "¿Cuál es nuestro estadio?"],
        "identity": ["¿De qué club eres?", "¿Quiénes somos?"],
        "repeat": ["En español", "¿Puedes decirlo en español?"],
        "mood": [
            "¿Cómo te sientes?",
            "¿Cómo está el ánimo?",
            "¿Cómo vamos?",
            "¿Cómo te sientes hoy?",
        ],
        "last": ["¿Cuál fue el último resultado?", "¿Cómo quedó el último partido?"],
        "table": ["¿Dónde estamos en la tabla?", "¿Cómo vamos en la clasificación?"],
        "news": ["¿Qué noticias hay del club?", "¿Qué bajas tenemos?"],
        "next": ["¿Cuándo es el próximo partido?", "¿Contra quién jugamos después?"],
        "next_label": "Próximo partido",
        "no_next": "No tengo un próximo partido confirmado.",
        "pleased": "Lo que veo me da confianza.",
        "disappointed": "Me preocupa cómo van las cosas.",
        "neutral": "Tengo sensaciones encontradas.",
        "gap": "Necesito otra fuente verificada para ese detalle.",
        "no_news": "No tengo un comunicado vigente que lo confirme.",
        "last_label": "Último resultado",
        "form": "Últimos {n} partidos de liga: {w} victorias, {d} empates y {l} derrotas.",
        "table_label": "Ocupamos el puesto {position} con {points} puntos.",
        "gap_points": "La diferencia con {name} es de {gap} puntos.",
        "no_result": "No tengo un resultado confirmado.",
    },
    "nl": {
        "follow": [
            "Vertel me meer",
            "Vertel verder",
            "Waarom was dat belangrijk?",
            "Wat gebeurde er daarna?",
        ],
        "ground": ["Waar spelen we thuis?", "Wat is ons stadion?"],
        "identity": ["Voor welke club ben je?", "Wie zijn wij?"],
        "repeat": ["In het Nederlands", "Kun je dat in het Nederlands zeggen?"],
        "mood": [
            "Hoe voel je je?",
            "Hoe is de sfeer?",
            "Hoe gaat het met ons?",
            "Hoe voel je je vandaag?",
        ],
        "last": ["Wat was de laatste uitslag?", "Hoe eindigde onze laatste wedstrijd?"],
        "table": ["Waar staan we op de ranglijst?", "Hoe staan we ervoor?"],
        "news": ["Wat is het laatste clubnieuws?", "Wie is er niet beschikbaar?"],
        "next": ["Wanneer is onze volgende wedstrijd?", "Tegen wie spelen we hierna?"],
        "next_label": "Volgende wedstrijd",
        "no_next": "Ik heb geen bevestigde volgende wedstrijd.",
        "pleased": "Wat ik zie geeft me vertrouwen.",
        "disappointed": "Ik maak me zorgen over hoe het gaat.",
        "neutral": "Ik heb er gemengde gevoelens over.",
        "gap": "Voor dat detail heb ik een andere geverifieerde bron nodig.",
        "no_news": "Ik heb daar geen actueel bevestigd clubbericht over.",
        "last_label": "Laatste uitslag",
        "form": "Laatste {n} competitieduels: {w} gewonnen, {d} gelijk en {l} verloren.",
        "table_label": "We staan op plek {position} met {points} punten.",
        "gap_points": "Het verschil met {name} is {gap} punten.",
        "no_result": "Ik heb geen bevestigde uitslag.",
    },
}


def normal(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(
        re.findall(r"[\w]+", "".join(c for c in text if not unicodedata.combining(c)))
    )


def digest(value):
    data = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf8")
    return sha256(data).hexdigest()


class Editions:
    def __init__(self, directory=PACKS):
        self.clubs = {}
        self.groups = {}
        self.rosters = []
        self.sources = {}
        preview = os.getenv("FOOTBALL_PREVIEW_EDITIONS") if directory == PACKS else None
        archive = directory / "bilingual-editions"
        pointer = archive / "active.json"
        active = (
            json.loads(pointer.read_text(encoding="utf-8-sig"))
            if pointer.exists()
            else {}
        )
        if not isinstance(active, dict) or set(active) - LANGUAGES.keys():
            raise ValueError("Invalid active league edition index")
        packs = {}
        for code in LANGUAGES:
            candidate = Path(preview) / code / "edition.json" if preview else None
            if candidate and candidate.is_file():
                data = candidate.read_bytes()
            elif code in active:
                expected = active[code]
                if not isinstance(expected, str) or not re.fullmatch(
                    r"[a-f0-9]{64}", expected
                ):
                    raise ValueError(f"Invalid edition digest for {code}")
                data = (archive / (expected + ".json")).read_bytes()
                if sha256(data).hexdigest() != expected:
                    raise ValueError(f"Edition digest mismatch for {code}")
            else:
                path = directory / f"bilingual-{code}.json"
                if not path.exists():
                    continue
                data = path.read_bytes()
            packs[code] = (sha256(data).hexdigest(), json.loads(data.decode("utf-8-sig")))
        if not packs:
            return
        with gzip.open(
            directory / "matchday-europe.json.gz", "rt", encoding="utf8"
        ) as f:
            groups = json.load(f)
        crosswalk_file = directory / "identities-europe.json"
        crosswalk = (
            json.loads(crosswalk_file.read_bytes()) if crosswalk_file.exists() else {}
        )
        bulletin_file = directory / "club-bulletins.json"
        bulletins = (
            json.loads(bulletin_file.read_bytes()) if bulletin_file.exists() else []
        )
        for record in bulletins:
            ref = "history-eu-" + digest(record["source"])
            if record["event"]["refs"] != [ref]:
                raise ValueError("Bundled bulletin fingerprint mismatch")
            self.sources[ref] = dict(ref=ref, source=record["source"])
        archive_path = directory / "history-europe.json.gz"
        archive_stamp = (
            archive_path.stat().st_mtime_ns if archive_path.exists() else None
        )
        results_path = directory / "results-europe.json.gz"
        results_binding = (
            (results_path, results_path.stat().st_mtime_ns)
            if results_path.exists()
            else None
        )
        for code, (edition_sha, pack) in packs.items():
            lang, year = pack["language"], pack["season"]
            group = groups[code]
            if pack["code"] != code or lang != LANGUAGES[code] or year != group["year"]:
                raise ValueError(f"Edition does not match its roster: {code} {year}")
            if matchday.instant(group["roster_checked"]) > matchday.instant(
                football_data.utc()
            ):
                continue
            refs = {}
            for label, passage in pack["passages"].items():
                if not all(
                    passage.get(k)
                    for k in ("title", "url", "language", "passage", "checked")
                ):
                    raise ValueError(f"Incomplete passage {label}")
                ref = "history-eu-" + digest(passage)
                self.sources[ref] = dict(ref=ref, source=passage)
                refs[label] = ref
            profiles = {}
            for lng in ("en", lang):
                samples = [
                    phrase
                    for value in COPY[lng].values()
                    for phrase in (value if isinstance(value, list) else [value])
                ]
                samples.extend(
                    text
                    for club in pack["clubs"]
                    for story in club["stories"]
                    for text in [
                        *story["questions"][lng],
                        story["answer"][lng],
                        story["followup"][lng],
                    ]
                )
                profiles[lng] = bilingual_intents.language_features(
                    normal(" ".join(samples))
                )
            roster = []
            for item in pack["clubs"]:
                club = next((c for c in group["clubs"] if c["id"] == item["id"]), None)
                if not club:
                    raise ValueError(f"{code} {year}: unknown club {item['id']}")
                key = f"{code}-{year}-{club['id']}"
                if key in self.clubs:
                    raise ValueError(f"Duplicate club: {key}")
                stories = {}
                for story in item["stories"]:
                    if (
                        not story["refs"]
                        or story["id"] in stories
                        or any(
                            not story[field].get(l)
                            for l in ("en", lang)
                            for field in ("questions", "answer", "followup")
                        )
                    ):
                        raise ValueError(
                            f"Incomplete or duplicate bilingual story: {key}/{story['id']}"
                        )
                    stories[story["id"]] = dict(
                        story, refs=[refs[r] for r in story["refs"]]
                    )
                news = []
                for event in item.get("news", []):
                    instant = news_time(event)
                    if (
                        instant.tzinfo is None
                        or event["kind"]
                        not in ("availability", "manager", "transfer", "leadership")
                        or not event["refs"]
                        or event["effect"] not in (-1, 0, 1)
                        or not all(event["text"].get(l) for l in ("en", lang))
                    ):
                        raise ValueError(f"Invalid bulletin: {key}/{event['id']}")
                    news.append(dict(event, refs=[refs[r] for r in event["refs"]]))
                news.extend(
                    record["event"] for record in bulletins if record["club"] == key
                )
                # Version the original provider row, including the venue, so a stadium change
                # cannot change an old conversation's evidence sheet.
                fields = club["provider_fields"]
                citation = dict(
                    title=club["name"],
                    publisher="football-data.org",
                    language="en",
                    url=f"https://api.football-data.org/v4/competitions/{code}/teams?season={year}",
                    revision=digest(fields),
                    checked=group["roster_checked"],
                    passage=json.dumps(fields, ensure_ascii=False, sort_keys=True),
                )
                roster_ref = "history-eu-" + digest(citation)
                self.sources[roster_ref] = dict(ref=roster_ref, source=citation)
                self.clubs[key] = dict(
                    member=(code, group, club),
                    edition_sha=edition_sha,
                    language=lang,
                    stories=stories,
                    news=news,
                    roster_ref=roster_ref,
                    profiles=profiles,
                    results=results_binding,
                    archive=(
                        (archive_path, archive_stamp, f"{code}-{club['id']}")
                        if archive_stamp
                        else None
                    ),
                )
                identity = crosswalk.get(key)
                aliases = []
                if identity:
                    if identity["entity"] != item.get("entity"):
                        raise ValueError(f"Crosswalk and edition disagree on {key}")
                    aliases = list(
                        dict.fromkeys(
                            [*identity["titles"].values(), *identity["aliases"]]
                        )
                    )
                    revision = identity["wikidata_revision"]
                    citation = dict(
                        title=club["name"],
                        publisher="Reviewed Wikidata identity crosswalk",
                        revision=revision,
                        language="mul",
                        url=f"https://www.wikidata.org/wiki/Special:EntityData/{identity['entity']}.json?revision={revision}",
                        passage=json.dumps(
                            identity, ensure_ascii=False, sort_keys=True
                        ),
                    )
                    ref = "history-eu-" + digest(citation)
                    self.sources[ref] = dict(ref=ref, source=citation)
                    self.clubs[key].update(identity_ref=ref, aliases=aliases, club_pages=identity)
                    group.setdefault("fixture_aliases", {})[club["id"]] = aliases
                display = {
                    k: club[k] for k in ("name", "short", "initials", "colors", "crest")
                }
                roster.append(dict(display, id=key, aliases=aliases, language=lang))
            self.groups[code] = group
            self.rosters.append(
                dict(code=code, name=pack["name"], season=year, clubs=roster)
            )

    def roster(self, existing):
        by_code = {league["code"]: dict(league) for league in existing}
        for league in self.rosters:
            merged = {
                c["id"]: c for c in by_code.get(league["code"], {}).get("clubs", [])
            }
            merged.update({c["id"]: c for c in league["clubs"]})
            by_code[league["code"]] = dict(league, clubs=list(merged.values()))
        return list(by_code.values())

    def register_sources(self):
        supporter_history.EVIDENCE.update(self.sources)
        for pilot in self.clubs.values():
            code, group, club = pilot["member"]
            key = f"roster-{code}-{group['year']}-{club['id']}-{group['roster_checked'][:10]}"
            matchday.ROSTER_SOURCES.setdefault(
                key,
                dict(
                    original=club["provider_fields"],
                    fetched=group["roster_checked"],
                    url=f"https://api.football-data.org/v4/competitions/{code}/teams?season={group['year']}",
                ),
            )


def club_notes(pilot, context):
    if context["ground"]:
        context["ground"]["refs"] = [pilot["roster_ref"]]
    stories = pilot["stories"].values()
    context["rivalries"] = [
        dict(text=s["answer"]["en"], refs=s["refs"])
        for s in stories
        if s["topic"] == "rivalry"
    ]
    return context


def suggestions(pilot):
    langs = ("en", pilot["language"])
    return list(
        dict.fromkeys(
            [
                story["questions"][lang][0]
                for story in pilot["stories"].values()
                for lang in langs
            ]
            + [
                COPY[lang][key][0]
                for key in (
                    "identity",
                    "ground",
                    "mood",
                    "last",
                    "next",
                    "table",
                    "news",
                )
                for lang in langs
            ]
        )
    )


def news_time(event):
    if len(event["published"]) == 10:
        # A date-only report can safely become current once the publisher's day has ended.
        return datetime.combine(
            date.fromisoformat(event["published"]),
            time.max,
            tzinfo=ZoneInfo(event["published_tz"]),
        )
    instant = matchday.instant(event["published"])
    if instant.utcoffset() is None:
        raise ValueError("Publication timestamps require a timezone")
    return instant


def news_visible(event, at):
    return news_time(event) <= at and (
        not event.get("verified_at") or matchday.instant(event["verified_at"]) <= at
    )


def news_order(event):
    return (
        news_time(event),
        matchday.instant(event["verified_at"]) if event.get("verified_at") else news_time(event),
        event["id"],
    )


def active_news(events, context):
    now = matchday.instant(context["as_of"])
    # Select the newest bulletin per subject using publication time, even if an older article arrived last.
    active = {}
    for event in sorted(events, key=news_order):
        if news_visible(event, now):
            active[event["kind"], normal(event["subject"])] = event
    found = []
    for event in active.values():
        published = news_time(event)
        if event["kind"] == "availability":
            if any(
                published < matchday.instant(kick) <= now
                for kick in context["played_since"]
            ):
                continue
        elif now >= published + timedelta(days=7):
            continue
        found.append(event)
    return sorted(found, key=news_order, reverse=True)


def fixture_fact(row, label):
    score = row["score"]
    return dict(
        text=f"{label} · {row['local_date']} · {row['home']} {score['home']}–{score['away']} {row['away']}",
        refs=[row["ref"]],
    )


def outlook(pilot, context, lang):
    copy = COPY[lang]
    inputs = []
    games = context["completed"]
    if games:
        results = []
        for game in games:
            margin = (game["score"]["home"] - game["score"]["away"]) * (
                1 if game["at_home"] else -1
            )
            results.append((margin > 0) - (margin < 0))
        last = games[-1]
        inputs.append(
            dict(
                fixture_fact(last, copy["last_label"]),
                kind="result",
                weight=2 * results[-1],
            )
        )
        form = sum(results)
        inputs.append(
            dict(
                text=copy["form"].format(
                    n=len(games),
                    w=results.count(1),
                    d=results.count(0),
                    l=results.count(-1),
                ),
                refs=[g["ref"] for g in games],
                kind="form",
                weight=(form > 0) - (form < 0),
            )
        )
        for story in pilot["stories"].values():
            if story["topic"] == "rivalry" and context["last_opponent_id"] in story.get(
                "rivalIds", []
            ):
                inputs.append(
                    dict(
                        text=story["answer"][lang],
                        refs=[*story["refs"], last["ref"]],
                        kind="derby",
                        weight=results[-1],
                    )
                )
                break
    table = context.get("table_row")
    if table:
        text = copy["table_label"].format(**table)
        refs = list(context["standing"]["refs"])
        neighbor = table.get("neighbor")
        if neighbor:
            text += " " + copy["gap_points"].format(
                name=neighbor["name"], gap=abs(table["points"] - neighbor["points"])
            )
            refs.append(neighbor["ref"])
        # A narrow gap to the next place leaves the supporter hopeful. The table itself is the cited fact.
        weight = (
            1
            if neighbor
            and (
                table["position"] == 1 or abs(table["points"] - neighbor["points"]) <= 3
            )
            else 0
        )
        inputs.append(dict(text=text, refs=refs, kind="table", weight=weight))
    for item in active_news(pilot["news"], context):
        inputs.append(
            dict(
                text=item["text"][lang],
                refs=item["refs"],
                kind=item["kind"],
                weight=item["effect"],
            )
        )
    total = sum(item["weight"] for item in inputs)
    mood = "pleased" if total > 0 else "disappointed" if total < 0 else "neutral"
    return mood, inputs


# Only map a question to a narrative when its subject or requested type is supported.
TOPIC_WORDS = {
    "identity": r"identity|identita|identidad|identiteit|nickname|soprannom\w*|apodo|bijnam\w*|roepnam\w*|bekend als|founded|fondazion\w*|fundacion|opgericht|ontstaan",
    "ground": r"stadium|ground|venue|stadio|estadio|(?:thuis)?stadion|play at home|giochiamo in casa|jugamos en casa|spelen we thuis",
    "tradition": r"tradition\w*|tradizion\w*|tradicion\w*|traditie\w*|chants?|songs?|cori|canto\w*|lied\w*|ritual\w*|rituel\w*|supporterslied\w*|supportersverenig\w*|fanclub\w*|buitenland|overzee|costumbr\w*|canticos?|grada|hinchada|usanze|gebruik\w*",
    "rivalry": r"rival\w*|rivaal|streekgenoot|streekrivaal\w*|strijd om (?:de )?(?:eer|rivaliteit)|regionale rivaliteit|derb[yi]\w*|klassieker|streekderby|twentse derby|derby van het oosten|stracittadin\w*|avversari storici|arcirrival\w*|aartsriva\w*|archrival\w*|grudge match",
    "legend": r"clubico\w*|icoon|iconen|grootheid|oud[ -]?speler\w*|voormalig\w* (?:voetbal)?speler\w*|fuoriclasse|beniamin\w*|coryfee\w*|crack|favourite player|favorite player|(?:club)?legend\w*|leggend\w*|leyend\w*|icon\w*|bandier[ae]|hero(?:es)?|ero[ei]|idolo\w*|(?:club)?held\w*|historic player|jugador historico|storico giocatore",
    "defining_victory": r"victor\w*|vittori\w*|vittorios\w*|overwinning\w*|wins?|trionf\w*|triunf\w*|zege\w*|gewonnen|bekerwinst|bekerzege|bekerfinale|bekerwedstrijd|won de beker|titelwinst|trofee\w*|prijs\w*|kampioen\w*|hoogtepunt\w*",
    "painful_defeat": r"defeats?|loss|sconfitt\w*|derrota\w*|nederla\w*|verlies",
    "turning_point": r"turning point|promotion|promozion\w*|ascenso|promotie|svolta|punto de inflexion|keerpunt|survival|salvezza|permanencia|handhaving",
}
STOP = set(
    """a an and all about after at back before club did do does during ever fc for from game games get got had has how in is it
match me of on one our play played side some supporters team tell that the their them they this to us was we were what when
where which who why with win won would you your
a al alla che chi ci club come con cosa da dal della di e era fu gli i il in la le loro nel nello noi non nostra nostre nostri nostro
o per quale quali racconta si sono sua un una
a al como con cual de del el en era es ese fue la las lo los nuestro nuestra nuestros por que quien se sobre su un una y
aan als bij club dat de deed den die dit een en er ging het hij hoe in is je met naar om ons onze op over te tegen van voor waar wanneer
was wat we welke wie wij zijn supporters supporter fans fan tifosi tifoso aficion aficionados hinchas
aanhang achterban remembered remember memorable greatest great famous particularly important documented notable historic
storico storica importante importante famosos famoso famoso historico historica historisch beroemde belangrijk
example examples ejemplo esempio voorbeeld common local language storia historia verhaal verhaal clubhuis
middelpunt clubnaam first last goal goals score scoreline played after before first last eerste laatste partita prima
primer primera final finale matchday seizoen temporada stagione season detail details remembered unforgettable""".split()
)


def language(question, local, previous, profiles=None):
    # A country's name or an English/Dutch opponent inside the question isn't a language switch.
    switch = re.search(
        r"(?:^|\b(?:in|en|in het|into|to) )(?P<language>english|inglese|ingles|engels|italian|italiano|spanish|espanol|dutch|nederlands)(?:\s+(?:please|por favor|per favore))?$",
        question,
    )
    if switch:
        return (
            "en"
            if switch["language"] in {"english", "inglese", "ingles", "engels"}
            else local
        )
    if re.match(
        r"(?:what|why|who|how|when|where|which|tell|name|describe|can you|would you|are we|did we)\b",
        question,
    ):
        return "en"
    if local == "nl" and re.match(r"(?:klopt het dat|is het zo dat|was het|waren het|welke|welk)\b", question):
        return local
    cues = {
        "it": r"gioc\w*|campionat\w*|tifos\w*|calcio|stadio|quale|nome|squadr\w*|ultim[ao]|per|del|dei|sul|un|nostr\w*|raccont\w*|umore|bollettin\w*",
        "es": r"jug\w*|futbol\w*|hinch\w*|estadio|equipo|nombre|partid\w*|un|del|aficion\w*|cuent\w*|cuant\w*|nuest\w*|animo|noticia\w*",
        "nl": r"spel\w*|ploeg|competitie\w*|stadion|naam|duel|hoeveel|vertel|noem|we|onze|ons|geef|supporters|met|laatste|stemming|nieuws",
    }
    local_count = len(re.findall(r"\b(?:" + cues[local] + r")\b", question))
    en_count = len(
        re.findall(
            r"\b(?:the|of|for|about|a|is|our|we|has|does|was|which|any|give|from|me|players|last|latest|available)\b",
            question,
        )
    )
    learned = (
        bilingual_intents.profile_language(question, profiles, local)
        if profiles
        else None
    )
    if learned and abs(local_count - en_count) < 2:
        return learned
    if en_count > local_count + 1:
        return "en"
    if local_count > en_count:
        return local
    hints = {
        "it": r"chi|quali?|cosa|come|dove|quando|perche|nostr\w*|il|gli|partita|raccont\w*|parlami|dimmi|che|della|una|disponibile|infortunato|disposizione",
        "es": r"quien\w*|que|como|donde|cuando|por|nuest\w*|el|los|partido|hablame|cuentame|del|una|puedes|cual|lesionado|puede|disponible",
        "nl": r"wie|wat|waar\w*|wanneer|waarom|ons|onze|hoe|het|een|wedstrijd|vertel|welke|kun|met|weet|over|dat|de|beschikbaar|inzetbaar|geblesseerd",
    }
    if re.search(r"\b(?:" + hints[local] + r")\b", question):
        return local
    if re.search(
        r"\b(who|how|what|when|where|why|our|the|did|was|tell|at|in|that|with|available|unavailable|is)\b",
        question,
    ):
        return "en"
    return learned or previous.get("language", "en")


def inferred_intent(q):
    if re.fullmatch(
        r"(?:please )?(?:tell me more|go on|what happened next|what made (?:that|it|him) special|"
        r"why (?:did (?:it|that) matter|was (?:it|that) (?:so )?important)|"
        r"(?:e )?poi|perche (?:fu|era) (?:cosi )?importante|e dopo|"
        r"(?:y )?luego|que paso despues|por que (?:importo|fue tan importante)|"
        r"en (?:dan|toen)|wat maakte (?:het|dat) (?:zo )?bijzonder|hoe ging het verder)(?: please)?",
        q,
    ):
        return "follow"
    current = bilingual_intents.present_topic(q)
    identity = bilingual_intents.club_topic(q)
    if current or identity:
        return current or identity
    if re.fullmatch(
        r"(?:could you |can you |please |puoi |puedes |kun je |kan je )?(?:(?:say|repeat|rephrase|translate|ripeti|dillo|repite|dilo|herhaal|zeg)(?: (?:that|it|this|questo|eso|dat|dit))? )?(?:again |anche |ook )?(?:in(?: het)?|en) (?:english|italian|spanish|dutch|inglese|ingles|engels|italiano|espanol|nederlands)(?: please| por favor| per favore| alstublieft)?",
        q,
    ):
        return "repeat"
    if q in {
        "say it in english",
        "say it in italian",
        "say it in spanish",
        "say it in dutch",
        "in italian",
        "in spanish",
        "in dutch",
        "in inglese",
        "en ingles",
        "in het engels",
    }:
        return "repeat"
    return None


def narrative_topic(q):
    if bilingual_intents.mentions(q, r"(?:andere|welke|officiele|korte) (?:club)?na(?:am|men)|bijnam\w*|roepnam\w*") and bilingual_intents.mentions(q, r"gebruiken|noemen"):
        return "identity"
    if (bilingual_intents.mentions(q, TOPIC_WORDS["rivalry"])
            or bilingual_intents.mentions(q, r"opponent\w*")
            and bilingual_intents.mentions(q, r"fixture .*charged|supporters .*worked up")):
        return "rivalry"
    if bilingual_intents.mentions(q, TOPIC_WORDS["tradition"]) and bilingual_intents.mentions(q, r"supporters?|fans?|tifos\w*|aficion\w*|hincha\w*|aanhang"):
        return "tradition"
    if bilingual_intents.mentions(q, r"victor\w*|vittori\w*|overwinning\w*|[a-z]*zege\w*|hoogtepunt\w*|un successo|un impresa|tripletta|hat trick|salire di categoria"):
        return "defining_victory"
    if bilingual_intents.player_is_subject(q):
        return "legend"
    if bilingual_intents.supporter_tradition(q):
        return "tradition"
    patterns = {
        "turning_point": r"ricominciare da zero|riparti\w*|riparte\w*|rinasc\w*|ripescagg\w*|reinstat\w*|starting over|restart\w*|turning point|demot\w*|disciplin\w*|scandal\w*|chang(?:ed|e) (?:the |our |its )?(?:course|fortunes|direction)|top flight|relegat\w*|promot\w*|reform\w*|refound\w*|reviv\w*|disband\w*|bankrupt\w*|transform\w*|svolta|rifonda\w*|retrocess\w*|promoz\w*|falliment\w*|massima serie|punto de inflexion|cambi\w*|ascend\w*|descend\w*|reorganiz\w*|keerpunt|ommekeer|omslag|omwenteling|degrad\w*|promov\w*|terugkeer|faill\w*|hoogste niveau",
        "painful_defeat": r"batost\w*|disfatt\w*|sconfit\w*|setbacks?|ended (?:the |our )?cup run|turned .*around|overturned .*lead|heartbreak\w*|collapse\w*|knocked out|eliminat\w*|lost|beaten|defeats?|sconfitt\w*|battut[oa]|amarezz\w*|delusion\w*|doloros\w*|perse|derrot\w*|perdio|caida|eliminad\w*|dolor\w*|nederla\w*|tegenslag|verlies|verloor|uitgeschakeld|pijnlijk\w*",
        "defining_victory": r"triumph\w*|victor\w*|vittori\w*|won|lifted|beat|crowned|troph\w*|silverware|title winning|vint\w*|vinse|conquist\w*|trionf\w*|trofe\w*|coppa|gano|triunf\w*|vencio|conquist\w*|copa|zege\w*|won|overwinning\w*|bekerwinst",
        "tradition": r"maglia (?:ritirata|numero)|numero (?:ritirato|dodici)|ritirato il (?:numero|dodici)|ultras?|fanbase|supporter group\w*|supportersgroep\w*|tifoseria|tifoseri\w*|pena\w*|barra\w*|animacion|scoreboard|scorebord|tabellone|tablero|anthem|inno|himno|clublied|matchday ritual|coreograf\w*|choreogra\w*",
        "identity": r"initials?|abbreviat\w*|acronym|moniker|stands? for|origin\w*|named after|namesake|began life|came into being|sigl\w*|acronim\w*|origine|prende il nome|iniciales|origen|debe su nombre|initialen|afkort\w*|ontstaan|oorsprong|vernoemd",
    }
    return next(
        (
            topic
            for topic, terms in patterns.items()
            if bilingual_intents.mentions(q, terms)
        ),
        None,
    )


def trace_reviewed(stage, ranked, lang):
    if bilingual_archive.RETRIEVAL_TRACE.get() is None:
        return

    def candidates():
        for score, story, field in ranked:
            for ref in story["refs"]:
                yield dict(
                    ref=ref,
                    source=supporter_history.EVIDENCE.get(ref, {}).get("source", {}),
                    score=score,
                    story_id=story["id"],
                    field=field,
                    extraction=story[field][lang],
                )

    bilingual_archive.record_stage(stage, candidates())


# These words describe an open invitation to choose a club story. Details such as
# names, years, competitions and requested scores still go through evidence selection.
OPEN_STORY_WORDS = set("""
s one give choose pick recall describe remember recount memorable unforgettable famous significant
important key defining historic notable greatest celebrated favourite favorite club player players
legend legends legendary figure icon victory win triumph defeat setback loss turning point moment
story shaped changed course direction fortunes history example supporter supporters tradition
racconti racconta ricordare ricordi ricorda descrivi scegli scegliete cita esempio simbolo calciatore
giocatore giocatori leggenda leggendario icona iconico simbolico atleta vittoria vittorie successo
sconfitta disfatta svolta momento episodio tradizione rituale importante memorabile storico storica
celebre indimenticabile decisivo decisiva segno segnato cambiato tifoseria percorso
""".split())


def open_story_request(q):
    return not (set(q.split()) - STOP - bilingual_archive.STOP - OPEN_STORY_WORDS)


def club_name_question(q):
    return bilingual_intents.mentions(
        q,
        r"altro nome|altri nomi|altra denominazione|soprannom\w*|nickname\w*|"
        r"another name|other names?|bijnam\w*|roepnam\w*|"
        r"welke namen gebruiken|hoe noemen (?:supporters|fans)|hoe wordt .* genoemd",
    )


def specific_club_story(pilot, q, lang):
    """Select a reviewed naming explanation or the neighbouring rival from its answer."""
    if lang not in {"it", "en"}:
        return None
    mentions = bilingual_intents.mentions
    if mentions(q, r"grafia|spelling|si scrive|invece di|instead of") or (
        mentions(q, r"colori|colours?|colors?") and club_name_question(q)
    ):
        topic = "identity"
        evidence = r"grafia|spelling" if not mentions(q, r"colori|colours?|colors?") else r"colori|colours?|colors?|maglie|shirts?"
    elif mentions(q, r"stracittadin\w*|city derby|local derby") and mentions(q, r"chi|quale|contro|which|who"):
        topic, evidence = "rivalry", r"derby|cittadin\w*|city rivalry"
    else:
        return None
    matches = [s for s in pilot["stories"].values() if s["topic"] == topic and mentions(normal(s["answer"][lang]), evidence)]
    return matches[0] if len(matches) == 1 else None


def anchored_story(pilot, question, lang, topic):
    """Match distinctive clues against both halves and the questions of a reviewed story."""
    if lang not in {"en", "it"}:
        return None
    q = normal(question)
    meaningful = set(q.split()) - STOP - bilingual_archive.STOP
    years = {w for w in meaningful if bilingual_archive.YEAR(w)}
    team = pilot["member"][2]
    ignore = set(normal(team["name"] + " " + team["short"]).split())
    ignored_names = ignore | {"serie", "calcio", "football", "club", "coppa", "cup", "league", "champions", "europa"}
    names = {normal(w) for w in bilingual_archive.CAP.findall(question)} & meaningful - ignored_names
    names.discard(q.split()[0])
    markers = {
        "hat_trick": r"hat trick|tripletta|all three|tutti (?:e )?tre",
        "european": r"europe[oaie]|continentale|continental|european|europa|champions|uefa",
        "promotion": r"promozion\w*|promotion|promoss\w*|salire di categoria|salto di categoria",
        "restart": r"ricominciare da zero|ripart\w*|rifond\w*|refound\w*|restart\w*|starting over",
        "number": r"(?:il|numero|maglia) dodici|number twelve|number 12|numero 12",
    }
    concepts = {k for k, pattern in markers.items() if bilingual_intents.mentions(q, pattern)}
    scores = {tuple(re.findall(r"\d+", v)) for v in bilingual_archive.SCORELINE.findall(question)}
    if not names and not concepts and not scores:
        return None
    if lang not in pilot.setdefault("reviewed_clues", {}):
        entries = []
        for story in pilot["stories"].values():
            rendering = " ".join(story[f][lang] for f in ("answer", "followup"))
            words = normal(" ".join([rendering, story.get("subject", ""), *story["questions"][lang]]))
            terms = set(words.split())
            tags = {k for k, pattern in markers.items() if bilingual_intents.mentions(words, pattern)}
            outcomes = {tuple(re.findall(r"\d+", v)) for v in bilingual_archive.SCORELINE.findall(rendering)}
            entries.append((story, terms, tags, outcomes))
        pilot["reviewed_clues"][lang] = entries
    entries = pilot["reviewed_clues"][lang]
    # A place in a scoring question can be the stadium or club city. Match the
    # scoring feat when it identifies a unique reviewed account.
    if "hat_trick" in concepts:
        places = re.findall(r"\b(?:at|in|a)\s+([A-ZÀ-Þ][^\W_]+)", question)
        names.difference_update(normal(place) for place in places)
    open_choice = bilingual_intents.mentions(q, r"un successo|una vittoria|un esempio|one example|a memorable win")
    ranked = []
    for story, terms, tags, outcomes in entries:
        if not (years <= terms and concepts <= tags and scores <= outcomes):
            continue
        matched_names = names & terms
        if names - matched_names:
            continue
        if topic and topic != story["topic"] and not (matched_names or scores or "hat_trick" in concepts):
            continue
        matched = meaningful & terms
        relevance = sum(1 / sum(w in other[1] for other in entries) for w in matched)
        relevance += 2 * len(matched_names) + len(concepts) + 2 * (story["topic"] == topic)
        ranked.append((relevance, story))
    ranked.sort(key=lambda entry: -entry[0])
    if not ranked:
        return None
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 1 and not (open_choice and not names and not years and not scores):
        return None
    if not (names or scores or topic or "hat_trick" in concepts or "number" in concepts):
        return None
    trace_reviewed("reviewed-clues", ((score, candidate, "answer") for score, candidate in ranked), lang)
    return ranked[0][1]


def indexed_story(pilot, question, lang, topic):
    """Rank reviewed statements together with their own pinned source and named subject."""
    team = pilot["member"][2]
    ignores = (
        STOP
        | bilingual_archive.STOP
        | set(normal(team["name"] + " " + team["short"]).split())
    )
    query = {w for w in bilingual_archive.features(question) - ignores if len(w) > 2}
    required_years = {w for w in query if bilingual_archive.YEAR(w)}
    decade = bilingual_archive.historical_decade(question)
    named = {
        w
        for term in bilingual_archive.CAP.findall(question)
        for w in bilingual_archive.words(term)
        if w in query
        and w != normal(question).split()[0]
        and not bilingual_archive.predicate(w)
    }
    named -= bilingual_archive.NATIONAL
    if required_years and any(
        p in query for p in ("@lead", "@victory", "@final", "@defeat")
    ):
        venues = re.findall(r"\b(?:in|at|en|a)\s+([A-ZÀ-Þ][^\W_]+)", question)
        named -= {w for venue in venues for w in bilingual_archive.words(venue)}
    requested = {
        w for w in query if w.startswith("@") and w[1:] in bilingual_archive.SLOTS
    }
    question_scores = {
        tuple(re.findall(r"\d+", x))
        for x in bilingual_archive.SCORELINE.findall(question)
    }
    content = pilot.setdefault("text_index", {}).get(lang)
    if content is None:
        content = []
        for story in pilot["stories"].values():
            records = [
                supporter_history.EVIDENCE.get(ref, {}).get("source", {})
                for ref in story["refs"]
            ]
            passage = " ".join(
                r.get("section", "") + " " + r.get("passage", "") for r in records
            )
            support = (
                bilingual_archive.features(
                    passage
                    + " "
                    + story["id"]
                    + " "
                    + " ".join(story["answer"].values())
                )
                - ignores
            )
            for field in ("answer", "followup"):
                text = story[field][lang]
                terms = bilingual_archive.features(text) - ignores
                content.append((story, field, terms, support, text))
        pilot["text_index"][lang] = content
    rarity = {
        w: (1 + len(content)) / (1 + sum(w in c[2] for c in content)) for w in query
    }
    ranked = []
    for story, field, terms, support, text in content:
        if field == "followup" and topic and not named and not required_years:
            continue
        labels = bilingual_archive.features(story["id"]) - ignores
        if not bilingual_archive.within_decade(text + " " + story["id"], decade):
            continue
        if (
            requested - terms
            or required_years - (terms | labels)
            or named - (terms | support)
        ):
            continue
        if question_scores:
            recorded = {
                tuple(re.findall(r"\d+", x))
                for x in bilingual_archive.SCORELINE.findall(
                    text + " " + story["followup"][lang]
                )
            }
            if not question_scores <= recorded:
                continue
        if (
            topic == "painful_defeat"
            and story["topic"] == "defining_victory"
            and "@defeat" not in terms
        ):
            continue
        if (
            topic == "defining_victory"
            and "@victory" in query
            and story["topic"] == "painful_defeat"
            and "@victory" not in terms
        ):
            continue
        if topic and story["topic"] != topic and not (named or required_years):
            continue
        matched = terms & query
        identified = labels & query
        secondary = support & query
        credible = (matched | identified) - required_years
        # Names in the evidence can identify a particular event even when its rendering uses the opponent's name instead.
        if not credible and not (named and named <= secondary and required_years):
            continue
        score = sum(min(12, rarity[w]) for w in matched) + sum(
            min(8, rarity[w]) for w in identified
        )
        score += sum(min(5, rarity[w]) for w in secondary - matched - identified) * 0.6
        if topic == story["topic"]:
            score += 4
        if field == "answer":
            score += 0.3
        if score >= 6 and (
            required_years or named or any(rarity[w] >= 4 for w in credible)
        ):
            ranked.append((score, story, field))
    ranked.sort(key=lambda x: -x[0])
    trace_reviewed("reviewed-evidence", ranked, lang)
    if not ranked or (
        len(ranked) > 1
        and ranked[0][0] - ranked[1][0] < 0.2
        and ranked[0][1] is not ranked[1][1]
    ):
        return None, None
    return ranked[0][1], ranked[0][2]


def find_story(pilot, q, lang):
    topics = {
        k
        for k, pattern in TOPIC_WORDS.items()
        if re.search(r"\b(?:" + pattern + r")\b", q)
    }
    if bilingual_intents.admired_person(q):
        topics.add("legend")
    if bilingual_intents.player_is_subject(q):
        topics.discard("tradition")
        topics.add("legend")
    elif bilingual_intents.supporter_tradition(q):
        topics.add("tradition")
    directed = narrative_topic(q)
    if directed:
        topics = {directed}
    club = pilot["member"][2]
    tokens = (
        set(q.split()) - STOP - set(normal(club["name"] + " " + club["short"]).split())
    )
    years = set(re.findall(r"\b(?:18|19|20)\d{2}\b", q))
    scorer = re.search(
        r"\b(who scored|who got the goal|chi (?:ha segnato|segno)|quien (?:marco|anoto)|wie scoorde|doelpuntenmaker)\b",
        q,
    )
    named_opponents = [
        normal(team["short"])
        for team in pilot["member"][1]["clubs"]
        if team["id"] != club["id"] and f" {normal(team['short'])} " in f" {q} "
    ]
    pool = list(pilot["stories"].values())

    # Semantic IDs from the reviewed corpus identify named people and events across both languages.
    # Numeric archive ordinals and topic names carry no identity.
    def subject_terms(story):
        return set(normal(story["id"]).split()) - {
            "archive",
            *normal(story["topic"].replace("_", " ")).split(),
            *STOP,
        }

    named_subjects = {
        t
        for story in pool
        for t in subject_terms(story)
        if len(t) > 2 and not t.isdigit()
    } & tokens
    generic = bool(topics and not years and not named_subjects and not named_opponents)
    ranked = []
    for story in pilot["stories"].values():
        questions = " ".join(story["questions"][lang])
        text = normal(
            questions + " " + story["answer"][lang] + " " + story["followup"][lang]
        )
        if years - set(text.split()) or any(
            name not in text for name in named_opponents
        ):
            continue
        if scorer and not re.search(
            r"\b(scored|scorer|marked by|segno|segnato|marco|anoto|scoorde|doelpuntenmaker)\b",
            text,
        ):
            continue
        # A club's own competition, season and generic nouns cannot establish a specific event.
        anchors = {
            t
            for t in tokens & set(text.split())
            if len(t) >= 4
            and not t.isdigit()
            and t
            not in {
                "goal",
                "goals",
                "score",
                "scoreline",
                "played",
                "after",
                "before",
                "first",
                "last",
                "eerste",
                "laatste",
                "partita",
                "prima",
                "primer",
                "primera",
                "final",
                "finale",
            }
            and not any(re.fullmatch(pattern, t) for pattern in TOPIC_WORDS.values())
        }
        identity = tokens & subject_terms(story)
        if named_subjects and not (
            named_subjects & set(text.split()) or named_subjects & identity
        ):
            continue
        if topics and story["topic"] not in topics and not identity:
            continue
        named_words = {
            normal(word)
            for word in re.findall(
                r"[^\W\d_]+", questions + " " + story["answer"][lang]
            )
            if len(word) > 2 and word[0].isupper()
        }
        if not topics and not (identity or years or (anchors & named_words)):
            continue
        if not anchors and scorer:
            continue
        score = (
            10 * len(identity)
            + 3 * len(anchors & set(normal(questions).split()))
            + len(anchors)
            + 2 * len(years)
        )
        if story["topic"] in topics:
            score += 3
        elif topics and not anchors:
            continue
        if score and (identity or anchors or years or story["topic"] in topics):
            ranked.append((score, story))
    ranked.sort(key=lambda pair: -pair[0])
    trace_reviewed(
        "reviewed-story", ((score, story, "answer") for score, story in ranked), lang
    )
    if not ranked or (not generic and len(ranked) > 1 and ranked[1][0] == ranked[0][0]):
        return None
    return ranked[0][1]


FORECAST_GAP = {
    "en": "I can't know the result or scorers before the match is played. The fixture confirms the schedule.",
    "it": "Non posso sapere il risultato o i marcatori prima della partita. Il calendario conferma solo l'incontro.",
    "es": "No puedo saber el resultado ni los goleadores antes del partido. El calendario solo confirma el encuentro.",
    "nl": "Ik kan de uitslag of de doelpuntenmakers vooraf niet weten. Het programma bevestigt de wedstrijd.",
}
PROOF = {"en": "Source", "it": "Fonte", "es": "Fuente", "nl": "Bron"}
STAKES = {
    "en": "That gap shows how close the next place is. Qualification or relegation also depends on the remaining matches and competition rules.",
    "it": "Questo distacco indica quanto è vicina la posizione accanto. La qualificazione o la retrocessione dipende anche dalle partite rimanenti e dal regolamento.",
    "es": "Esa diferencia indica a qué distancia está el puesto contiguo. La clasificación o el descenso dependen también de los partidos pendientes y del reglamento.",
    "nl": "Dat verschil laat zien hoe dichtbij de aangrenzende plaats is. Kwalificatie of degradatie hangt ook af van de resterende wedstrijden en de competitieregels.",
}


def bulletin_register(pilot, context):
    """Freeze the scope of a negative bulletin lookup without claiming healthy players."""
    code, group, team = pilot["member"]
    at = matchday.instant(context["as_of"])
    records = [
        dict(
            subject=e["subject"],
            kind=e["kind"],
            published=e["published"],
            refs=e["refs"],
        )
        for e in sorted(pilot["news"], key=news_order)
        if news_visible(e, at)
    ]
    payload = dict(
        club=team["name"],
        competition=code,
        season=group["year"],
        as_of=context["as_of"],
        bulletins=records,
        current=[e["id"] for e in active_news(pilot["news"], context)],
    )
    citation = dict(
        publisher="Supporter bulletin register",
        title=team["name"],
        language="mul",
        checked=context["as_of"],
        revision=digest(payload),
        passage=json.dumps(payload, ensure_ascii=False, sort_keys=True),
    )
    ref = "history-eu-" + digest(citation)
    return dict(ref=ref, source=citation)


NO_SNAPSHOT = {
    "en": "I don't have a verified league observation for that date.",
    "it": "Non ho un dato di campionato verificato per quella data.",
    "es": "No tengo un registro de liga verificado para esa fecha.",
    "nl": "Ik heb voor die datum geen geverifieerde competitiegegevens.",
}
TABLE_FIELDS = {
    "points": ("points?", "punti", "puntos?", "(?:competitie)?punten"),
    "position": (
        "position|place|rank|standing|rung",
        "posizione|posto",
        "posicion|puesto",
        "positie|plaats|plek",
    ),
    "playedGames": ("played", "giocate", "jugados", "gespeeld"),
    "won": ("wins", "vittorie", "victorias", "gewonnen"),
    "draw": ("draws", "pareggi", "empates", "gelijk"),
    "lost": ("losses", "sconfitte", "derrotas", "verloren"),
    "goalDifference": (
        "goal difference",
        "differenza reti",
        "diferencia de goles",
        "doelsaldo",
    ),
}
TABLE_LABELS = {
    "en": (
        "Points",
        "Position",
        "Played",
        "Wins",
        "Draws",
        "Losses",
        "Goal difference",
    ),
    "it": (
        "Punti",
        "Posizione",
        "Giocate",
        "Vittorie",
        "Pareggi",
        "Sconfitte",
        "Differenza reti",
    ),
    "es": (
        "Puntos",
        "Posición",
        "Partidos jugados",
        "Victorias",
        "Empates",
        "Derrotas",
        "Diferencia de goles",
    ),
    "nl": (
        "Punten",
        "Positie",
        "Gespeeld",
        "Gewonnen",
        "Gelijk",
        "Verloren",
        "Doelsaldo",
    ),
}


def table_fact(context, q, lang):
    requested_year = re.search(r"\b(?:18|19|20)\d{2}\b", q)
    raw_season = context.get("season")
    season = int(raw_season) if str(raw_season or "").isdigit() else None
    if requested_year and season and int(requested_year[0]) not in {season, season + 1}:
        # The live standings snapshot must not answer a historical table question.
        # Historical rows are served through reviewed, revision-pinned stories instead.
        return dict(text=NO_SNAPSHOT[lang], refs=[])
    observation = context.get("dated_observation", {})
    if observation.get("kind") == "table":
        row, ref = observation.get("table"), observation.get("ref")
        if not row:
            return dict(text=NO_SNAPSHOT[lang], refs=[])
        checked = observation["checked"]
    else:
        row = context.get("table_row")
        if not row:
            return dict(text=NO_SNAPSHOT[lang], refs=[])
        ref = context["standing"]["refs"][0]
        checked = context["observations"]["standings"]["checked"]
    fields = [
        k
        for k, variants in TABLE_FIELDS.items()
        if k in row and bilingual_intents.mentions(q, "|".join(variants))
    ]
    # A question about the competition table without a specific statistic gets the two headline figures.
    if not fields:
        fields = ["position", "points"]
    text = " · ".join(
        f"{TABLE_LABELS[lang][list(TABLE_FIELDS).index(k)]} {row[k]}" for k in fields
    )
    return dict(text=f"{context['short']} · {text} ({checked[:10]}).", refs=[ref])


def source_labels(pilot, context, facts, prior, bulletin_source=None):
    labels = {}
    code, group, _ = pilot["member"]
    standing_refs = set((context.get("standing") or {}).get("refs", []))
    neighbor = (context.get("table_row") or {}).get("neighbor")
    if neighbor:
        standing_refs.add(neighbor["ref"])
    dated = context.get("dated_observation", {})
    if dated.get("kind") == "table" and dated.get("ref"):
        standing_refs.add(dated["ref"])
    for ref in dict.fromkeys(r for fact in facts for r in fact["refs"]):
        if ref in prior:
            labels[ref] = prior[ref]
            continue
        evidence = bulletin_source if bulletin_source and bulletin_source["ref"] == ref else supporter_history.EVIDENCE.get(ref, {})
        archived = evidence.get("source")
        if archived:
            labels[ref] = {
                k: archived.get(k)
                for k in ("publisher", "title", "url", "revision", "checked")
            }
        elif ref.startswith("fd-"):
            kind = "standings" if ref in standing_refs else "matches"
            labels[ref] = dict(
                publisher="football-data.org",
                title=f"{group['competition']} · {kind}",
                url=f"https://api.football-data.org/v4/competitions/{code}/{kind}?season={group['year']}",
                revision=ref,
                checked=(
                    dated.get("checked")
                    if ref in (dated.get("ref"), dated.get("game", {}).get("ref"))
                    else context["observations"][kind]["checked"]
                ),
            )
    return labels


def reviewed_provenance(pilot, question, lang):
    """Bind a concrete source request to a reviewed account of the same event."""
    claim = re.search(r"\b(?:claim that|(?:bewering|vermeldt|terugvinden|nalezen) dat) ([^!?]+)", question, re.I)
    if not claim:
        return False, None
    figures = set(re.findall(r"\b\d+\b", claim[1]))
    names = {normal(word) for word in bilingual_archive.CAP.findall(claim[1])}
    if "bekerfinale" in names:
        names = names - {"bekerfinale"} | {"finale"}
    scores = [tuple(re.findall(r"\d+", score[0])) for score in bilingual_archive.SCORELINE.finditer(claim[1])]
    if not figures or not names:
        return False, None
    same_subject = False
    for story in pilot["stories"].values():
        if not story.get("claim_evidence"):
            continue
        text = story["answer"][lang] + " " + story["followup"][lang]
        supplied = set(normal(text).split())
        if not names <= supplied:
            continue
        same_subject = True
        for start, end in re.findall(r"\b((?:18|19|20)\d{2})[/-](\d{2})\b", text):
            if (int(start) + 1) % 100 == int(end):
                supplied.add(str(int(start) + 1))
        cited_scores = [tuple(re.findall(r"\d+", score[0])) for score in bilingual_archive.SCORELINE.finditer(text)]
        if figures <= supplied and all(score in cited_scores for score in scores):
            return True, story
    return same_subject, None


def reviewed_victory(pilot, question, lang):
    """Select an editorial example only for a request that leaves the event open."""
    q = normal(question)
    mentions = bilingual_intents.mentions
    if not (
        mentions(q, r"win|victor\w*|overwinning\w*|zege\w*|bekerfinale .*gewonnen")
        and mentions(q, r"which|welke|tell me|noem")
        and mentions(q, r"opponent|tegenstander|who did .*beat")
        and mentions(q, r"score|uitslag")
    ):
        return None
    years = set(re.findall(r"\b(?:18|19|20)\d{2}\b", q))
    scope = {term for term in ("uefa cup", "knvb beker", "knvb cup", "league") if mentions(q, term)}
    if mentions(q, r"bekerfinale"):
        scope.add(r"bekerfinale|finale")
    names = {
        normal(match[0])
        for match in bilingual_archive.CAP.finditer(question)
        if match.start() and question[:match.start()].rstrip()[-1:] not in ".!?:"
    }
    for story in pilot["stories"].values():
        if story["topic"] == "defining_victory" and story.get("overview"):
            text = normal(story["answer"][lang] + " " + story["followup"][lang])
            if years | names <= set(text.split()) and all(mentions(text, term) for term in scope):
                return story
    return None


def citation_facts(labels, lang):
    documents = {}
    for ref, meta in labels.items():
        description = " · ".join(
            str(x)
            for x in (
                meta["publisher"],
                meta["title"],
                meta["url"],
                meta["revision"],
                meta["checked"],
            )
            if x
        )
        documents.setdefault(description, []).append(ref)
    return [
        dict(text=f"{PROOF[lang]} · {description}", refs=refs)
        for description, refs in documents.items()
    ]


def answer(pilot, question, previous, context, *, resolved=None):
    if not resolved and (previous.get("historical_match") or re.search(r"title|landstitel|scudetto|vincere il campionato",question,re.I)):
        from . import supporter_match_story
        lang = language(normal(question), pilot["language"], previous, pilot.get("profiles"))
        historical = supporter_match_story.answer(pilot, question, previous, lang)
        if historical:
            facts, discussion = historical
            mood, inputs = outlook(pilot, context, lang)
            return dict(response=" ".join(f["text"] for f in facts), facts=facts, discussion=discussion,
                        mood=mood, inputs=inputs, opponent=discussion["historical_match"]["opponent"],
                        state_sources=list(dict.fromkeys(ref for i in inputs for ref in i["refs"])))
    if pilot["member"][0] == "SA":
        question = bilingual_intents.historical_subject(question)
    q = normal(question)
    temporal = q
    for club in pilot["member"][1]["clubs"]:
        for label in (club["name"], club["short"]):
            name = normal(label)
            if re.search(r"\b(?:18|19|20)\d\d\b", name):
                temporal = re.sub(
                    r"\b" + re.escape(name) + r"\b",
                    re.sub(r"\b(?:18|19|20)\d\d\b", "", name).strip(),
                    temporal,
                )
    report_date = re.search(r"\b\d{4}-\d{2}-\d{2}\b", question)
    dated_news = report_date and re.search(
        r"news|bulletin|report|notizi|comunica|noticia|clubnieuws|bericht", q
    )
    local = pilot["language"]
    langs = ("en", local)
    story = None
    bulletin_source = None
    archive_hit = None
    historical_results = None
    indexed_field = None
    identity_clue = None
    own_allegiance = False
    exact_story = False
    historical_table_gap = False
    lang, intent = resolved or (None, None)
    source_request = bilingual_intents.asks_for_sources(q)
    receipt = previous.get("claim", {})
    relative = bilingual_intents.mentions(
        q, r"eerstvolgende|next league (?:game|match) after|partita (?:di campionato )?successiva"
    )
    dutch_league = pilot["member"][0] == "DED"
    dutch_relative = dutch_league and bilingual_intents.mentions(q, r"eerstvolgende .*?\bna")
    anchor_day = bilingual_intents.observation_day(
        question, context.get("season") if dutch_relative else None
    ) if relative else None
    last = context.get("last")
    last_is_anchor = bool(anchor_day and last and last["local_date"] == str(anchor_day))
    last_is_named_anchor = (
        dutch_relative and not anchor_day and last
        and context.get("named_opponent") == last["opponent"]
    )
    result_after_anchor = (
        dutch_league and (last_is_anchor or last_is_named_anchor)
        and bilingual_intents.mentions(q, r"result|outcome|score|uitslag|eindstand")
    )
    if (not resolved and bilingual_intents.mentions(q, r"stadium|venue|ground|stadio|stadion")
            and bilingual_intents.mentions(q, r"club record|team record|season roster|provider listing|registered venue")
            and not bilingual_intents.mentions(q, r"former|old|previous|before|(?:18|19|20)\d{2}")):
        lang = language(q, local, previous, pilot.get("profiles"))
        # Use the venue in the requested record even when the archive names a sponsor.
        intent = "ground"
        resolved = lang, intent
    if not resolved and dutch_league:
        mentions = bilingual_intents.mentions
        if (mentions(q, r"season|seizoen") and (
                mentions(q, r"eindklassering|eindpositie|final (?:league )?(?:position|place)")
                or mentions(q, r"position|place|where|plek|positie")
                and mentions(q, r"finish\w*|end of|afslui\w*|eindig\w*|eindstand")
        )):
            lang, intent = language(q, local, previous, pilot.get("profiles")), "season_finish"
        elif (mentions(q, r"(?:aangeleverde|meegeleverde|supplied|provided) (?:archief|archive|excerpts|passages)")
              and mentions(q, r"[a-z]*zege\w*|overwinning\w*|victor\w*|win")
              and mentions(q, r"tegenstander|opponent") and mentions(q, r"uitslag|score")):
            coverage = next((s for s in pilot["stories"].values() if s["topic"] == "archive_win_coverage"), None)
            if coverage:
                story = coverage
                lang, intent = language(q, local, previous, pilot.get("profiles")), "story"
        elif (mentions(q, r"(?:dit|this|aangeleverde|meegeleverde|supplied|provided) (?:archief|archive|excerpts|passages)")
              and mentions(q, r"rival\w*|rivaal|derb[yi]\w*")):
            coverage = next((s for s in pilot["stories"].values() if s["topic"] == "archive_rivalry_coverage"), None)
            if coverage:
                story = coverage
                lang, intent = language(q, local, previous, pilot.get("profiles")), "story"
        elif (mentions(q, r"stadium|venue|ground|home games|(?:thuis)?stadion")
              and mentions(q, r"currently|current|now|these days|nu|tegenwoordig|speelt .*thuis\w*")
              and not mentions(q, r"capacity|capienza|capacit\w*|architect|when|wanneer|former|old|vroeger|(?:18|19|20)\d{2}")):
            venue = next((s for s in pilot["stories"].values() if s["topic"] == "ground" and s.get("overview")), None)
            if venue:
                story = venue
                lang, intent = language(q, local, previous, pilot.get("profiles")), "story"
        elif (mentions(q, r"stadium|stadion") and mentions(q, r"name|naam")
              and mentions(q, r"prefer\w*|different name|voorkeur|unofficial|onofficieel")):
            alternate = next((s for s in pilot["stories"].values() if s.get("venue_name_history")), None)
            if alternate:
                story = alternate
                lang, intent = language(q, local, previous, pilot.get("profiles")), "story"
        elif mentions(q, r"roof collapse|roof collapsed|ingestort\w* (?:stadion)?dak|instorten van het (?:stadion)?dak"):
            disruption = next((s for s in pilot["stories"].values() if s.get("home_disruption")), None)
            if disruption:
                story = disruption
                lang, intent = language(q, local, previous, pilot.get("profiles")), "story"
        elif (mentions(q, r"setback|tegenslag") and mentions(q, r"begin deze eeuw|after .*top.flight spell")
              and not re.search(r"\b(?:18|19|20)\d{2}\b", q)):
            setback = next((s for s in pilot["stories"].values() if s["topic"] == "painful_defeat" and s.get("overview")), None)
            if setback:
                story = setback
                lang, intent = language(q, local, previous, pilot.get("profiles")), "story"
        if not intent:
            candidate_language = language(q, local, previous, pilot.get("profiles"))
            victory = reviewed_victory(pilot, question, candidate_language)
            if victory:
                story, lang, intent = victory, candidate_language, "story"
    for candidate in (() if intent else langs):
        for key in (
            "follow",
            "repeat",
            "last",
            "next",
            "mood",
            "table",
            "news",
            "ground",
            "identity",
        ):
            if q in {normal(s) for s in COPY[candidate][key]}:
                lang, intent = candidate, key
                break
        for record in pilot["stories"].values():
            if q in {normal(s) for s in record["questions"][candidate]}:
                story, lang, intent = record, candidate, "story"
                exact_story = True
                source_request = False
                break
        if intent:
            break
    if lang is None and pilot["member"][0] in {"SA", "DED"}:
        candidate_language = language(q, local, previous, pilot.get("profiles"))
        comparison, example = bilingual_open.comparison_story(pilot, question, candidate_language, temporal)
        if comparison:
            story, lang, intent = example, candidate_language, "story" if example else "gap"
            exact_story = bool(example)
        else:
            example = bilingual_open.choose(pilot, question, candidate_language)
            if example:
                story, lang, intent = example, candidate_language, "story"
    matched_phrase = lang is not None
    if lang is None:
        lang = (
            local
            if local == "es" and question.lstrip().startswith("¿")
            else language(q, local, previous, pilot.get("profiles"))
        )
        intent = "dated_news" if dated_news else inferred_intent(q)
        asks_table = intent == "table" or bilingual_intents.present_topic(q) == "table"
        historical_results = (
            bilingual_results.query(pilot, question, lang)
            if re.search(r"\b(?:19|20)\d{2}\b", temporal) and not asks_table
            else None
        )
        if result_after_anchor or (last_is_anchor and context.get("next")):
            intent = "forecast"
            context = {k:v for k,v in context.items() if k not in ("dated_observation","dated_result")}
        elif historical_results:
            intent = "historical_results"
        elif bilingual_intents.predictive(q):
            intent = "forecast"
        elif intent not in {
            "mood",
            "form",
            "availability",
            "dated_news",
            "news",
            "next",
            "repeat",
            "follow",
        }:
            intent = bilingual_intents.fixture_and_table(q) or intent
        if (
            source_request
            and receipt.get("sources")
            and bilingual_intents.provenance_followup(q)
        ):
            intent = "explain_previous"
        directed = narrative_topic(q)
        if (directed == "rivalry" and intent in {"ground", "aliases", "identity"}
                and (dutch_league or bilingual_intents.mentions(
                    q, r"come from|arose|origin\w*|arise|begin|began|stem\w*|nasc\w*|nacque|scatur\w*"
                ))
                and not bilingual_intents.mentions(q, r"stadium|ground|stadio|impianto|venue")):
            intent = None
        restricted_fixture = (lang == "it" or lang == "en" and pilot["member"][0] == "SA") and bilingual_intents.restricted_fixture(q)
        if ("dated_result" in context and lang in {"it", "en", "nl"}
                and not restricted_fixture and not bilingual_intents.predictive(q)):
            intent = "last"
            directed = None
        if intent == "last" and restricted_fixture:
            intent = None
        if (
            lang in {"it", "en"} and pilot["member"][0] == "SA"
            and intent not in {"forecast", "follow", "repeat", "explain_previous", "news", "availability", "mood", "form", "next"}
            and (context.get("named_opponent") or context.get("ambiguous_pair")
                 or context.get("dated_observation", {}).get("kind") == "last"
                 or bilingual_intents.mentions(q, r"last|latest|most recent|ultim\w*|piu recente")
                 and bilingual_intents.mentions(q, r"play(?:ed)?|games?|match(?:es)?|partit\w*|turno|incontro"))
            and (bilingual_intents.italian_score_request(q) if lang == "it" else bilingual_intents.english_score_request(q))
            and not restricted_fixture
            and not bilingual_intents.mentions(q, r"chi segn\w*|marcator\w*")
            and all(int(y) in {context.get("season"), (context.get("season") or 0) + 1}
                    for y in re.findall(r"\b(?:18|19|20)\d{2}\b", temporal))
        ):
            intent = "last"
        if not intent and bilingual_intents.identify_from_clue(q) and not directed:
            intent = "identity"
        if intent == "identity" and bilingual_intents.mentions(q, r"prevalse|ebbe la meglio|sconfisse|elimino|knocked out|defeated"):
            intent = None
            directed = "painful_defeat"
        if directed == "identity" and not intent:
            if bilingual_intents.mentions(
                q, r"stands? for|afkort\w*|sigl\w*|acron\w*|iniciales"
            ):
                intent = "aliases"
        if (intent == "table" and lang == "it"
                and bilingual_intents.mentions(q, r"oggi|adesso|attualmente|in questo momento")
                and bilingual_intents.mentions(q, r"punti|posto|posizione|classifica")):
            directed = None
        if directed in {
            "turning_point",
            "painful_defeat",
            "defining_victory",
            "tradition",
        } and intent in {"table", "ground", "identity", "aliases"}:
            intent = None
        if intent in {None, "aliases", "identity", "ground"} and not historical_results:
            story = specific_club_story(pilot, q, lang)
            if story:
                intent = "story"
            elif club_name_question(q) and not bilingual_intents.mentions(q, r"perche|why|origine|origin|derby|stadio|stadium|giocatore|player"):
                intent = "aliases"
        if intent not in {"follow", "repeat", "explain_previous", "forecast"} and not historical_results:
            mentions = bilingual_intents.mentions
            background = mentions(q, r"why|origine\w*|perche|per quale motivo|waarom|waar .*vandaan")
            if (intent in {"identity", "aliases"} or pilot["member"][0] == "DED" and intent is None
                    or intent in {None, "mood"} and background
                ) and directed == "rivalry" and not mentions(q, r"segn\w*|scored|quando|when|stagione|season|\d{4}|punteggio|score"):
                rivalries = [s for s in pilot["stories"].values() if s["topic"] == "rivalry"]
                if rivalries and mentions(q, r"chi|quale|che squadra|contro|rivale|rivali|rivalita|derby|stracittadina|who|which|rival|rivaal|tegen|met wie"):
                    named = []
                    _, group, team = pilot["member"]
                    opposing = [
                        club for club in group["clubs"] if club["id"] != team["id"]
                        and any(f" {normal(club[key])} " in f" {q} " for key in ("name", "short"))
                    ]
                    for story_candidate in rivalries:
                        text = normal(
                            " ".join(story_candidate["answer"].values())
                            + " "
                            + " ".join(story_candidate["followup"].values())
                        )
                        if opposing and all(
                            normal(club["name"]) in text or normal(club["short"]) in text
                            for club in opposing
                        ):
                            named.append(story_candidate)
                    if len(named) == 1:
                        story, intent = named[0], "story"
                    elif not opposing and (overview := [s for s in rivalries if s.get("overview")] or rivalries):
                        if len(overview) == 1:
                            story, intent = overview[0], "story"
                    elif len(rivalries) == 1:
                        archive_hit = bilingual_archive.derby_namesake(pilot, q, lang)
                        if archive_hit:
                            story, intent = None, "archive"
                        else:
                            story, intent = rivalries[0], "story"
            elif bilingual_intents.first_top_flight_win(q):
                wins = [s for s in pilot["stories"].values() if s["topic"] == "defining_victory" and
                        bilingual_intents.first_top_flight_win(normal(s["answer"][lang]))]
                if len(wins) == 1:
                    story, intent = wins[0], "story"
            elif (
                pilot["member"][0] == "DED"
                and lang == "nl"
                and directed == "defining_victory"
                and (intent in {None, "aliases", "identity", "ground", "story", "gap"}
                     or intent == "last" and mentions(q, r"schiet\w* .*te binnen|vergeet\w* .*niet"))
                and not re.search(r"\b(?:18|19|20)\d{2}\b", q)
                and not mentions(q, r"segn\w*|doelpuntenmaker|tegen (?!wie\b)[a-z]+")
                and (not mentions(q, r"score|uitslag")
                     or mentions(q, r"historisch|springt.*uit|het belang|schiet\w* .*te binnen|vergeet\w* .*niet"))
            ):
                _, group, team = pilot["member"]
                named_opponents = [
                    club
                    for club in group["clubs"]
                    if club["id"] != team["id"]
                    and (normal(club["name"]) in q or normal(club["short"]) in q)
                ]
                if not named_opponents:
                    victories = [
                        s for s in pilot["stories"].values()
                        if s["topic"] == "defining_victory"
                        and bilingual_archive.SCORELINE.search(s["answer"]["nl"])
                    ]
                    if victories:
                        story, intent = min(
                            victories,
                            key=lambda s: (not s.get("overview"), s.get("era", 9999), s["id"]),
                        ), "story"
            elif (lang == "it" and intent in {None, "identity", "aliases", "ground"}
                  and bilingual_intents.asks_club_identity(q)
                  and not bilingual_identity.asks_about_another_club(q)
                  and not mentions(q, r"avversar\w*|contro|batt\w*|sconf\w*|preval\w*|vinse|vinto|super\w*|elimin\w*|allen\w*|giocava|segn\w*|rivale|rivali|derby")):
                story, intent = None, "identified_club"
            elif (lang == "en" and intent in {None, "identity", "aliases", "ground"}
                  and bilingual_intents.identify_from_clue(q)
                  and bilingual_intents.mentions(q, r"found\w*|formed|established|grew out|took its .*name|students|originat\w*")
                  and bilingual_archive.founding_clue(pilot, q, lang)):
                story, intent = None, "identified_club"
        # A supporter can ask for the team and its nickname without supplying a riddle.
        own_allegiance = bilingual_intents.mentions(q, r"fai il tifo|(?:chi|squadra|club) (?:tifi|sostieni)|"
                                                    r"who (?:do|did) you support|(?:team|club|side) do you (?:support|follow)")
        if pilot["member"][0] == "SA" and own_allegiance:
            story, archive_hit, intent = None, None, "identified_club"
        elif pilot["member"][0] == "SA" and bilingual_identity.is_clue_question(question, lang):
            identity_clue = bilingual_identity.resolve(pilot, question, lang)
            story, archive_hit = None, None
            intent = "identified_club" if identity_clue else "gap"
        elif pilot["member"][0] == "SA" and intent in {None, "identity", "identified_club", "aliases", "ground", "story"}:
            identity_clue = bilingual_identity.resolve(pilot, question, lang)
            if identity_clue:
                story, archive_hit, intent = None, None, "identified_club"
        elif pilot["member"][0] == "DED" and bilingual_identity.is_dutch_clue(question, lang):
            identity_clue = bilingual_identity.resolve(pilot, question, lang)
            story, archive_hit = None, None
            intent = "identified_club" if identity_clue else "gap"
        requested_day = bilingual_intents.observation_day(question)
        if (
            not intent
            and requested_day
            and requested_day.year == context.get("season")
            and bilingual_intents.mentions(q, bilingual_results.SCORE)
        ):
            intent = "last"
        if (
            not intent
            and receipt
            and bilingual_intents.mentions(
                q,
                r"are you sure|can you be certain|how certain|why do you say|sei sicur\w*|ne sei certo|estas segur\w*|seguro de eso|weet je dat zeker|hoe zeker",
            )
        ):
            intent = "explain_previous"
        if intent in ("ground", "identity", "aliases") and re.search(
            r"\b(?:former|old|previous|used to|before|prima di|precedente|antes|anterior|vroeger|voormalig|(?:18|19|20)\d{2})\b",
            temporal,
        ):
            intent = None
        if intent == "availability" and re.search(r"\b(?:19|20)\d{2}\b", q):
            intent = None
        present = re.search(
            r"\b(today|currently|right now|oggi|adesso|hoy|ahora|vandaag|momenteel)\b",
            q,
        )
        if (
            not intent
            and not directed
            and not restricted_fixture
            and bilingual_intents.result_request(q)
            and not bilingual_intents.mentions(q, r"finale?|semifinale?|coppa|cup|champions|europa|playoffs?|spareggio")
            and not re.search(r"\b(?:18|19|20)\d\d\b", q)
        ):
            intent = "last"
        if (not present or directed) and intent not in {
            "repeat",
            "follow",
            "dated_news",
            "forecast",
            "historical_results",
            "explain_previous",
            "identified_club",
        }:
            historical_year = re.search(r"\b(?:18|19|20)\d{2}\b", temporal)
            same_season = historical_year and int(historical_year[0]) in {
                context.get("season"),
                (context.get("season") or 0) + 1,
            }
            historical_table_gap = bool(
                intent == "table" and historical_year and not same_season
            )
            if historical_table_gap:
                year = historical_year[0]
                table_stories = []
                for candidate in pilot["stories"].values():
                    sources = [
                        supporter_history.EVIDENCE.get(ref, {}).get("source", {})
                        for ref in candidate["refs"]
                    ]
                    tables = [source.get("table") for source in sources if source.get("table")]
                    if not tables:
                        continue
                    row_text = " ".join(
                        source.get("passage", "")
                        for source in sources
                        if source.get("table")
                    )
                    if not re.search(r"\b" + re.escape(year) + r"\b", normal(row_text)):
                        continue
                    headers = {
                        normal(header.rsplit("/", 1)[-1])
                        for table in tables
                        for cell in table.get("cells", [])
                        for header in cell.get("headers", [])
                    }
                    needs = []
                    narrative_sources = [
                        source.get("passage", "")
                        for source in sources
                        if not source.get("table")
                    ]
                    if bilingual_intents.mentions(q, r"point\w*|punt\w*"):
                        margin_request = bilingual_intents.mentions(
                            q, r"margin|lead|ahead|voorsprong|voor(?:sprong)? op|afstand"
                        )
                        if any("points" in header for header in headers):
                            needs.append("points")
                        elif not margin_request or not re.search(
                            r"(?:\bpoint\w*\b|\bpunt\w*\b).{0,70}\b(?:ajax|afc ajax)\b|"
                            r"\b(?:ajax|afc ajax)\b.{0,70}(?:\bpoint\w*\b|\bpunt\w*\b)",
                            normal(" ".join(narrative_sources)),
                        ):
                            continue
                    if bilingual_intents.mentions(q, r"position|place|rank|positie|plek|klassering"):
                        needs.append("league result")
                    if bilingual_intents.mentions(q, r"cup|beker"):
                        needs.append("cup result")
                    if bilingual_intents.mentions(q, r"qualif\w*|placement in"):
                        needs.append("qualification to")
                    if needs and not all(
                        any(required in header for header in headers)
                        for required in needs
                    ):
                        continue
                    table_stories.append(candidate)
                if len(table_stories) == 1:
                    story = table_stories[0]
                    intent = "story"
                    historical_table_gap = False
            if (
                intent not in {"story", "gap"}
                and historical_year
                and not (
                    same_season
                    and intent
                    in {"last", "table", "form", "next", "availability", "news"}
                )
            ) or (
                (
                    intent in {"ground", "aliases", "identity"}
                    or (intent == "form" and "merg" in q)
                )
                and bilingual_archive.detailed_field(q)
            ):
                intent = None
            if not intent and not historical_table_gap:
                # Exact reviewed prompts were resolved above. For a precise field request the
                # original row can carry finer detail than the general reviewed story.
                if (
                    not directed
                    and bilingual_archive.detailed_field(q)
                    and not (
                        bilingual_intents.supporter_tradition(q) and not historical_year
                    )
                ):
                    archive_hit = bilingual_archive.search(pilot, question, lang)
                if lang == "nl" and directed == "legend" and re.fullmatch(
                    r"(?:vertel(?: eens)? over|noem|kies) een (?:voetbal)?speler (?:die|als) (?:voor (?:de |onze )?(?:fans|supporters) )?(?:een )?clubicoon(?: is| was)?", q
                ):
                    players = (
                        s for s in pilot["stories"].values()
                        if s["topic"] == "legend" and re.search(
                            r"\b(?:speler|spits|aanvoerder|keeper|voetballer|verdediger|middenvelder|scoorde|doelpunten|speelde)\b",
                            normal(s["answer"][lang] + " " + s["followup"][lang])
                        )
                    )
                    story = next(players, None)
                if directed == "defining_victory" and re.fullmatch(
                    r"(?:take me back to|tell me about|pick|name) (?:a|one) (?:defining |memorable )?(?:victory|win)(?: that changed things for (?:this|our) club)?", q
                ):
                    story = next((s for s in pilot["stories"].values() if s["topic"] == directed), None)
                if directed == "rivalry" and bilingual_intents.mentions(q, r"nome|name|riferisce|named"):
                    archive_hit = bilingual_archive.derby_namesake(pilot, q, lang) or archive_hit
                if not archive_hit and not story:
                    story = anchored_story(pilot, question, lang, directed)
                if not archive_hit and not story:
                    story = bilingual_hybrid.reviewed_choice(pilot, question, lang, directed)
                if archive_hit is None and story is None:
                    story, indexed_field = indexed_story(
                        pilot, question, lang, directed
                    )
                    if story is None:
                        story = find_story(pilot, q, lang)
                    if (
                        story
                        and not indexed_field
                        and not bilingual_archive.supports_detail(
                            pilot, story, question, lang
                        )
                    ):
                        story = None
                    if not story:
                        archive_hit = bilingual_archive.search(pilot, question, lang)
                if archive_hit:
                    intent = "archive"
                elif story:
                    intent = "story"
    # A concrete source request can name a different fact from the last turn.
    # Verify the figure against the selected passage before returning its link.
    proof_scope, proof = False, None
    if dutch_league and source_request and not exact_story:
        proof_scope, proof = reviewed_provenance(pilot, question, lang)
    if proof_scope:
        story, intent = proof, "story" if proof else "gap"
        archive_hit = historical_results = indexed_field = None
        historical_table_gap = False
    elif dutch_league and lang == "nl" and source_request and not exact_story:
        claim = re.search(
            r"\b(?:bewering|bewijs|vermeldt|terugvinden) dat ([^.!?]+)",
            question, re.I,
        )
        figures = set(re.findall(r"\b\d+\b", claim[1])) if claim else set()
        current = (archive_hit or {}).get("quote", "")
        if story and not archive_hit:
            current = story["answer"][lang] + " " + story["followup"][lang]
        if figures - set(re.findall(r"\b\d+\b", current)):
            detail = bilingual_archive.search(pilot, claim[1], lang) or {}
            quote_figures = set(re.findall(r"\b\d+\b", detail.get("quote", "")))
            archive_hit = detail if figures <= quote_figures else None
            story, intent = None, "archive" if archive_hit else "gap"
    elif dutch_league and lang == "en" and source_request and not exact_story:
        claim = re.search(r"\bclaim that ([^.!?]+)", question, re.I)
        if claim and bilingual_intents.mentions(normal(claim[1]), r"colou?rs?|shirts?|jersey"):
            figures = set(re.findall(r"\b(?:18|19|20)\d{2}\b", claim[1]))
            names = {normal(word) for word in bilingual_archive.CAP.findall(claim[1])}
            colours = set(normal(claim[1]).split()) & {"red", "white", "blue", "yellow", "green", "black", "orange", "purple"}
            if figures and names and colours:
                required = figures | names | colours
                story = next((
                    s for s in pilot["stories"].values() if s["topic"] == "identity"
                    and required <= set(normal(s["answer"][lang] + " " + s["followup"][lang]).split())
                ), None)
                archive_hit, intent = None, "story" if story else "gap"
    if (not exact_story and intent != "historical_results" and lang in {"en", "it"}
            and intent not in {"explain_previous", "follow", "repeat", "forecast", "identified_club"}
            and bilingual_archive.archival_detail_request(question)):
        detail = bilingual_archive.search(pilot, question, lang)
        if detail and "quote" in detail:
            story, intent, archive_hit = None, "archive", detail
    if story and not exact_story and not proof:
        query_decade = bilingual_archive.historical_decade(question)
        text = story[indexed_field or "answer"][lang]
        unsupported_score = bilingual_archive.needs_score(
            question
        ) and not bilingual_archive.SCORELINE.search(text)
        wrong_decade = not bilingual_archive.within_decade(text, query_decade)
        if unsupported_score or wrong_decade:
            archive_hit = bilingual_archive.search(pilot, question, lang)
            if archive_hit or wrong_decade:
                story = None
                intent = "archive" if archive_hit else "gap"
    # A bare request for provenance refers to the last grounded claim in this thread.
    if not intent and source_request:
        if receipt.get("sources"):
            intent = "explain_previous"
        elif bilingual_intents.provenance_followup(q):
            story = next(
                (s for s in pilot["stories"].values() if s["topic"] == "identity"), None
            )
            if story:
                intent = "story"
    copy = COPY[lang]
    mood, inputs = outlook(pilot, context, lang)
    facts = []
    focus = previous.get("research_focus")
    if intent in ("follow", "repeat"):
        story = pilot["stories"].get(focus)
        if previous.get("archive_hit") and pilot.get("archive"):
            archive_hit = previous["archive_hit"]
    archive_reply = None
    if archive_hit:
        archive_reply = bilingual_archive.respond(
            pilot, archive_hit, lang, continuation=intent == "follow"
        )
    if historical_results or intent == "historical_results":
        facts = historical_results or bilingual_results.query(pilot, question, lang)
        discussion = dict(language=lang)
    elif intent == "explain_previous" and receipt.get("sources"):
        discussion = dict(previous, language=lang)
        facts = citation_facts(receipt["sources"], lang)
    elif (
        intent in {"repeat", "follow"}
        and receipt.get("renderings")
        and not (archive_reply or story)
    ):
        discussion = dict(previous, language=lang)
        facts = receipt["renderings"].get(lang, [])
    elif archive_reply:
        fact, discussion = archive_reply
        facts = [fact]
    elif story:
        focus = story["id"]
        field = (
            "followup"
            if intent == "follow"
            or (intent == "repeat" and previous.get("field") == "followup")
            else "answer"
        )
        if intent == "repeat" and previous.get("field") == "both":
            field = "both"
        field = indexed_field or field
        facts = [
            dict(text=story[f][lang], refs=story["refs"])
            for f in (("answer", "followup") if field == "both" else (field,))
        ]
        rivalry_background = story["topic"] == "rivalry" and bilingual_intents.mentions(
            q, r"why|what makes .* (?:special|distinctive|significant)|background|tension\w*|origine?\w*|history|arose|behind|matter\w*|"
               r"perche|per quale motivo|nasce|nacque|radici|ragion\w*|waarom|achtergrond|spanning\w*|"
               r"ontstaan|beteken\w*|waar .*vandaan")
        if not exact_story and intent == "story" and (rivalry_background or story["topic"] in {
            "turning_point", "painful_defeat", "defining_victory", "tradition", "legend"
        }):
            # The opening identifies the event; its paired fact explains the result or the consequence.
            field = "both"
            facts = [
                dict(text=story[f][lang], refs=story["refs"])
                for f in ("answer", "followup")
            ]

        if (
            story["topic"] == "identity"
            and not exact_story
            and not (dutch_league and lang == "en" and source_request)
            and intent not in {"repeat", "follow"}
        ):
            team = pilot["member"][2]
            if normal(team["name"]) not in normal(facts[0]["text"]):
                facts.insert(
                    0, dict(text=team["name"] + ".", refs=[pilot["roster_ref"]])
                )
        discussion = dict(research_focus=focus, field=field, language=lang)
    else:
        discussion = dict(language=lang)
        if intent in ("identity", "identified_club", "aliases", "ground"):
            _, group, team = pilot["member"]
            if intent in ("identity", "identified_club", "aliases"):
                text = {
                    "en": "I support",
                    "it": "Tifo per",
                    "es": "Soy hincha de",
                    "nl": "Ik ben voor",
                }[lang]
                text = f"{text} {team['name']} · {group['competition']} {group['year']}/{str(group['year']+1)[-2:]}."
                facts = [dict(text=text, refs=[pilot["roster_ref"]])]
                official = list(
                    dict.fromkeys(
                        alias
                        for alias in (team["short"], team["initials"])
                        if alias and alias != team["name"]
                    )
                )
                if official:
                    label = {
                        "en": "Listed short names",
                        "it": "Nomi brevi in rosa",
                        "es": "Nombres cortos registrados",
                        "nl": "Geregistreerde korte namen",
                    }[lang]
                    facts.append(
                        dict(
                            text=label + " · " + ", ".join(official) + ".",
                            refs=[pilot["roster_ref"]],
                        )
                    )
                if intent == "aliases" and bilingual_intents.mentions(
                    q,
                    r"stands? for|spell\w*|full|complete|acron\w*|sigl\w*|estes[oa]|complet\w*|iniciales|volledig\w*|afkort\w*",
                ):
                    official_name = bilingual_archive.official_name(pilot, lang, "full")
                    if official_name:
                        facts.append(official_name)
                if club_name_question(q) or bilingual_intents.mentions(q, r"come (?:ci |vi |la |lo |li )?chiamano|come siete conosciuti|known as|what do (?:the |our )?(?:fans|supporters) call"):
                    nicknames = bilingual_archive.official_name(pilot, lang, "alias")
                    if nicknames:
                        facts.append(nicknames)
                if intent == "identified_club":
                    clue = identity_clue or bilingual_archive.founding_clue(pilot, q, lang)
                    if clue:
                        facts.append(clue)
                if pilot.get("aliases"):
                    choices = [
                        a for a in pilot["aliases"] if normal(a) != normal(team["name"])
                    ]
                    chosen = [
                        a for a in choices if f" {normal(a)} " in f" {q} "
                    ] or choices
                    if chosen:
                        label = {
                            "en": "Other names in our record",
                            "it": "Altri nomi registrati",
                            "es": "Otros nombres registrados",
                            "nl": "Andere geregistreerde namen",
                        }[lang]
                        names = chosen if intent == "aliases" else chosen[:2]
                        facts.append(
                            dict(
                                text=label + " · " + ", ".join(names) + ".",
                                refs=[pilot["identity_ref"]],
                            )
                        )
            elif team.get("venue"):
                label = {
                    "en": "Our home ground",
                    "it": "Il nostro stadio",
                    "es": "Nuestro estadio",
                    "nl": "Ons stadion",
                }[lang]
                facts = [
                    dict(text=f"{label} · {team['venue']}.", refs=[pilot["roster_ref"]])
                ]
                listing = bilingual_archive.ground_record(pilot, lang, team["venue"])
                if listing:
                    roster_label = "Stadio nella rosa stagionale" if lang == "it" else "Season roster ground"
                    facts = [dict(text=roster_label + " · " + team["venue"] + ".", refs=[pilot["roster_ref"]]), listing]
        elif intent == "mood":
            facts.append(dict(text=copy[mood], refs=[], opinion=True))
            facts.extend(dict(text=item["text"], refs=item["refs"]) for item in inputs)
        elif intent == "season_finish":
            years = {int(y) for y in re.findall(r"\b(?:18|19|20)\d{2}\b", q)}
            row = context.get("table_row")
            season = pilot["member"][1]["year"]
            if not row or years - {season, season + 1}:
                facts = [dict(text=NO_SNAPSHOT[lang], refs=[])]
            else:
                standings = table_fact(context, "position played", lang)
                facts = [standings]
                if row["playedGames"] < 2 * (len(pilot["member"][1]["clubs"]) - 1):
                    gap = (
                        "De eindpositie van dit seizoen is nog niet vastgesteld."
                        if lang == "nl" else "The final league position for this season is not known yet."
                    )
                    facts.insert(0, dict(text=gap, refs=standings["refs"]))
        elif intent == "forecast" and result_after_anchor:
            opponent_matches = context.get("named_opponent", last["opponent"]) == last["opponent"]
            gap = (
                "Ik heb geen geverifieerde uitslag voor de competitiewedstrijd daarna."
                if lang == "nl" else
                "I have no verified result for the league match after that one."
            )
            facts = [dict(text=gap, refs=[last["ref"]] if opponent_matches else [])]
            if opponent_matches:
                facts.append(fixture_fact(last, copy["last_label"]))
        elif intent in {"next", "forecast"}:
            game = context.get("next")
            if game and game["state"] == "Pre-match":
                facts = [
                    dict(
                        text=f"{copy['next_label']} · {game['home']} · {game['away']} · {game['local_date']} {game['local_time']}",
                        refs=[game["ref"]],
                    )
                ]
            if intent == "forecast":
                facts.append(
                    dict(text=FORECAST_GAP[lang], refs=[game["ref"]] if game else [])
                )
        elif intent in ("last", "form", "table", "news", "availability"):
            kinds = {
                "last": {"result"},
                "form": {"form"},
                "table": {"table"},
                "availability": {"availability"},
                "news": {"availability", "transfer", "manager", "leadership"},
            }[intent]
            if intent == "news" and q == normal(copy["news"][1]):
                kinds = {"availability"}
            selected = [item for item in inputs if item["kind"] in kinds]
            if kinds == {"availability"} and q not in {normal(s) for s in copy["news"]}:
                named = [
                    e
                    for e in pilot["news"]
                    if e["kind"] == "availability"
                    and any(
                        len(t) >= 3 and t in q.split()
                        for t in normal(e["subject"]).split()
                    )
                ]
                named_refs = {ref for e in named for ref in e["refs"]}
                _, _, team = pilot["member"]
                own = set(normal(team["name"] + " " + team["short"]).split())
                names_in_question = {
                    w
                    for term in bilingual_archive.CAP.findall(question)
                    for w in bilingual_archive.words(term)
                    if w not in STOP | bilingual_archive.STOP | own
                    and w != q.split()[0]
                }
                if named or names_in_question:
                    selected = [
                        item for item in selected if set(item["refs"]) & named_refs
                    ]
            facts = [dict(text=item["text"], refs=item["refs"]) for item in selected]
            if intent == "table":
                fact = table_fact(context, temporal, lang)
                stakes = bilingual_intents.mentions(
                    q,
                    r"stakes|mean\w*|qualif\w*|relegat\w*|chances|gap|lotta|significa\w*|distacco|retroce\w*|distancia|descens\w*|beteken\w*|verschil|degrad\w*",
                )
                if stakes and facts and not context.get("dated_observation"):
                    facts.append(
                        dict(text=STAKES[lang], refs=facts[0]["refs"], opinion=True)
                    )
                else:
                    facts = [fact]
            if intent == "last" and "dated_result" in context:
                game = context["dated_result"]
                label = {"it": "Risultato", "nl": "Uitslag"}.get(lang, "Result")
                facts = ([fixture_fact(game, label)] if game
                         else [dict(text=NO_SNAPSHOT[lang], refs=[])])
                if game and bilingual_intents.mentions(q, r"chi segn\w*|marcator\w*"):
                    facts.append(dict(text=bilingual_results.NO_SCORERS[lang], refs=[game["ref"]]))
            elif (
                intent == "last"
                and context.get("dated_observation", {}).get("kind") == "last"
            ):
                game = context["dated_observation"].get("game")
                facts = (
                    [fixture_fact(game, copy["last_label"])]
                    if game
                    else [dict(text=NO_SNAPSHOT[lang], refs=[])]
                )
            elif intent == "last" and (context.get("named_opponent") or context.get("ambiguous_pair")):
                game = context.get("named_result")
                facts = (
                    [fixture_fact(game, copy["last_label"])]
                    if game
                    else [dict(text=copy["no_result"], refs=[])]
                )
            if intent == "form" and facts:
                facts.append(dict(text=copy[mood], refs=[], opinion=True))
        elif intent == "dated_news":
            at = matchday.instant(context["as_of"])
            facts = [
                dict(text=e["published"][:10] + " · " + e["text"][lang], refs=e["refs"])
                for e in sorted(pilot["news"], key=news_order, reverse=True)
                if e["published"].startswith(report_date[0])
                and news_visible(e, at)
            ]
        elif lang == "en" and re.search(
            r"\b(draw|a point|our rivals|next fixture)\b", q
        ):
            legacy = matchday.response(context, question)
            facts = legacy["facts"]
        if not facts:
            key = (
                "no_news"
                if intent in ("news", "availability")
                else (
                    "no_result"
                    if intent == "last"
                    else "no_next" if intent == "next" else "gap"
                )
            )
            refs = []
            if intent in ("news", "availability", "dated_news"):
                bulletin_source = bulletin_register(pilot, context)
                refs.append(bulletin_source["ref"])
            facts = [dict(text=copy[key], refs=refs)]
    if not resolved and not matched_phrase:
        selected = None
        # Keep reviewed full-name, capacity and record answers with their structured evidence.
        precise = bilingual_intents.mentions(q, r"maggior scarto|punteggio piu largo|biggest win|largest victory|record victory|capienza|capacity")
        proven_identity = bool(identity_clue) or intent == "identified_club" and any(
            len(f["text"]) > 60 and not f["text"].startswith(("Altri nomi", "Other names"))
            for f in facts[1:]
        )
        roster_answer = any(pilot["roster_ref"] in f["refs"] for f in facts)
        direct_profile = roster_answer and (
            intent == "ground" or intent in {"aliases", "identity", "identified_club"} and (
                club_name_question(q) or own_allegiance
            )
        )
        reviewed = intent == "story" and story and (
            story["topic"] in {"identity", "rivalry"} or open_story_request(q)
        )
        wrong_rival = False
        if story and story["topic"] == "rivalry" and pilot["member"][0] == "SA":
            _, group, team = pilot["member"]
            requested_teams = matchday.mentioned_serie_a_ids(group, question) - {team["id"]}
            if requested_teams:
                story_text = " ".join([*story["answer"].values(), *story["followup"].values()])
                named_in_story = matchday.mentioned_serie_a_ids(group, story_text)
                wrong_rival = not requested_teams.issubset(named_in_story)
                reviewed = reviewed and not wrong_rival
        historic_derby = bilingual_archive.ordinal_derby(pilot, question, lang) if not precise else None
        projected_sales = (
            bilingual_intents.mentions(q, r"tickets?|ticket sales|attendance|bigliett\w*|affluenza|spettatori")
            and bilingual_intents.mentions(q, r"next|upcoming|future|will|prossim\w*|futur\w*|saranno|verranno")
            and bilingual_intents.mentions(q, r"how many|how much|number|total|estimate|forecast|quant\w*|totale|previsione|stima")
        )
        leg_scores = (bilingual_archive.two_leg_scores(pilot, question, lang)
                      if pilot["member"][0] == "SA" and not exact_story else None)
        if historical_table_gap:
            facts = [dict(text=copy["gap"], refs=[])]
            discussion, intent = dict(language=lang), "gap"
            story = archive_hit = None
        elif projected_sales:
            facts, discussion, intent = [dict(text=copy["gap"], refs=[])], dict(language=lang), "gap"
        elif historic_derby:
            selected = bilingual_archive.respond(pilot, historic_derby, lang)
        elif leg_scores:
            selected = leg_scores
        elif not historical_table_gap and not (precise or proven_identity or direct_profile or reviewed or bilingual_intents.first_top_flight_win(q)):
            selected = bilingual_evidence.historical_evidence(pilot, question, lang, facts, intent)
        if pilot["member"][0] == "SA" and not exact_story and intent in {None, "gap", "story", "archive"}:
            cited = ([selected[0]] if selected else []) + facts
            selected = bilingual_evidence.contrasting_match(pilot, question, lang, cited) or selected
        if wrong_rival and not selected:
            facts, discussion, intent = [dict(text=copy["gap"], refs=[])], dict(language=lang), "gap"
        if selected:
            fact, focus_data = selected
            if intent in {"identity", "identified_club"} and facts and pilot["roster_ref"] in facts[0]["refs"]:
                facts = [facts[0], fact]
            else:
                facts = [fact]
            discussion = focus_data
            intent = "story" if "research_focus" in discussion else "archive"
    margin = bilingual_archive.aggregate_margin(question, facts, lang)
    if margin:
        facts = [*facts, margin]
    if not resolved:
        if (
            intent not in ("repeat", "follow", "explain_previous")
            or "claim" not in discussion
        ):
            labels = source_labels(pilot, context, facts, {}, bulletin_source)
            claim = dict(intent=intent, sources=labels)
            if intent in {
                "last",
                "table",
                "mood",
                "form",
                "news",
                "availability",
                "next",
                "forecast",
                "dated_news",
                "ground",
                "identity",
                "aliases",
                "historical_results",
                "season_finish",
            }:
                other_lang = local if lang == "en" else "en"
                other = answer(
                    pilot, question, {}, context, resolved=(other_lang, intent)
                )
                claim["renderings"] = {lang: list(facts), other_lang: other["facts"]}
            discussion["claim"] = claim
        if source_request and intent != "explain_previous":
            facts.extend(citation_facts(discussion["claim"]["sources"], lang))
    return dict(
        response=" ".join(f["text"] for f in facts),
        facts=facts,
        mood=mood,
        opponent=None,
        discussion=discussion,
        inputs=inputs,
        state_sources=list(dict.fromkeys(r for i in inputs for r in i["refs"])),
        **({"bulletin_source": bulletin_source} if bulletin_source else {}),
    )


def diagnose(pilot, question, previous, context):
    """Inspect the production resolution path without writing a turn, logs or an answer key.

    Use the same season-scoped club, previous discussion and match context as the chat.
    Candidates are distinct immutable sources. The cited sources lead, followed by the
    actual consulted rankers in execution order. Each stage also preserves its own order.
    """
    trace = []
    token = bilingual_archive.RETRIEVAL_TRACE.set(trace)
    try:
        reply = answer(pilot, question, previous, context)
    finally:
        bilingual_archive.RETRIEVAL_TRACE.reset(token)
    selected = {}
    labels = reply["discussion"].get("claim", {}).get("sources", {})
    for fact in reply["facts"]:
        for ref in fact["refs"]:
            citation = supporter_history.EVIDENCE.get(ref, {}).get(
                "source"
            ) or labels.get(ref, {})
            selected.setdefault(
                ref,
                dict(ref=ref, stage="served", source=citation, extraction=fact["text"]),
            )
    candidates = dict(selected)
    for stage in trace:
        for row in stage["candidates"]:
            candidates.setdefault(row["ref"], row)
    return dict(
        selected_refs=list(selected),
        candidates=list(candidates.values())[:10],
        stages=trace,
    )
