"""Offline, club-scoped retrieval over attributed paragraphs from pinned page revisions."""

from collections import Counter
from contextvars import ContextVar
from functools import lru_cache
import gzip
import hashlib
import json
import math
import re
import unicodedata

from . import supporter_history

# A caller can inspect one already-authorized lookup without persisting queries or affecting concurrent chats.
RETRIEVAL_TRACE = ContextVar("supporter_retrieval_trace", default=None)


def record_stage(stage, candidates, reason=None):
    trace = RETRIEVAL_TRACE.get()
    if trace is None:
        return
    first = {}
    for candidate in candidates:
        first.setdefault(candidate["ref"], dict(candidate, stage=stage))
        if len(first) == 10:
            break
    trace.append(dict(stage=stage, candidates=list(first.values()), reason=reason))


def words(value):
    stripped = unicodedata.normalize("NFKD", value.casefold())
    return re.findall(
        r"[^\W_]+", "".join(c for c in stripped if not unicodedata.combining(c))
    )


# Function words and framing cues carry no evidence about which match or person is meant.
STOP = set("""
a an the and or at from for to of in on with their his as it this that what which where
when who why did does do was is are were had has have how much many can you your our
we us tell me about please name give called club team football soccer fan fans supporters
know according happened history historical describe story say there would could that
during by into its all across some than after before one played playing play any time
very actually exactly really detail details more specifically specifically tell explain would please remembered happened describe named original officially
que quien quienes cual cuales cuando donde por para porque como quien del la los las el
en a de una uno un sus su se es fue fueron era y con al sobre nos nuestro nuestra
club equipo futbol aficion hincha me puedes dime cuenta cuentame historia paso
chi cosa quale quali quando dove perche per di del della delle dello degli dei al alla
agli alle ai dalla dalle dagli nelle alle nel nella nello nei le gli il lo un una uno si tra fra da dal come che e i ci
nostro nostra calcio squadra tifosi raccontami storia puoi mi fu era stato ha
wat welk welke wanneer waar waarom wie hoe hoeveel welke door op van in bij de het en een
zijn was waren onze ons met die dit dat er als heeft aan over voor kon kun je me
mij mijn club ploeg supporters vertel geschiedenis gebeurde werd door om te uit
""".split())

STOP.update(
    words(
        "source sources citation cite cited proof evidence link url publisher published wikipedia according archive archived pinned record records official please explain provide checked exact reference document article fonte fonti citazione cita riferimento passaggio indicami registro fuente fuentes referencia enlace archivo verificado evidencia registro apunta indica bron bronnen verwijzing bewijs citeer archief geef passage artikel"
    )
)
# Query predicates share a vocabulary with section titles and body text in all four editions.
# Keep separate predicates for e.g. a stadium, its capacity and its designer.
PREDICATES = {
    "foundation": r"found(?:ed|ing|ation|ers?)|formation|formed|formazion\w*|costitui\w*|nacqu\w*|naci\w*|establish(?:ed|ment)|fonda\w*|fund(?:a\w*|o)|opricht\w*|opgericht|ontstond|gesticht",
    "mascot": r"mascots?|mascott[ea]s?|mascota|mascotte",
    "ownership": r"owner(?:s|ship)?|takeover|acqui[rs]\w*|acquist\w*|purchase\w*|bought|buy|propriet\w*|accionistas?|duen[oa]s?|overname|eigenaar",
    "scorer_record": r"topscor\w*|capocannonier\w*|pichichi|artillero",
    "capacity": r"capacity|seats?|seating|spectators?|capienza|posti|spettatori|aforo|capacidad|espectadores|capaciteit|toeschouwers|zitplaatsen",
    "stadium": r"stadiums?|stadia|grounds?|stadio|impianto|estadio|campo|stadion\w*|thuisbasis",
    "training": r"training|practice|allenament\w*|allenarsi|entren\w*|trainings\w*|oefencomplex",
    "crest": r"crest|badge|emblem\w*|logo|stemm\w*|escudo|wapen|clublogo",
    "colours": r"colou?rs?|stripes?|kit|shirts?|color[ei]s?|magli[ae]|camiset\w*|kleuren|shirt\w*|tenue",
    "anthem": r"anthem|song|hymn|compos\w*|inno|canzon\w*|himno|cancion|clublied|lied",
    "merger": r"merg\w*|amalgamat\w*|fusion\w*|fonder\w*|fusie|fuseer\w*",
    "architect": r"architect\w*|design(?:ed|er)?|grafico|illustrator\w*|disegn\w*|architett\w*|progett\w*|arquitect\w*|disen\w*|ontwerp\w*",
    "opening": r"inaugur\w*|opened|opening|apertur\w*|aperto|geopend",
    "renamed": r"renam\w*|ridenomin\w*|ribattezz\w*|renombr\w*|naamswijzig\w*|hernoemd",
    "captain": r"captain\w*|capitan\w*|aanvoerder\w*",
    "coach": r"managers?|coach(?:es|ed)?|allenator\w*|entrenador\w*|trainers?",
    "president": r"chairm[ae]n|presiden\w*|voorzitter\w*",
    "scorer": r"scor(?:ed|er|ers)|netted|segn\w*|marco|anoto|goleador\w*|doelpuntenmaker\w*|scoorde\w*",
    "relegation": r"relegat\w*|demot\w*|dropped|downgrad\w*|retroce\w*|descend\w*|descens\w*|degrad\w*",
    "promotion": r"promot\w*|promoss\w*|promoz\w*|ascend\w*|ascens\w*|promov\w*|gepromov\w*",
    "trophy": r"troph\w*|titl\w*|championship\w*|trofe\w*|tit[ou]l\w*|campionat\w*|kampioen\w*|landstitel\w*",
    "cup": r"cup|coppa|copa|beker",
    "defeat": r"lost|loss|setback|heartbreak|eliminat\w*|knocked|sconfitt\w*|perse|derrot\w*|perdio|verlies|verloor|nederlaag",
    "victory": r"won|beat|victor\w*|winn\w*|vittori\w*|vinse|gano|zege|gewonnen",
    "appearances": r"appearances?|caps|presenz\w*|partite|apariciones|partidos|optredens|interlands|wedstrijden",
    "playoff": r"playoffs?|playouts?|spareggi?o?|promotieduel\w*|nacompetitie|eliminatoria\w*|liguilla",
    "supporters": r"supporters?|ultras?|fanbase|tifos\w*|curva|aficion\w*|hincha\w*|pena\w*|aanhang|supportersgroep\w*",
    "record": r"record\w*|primat\w*|recordman",
    "protest": r"protest\w*|boycott\w*|scioper\w*|huelga|staking|verzet|opstand",
    "lead": r"lead(?:ing)?|led|advantage|overturn\w*|rimont\w*|vantaggio|ventaja|remont\w*|voorsprong|achterstand",
    "final": r"final[esi]?|finali|\w*finale|\w*finalen|\w*finales",
    "first": r"first|prim[aoe]|primer[oa]?|eerste",
    "rivalry": r"derb[yi]|rival\w*",
}
PREDICATES = {key: re.compile(value).fullmatch for key, value in PREDICATES.items()}
SLOTS = {
    "foundation",
    "capacity",
    "training",
    "crest",
    "colours",
    "anthem",
    "merger",
    "mascot",
    "ownership",
    "scorer_record",
    "architect",
    "opening",
    "renamed",
    "relegation",
    "promotion",
}
YEAR = re.compile(r"(?:18|19|20)\d\d").fullmatch
SPLIT = re.compile(r"(?<![A-Z]\.[A-Z]\.)(?<=[.!?])\s+(?=[A-ZÀ-Þ0-9“‘«])")
CAP = re.compile(r"\b[A-ZÀ-Þ][^\W_]{2,}\b")
CLARIFY = {
    "en": "I found several possible passages. Which person, opponent or season do you mean?",
    "it": "Ho trovato più passaggi possibili. Di quale persona, avversario o stagione parli?",
    "es": "Encontré varios pasajes posibles. ¿A qué persona, rival o temporada te refieres?",
    "nl": "Ik vind meerdere mogelijke passages. Welke persoon, tegenstander of welk seizoen bedoel je?",
}
NO_PARALLEL = {
    "en": "I can reopen the original passage. I haven't verified the same detail in English.",
    "it": "Posso mostrarti il passo originale. Non ho verificato lo stesso dettaglio in italiano.",
    "es": "Puedo mostrarte el pasaje original. No he verificado ese mismo detalle en español.",
    "nl": "Ik kan de oorspronkelijke passage laten zien. Ik heb dit detail niet in het Nederlands bevestigd.",
}
CAPACITY_CONFLICT = {
    "en": "The saved passages give different capacities. Which period or stand do you mean?",
    "it": "I passi conservati indicano capienze diverse. Di quale periodo o tribuna parli?",
    "es": "Los pasajes guardados dan aforos distintos. ¿A qué época o grada te refieres?",
    "nl": "De bronnen geven verschillende capaciteiten. Welke periode of tribune bedoel je?",
}
SEATS = re.compile(
    r"\b(\d{1,3}(?:[\s.,]\d{3})+|\d{4,6})[\s\u200b-]*(?:seats?|spectators?|posti|spettatori|espectadores|localidades|plazas|toeschouwers|zitplaatsen)\b",
    re.I,
)
PRESENT = re.compile(
    r"\b(?:currently|presently|today|attualmente|oggi|actualmente|hoy|momenteel|tegenwoordig)\b",
    re.I,
)

# A stadium listing supplies its total at capture. Qualifiers outside this vocabulary
# (a date, an away allocation, another venue, etc.) must go through passage retrieval.
CAPACITY_FRAMING = set("""
how many what is are the does do have has a an of at in our its there s
quanti quante qual quale e la lo il l ha ci sono di del dello nostro nostra
cual es la del tiene el cuantos cuantas caben en nuestro
hoeveel wat is de het van heeft er in ons onze
""".split())
LISTED_SEATS = re.compile(
    r"\(\s*(\d+(?:[ .,]\d{3})*)\s+(?:circa\s+)?(?:posti|seats|asientos|zitplaatsen)\s*\)", re.I
)
PRESENT_CAPACITY = re.compile(
    r"\b(?:has a (?:seating )?capacity of|ha una capienza di|la capienza (?:dello stadio )?è di)\b", re.I
)
STADIUM_LISTING = {
    "en": "Archived stadium listing", "it": "Scheda storica dello stadio",
    "es": "Ficha archivada del estadio", "nl": "Gearchiveerde stadiongegevens",
}


FOUNDING = {
    "en": "Foundation",
    "it": "Fondazione",
    "es": "Fundación",
    "nl": "Oprichting",
}


@lru_cache(maxsize=16384)
def predicate(word):
    return next((key for key, matches in PREDICATES.items() if matches(word)), None)


def features(value):
    tokens = set(words(value))
    result = tokens | {"@" + p for w in tokens if (p := predicate(w))}
    record = bool(tokens & {"record", "records", "most", "leading", "primato", "primatista",
                            "miglior", "massimo", "piu", "highest", "best", "top", "absolute", "assoluto"})
    if record:
        if tokens & {"goals", "goalscorer", "goalscorers", "scorer", "gol", "reti", "marcatore"}:
            result.add("@scorer_record")
        if "@appearances" in result:
            result.add("@appearance_record")
    return result


def infobox_field(section):
    if section.startswith("Infobox / "):
        return next((predicate(w) for w in words(section) if predicate(w)), None)
    return None


def historical_decade(question):
    q = " ".join(words(question))
    digit = re.search(r"\b((?:18|19|20)\d0)(?:s|er|erjaren)\b", q)
    if digit:
        return int(digit[1])
    number = re.search(r"\b(?:anni|anos|jaren|the)\s+(\d0)(?:s)?\b", q)
    if number:
        return 1900 + int(number[1])
    for year, names in enumerate(
        (
            "twenties venti veinte twintig",
            "thirties trenta treinta dertig",
            "forties quaranta cuarenta veertig",
            "fifties cinquanta cincuenta vijftig",
            "sixties sessanta sesenta zestig",
            "seventies settanta setenta zeventig",
            "eighties ottanta ochenta tachtig",
            "nineties novanta noventa negentig",
        ),
        2,
    ):
        if set(names.split()) & set(q.split()):
            return 1900 + year * 10
    return None


def within_decade(text, decade):
    if not decade:
        return True
    return (
        any(decade <= int(w) < decade + 10 for w in words(text) if YEAR(w))
        or historical_decade(text) == decade
    )


def needs_score(question):
    return bool(
        re.search(
            r"\b(?:scoreline|final score|the score|punteggio|marcador|eindstand|uitslag)\b",
            " ".join(words(question)),
        )
    )


SCORELINE = re.compile(
    r"(?<![\d/-])(?:[0-9]|1[0-9])\s*[–—−:\-]\s*(?:[0-9]|1[0-9])(?![\d/-])"
)
AGGREGATE_SCOPE = (
    r"aggregate|over (?:the )?(?:two|both) legs|across (?:the )?(?:two|both) legs|"
    r"complessiv[oa]|andata e ritorno|(?:marcador|resultado) global|en el global|"
    r"over (?:twee|beide) (?:wedstrijden|duels)|(?:totale|gezamenlijke) (?:uitslag|score)"
)
AGGREGATE_MARGIN = re.compile(
    r"\b(?:margin|goal difference|by how many(?: goals)?|how many goals (?:separated|were the difference)|"
    r"margine|scarto|differenza reti|di quant[ie] (?:gol|reti)|margen|por cuantos goles|"
    r"diferencia de goles|doelpuntenverschil|marge|met hoeveel doelpunten)\b"
)
AGGREGATE_MARGIN_TEXT = {
    "en": ("The aggregate margin was {n} goal.", "The aggregate margin was {n} goals."),
    "it": ("Lo scarto complessivo fu di {n} gol.", "Lo scarto complessivo fu di {n} gol."),
    "es": ("La diferencia en el global fue de {n} gol.", "La diferencia en el global fue de {n} goles."),
    "nl": ("Het verschil over beide wedstrijden was {n} doelpunt.", "Het verschil over beide wedstrijden was {n} doelpunten."),
}


def aggregate_scores(text):
    """Bind the aggregate marker to its adjacent score rather than to nearby leg scores."""
    scores = set()
    for match in SCORELINE.finditer(text):
        before = " ".join(words(text[:match.start()]))
        after = " ".join(words(text[match.end():]))
        if re.search(rf"\b(?:{AGGREGATE_SCOPE})(?: (?:score|result|of|di|was|is|de|van)){{0,3}}$", before) or re.match(
            rf"(?:on |per )?(?:{AGGREGATE_SCOPE})\b", after
        ):
            scores.add(tuple(map(int, re.findall(r"\d+", match[0]))))
    return scores


def aggregate_margin(question, facts, lang):
    """Derive a requested margin only from one aggregate score supported by a pinned citation."""
    query = " ".join(words(question))
    if not AGGREGATE_MARGIN.search(query) or not re.search(rf"\b(?:{AGGREGATE_SCOPE})\b", query):
        return None
    reported = [(score, fact["refs"]) for fact in facts if not fact.get("opinion") for score in aggregate_scores(fact["text"])]
    scores = {score for score, _ in reported}
    if len(scores) != 1:
        return None
    (score,) = scores
    refs = []
    for _, candidates in reported:
        for ref in candidates:
            source = supporter_history.EVIDENCE.get(ref, {}).get("source", {})
            if ref not in refs and score in aggregate_scores(source.get("passage", "")):
                refs.append(ref)
    if not refs:
        return None
    margin = abs(score[0] - score[1])
    text = AGGREGATE_MARGIN_TEXT[lang][margin != 1].format(n=margin)
    return dict(text=text, refs=refs)


NATIONAL = set(
    words(
        "English Italian Dutch Spanish European inglese italiano olandese spagnolo europeo ingles italiano neerlandes espanol europea engelse italiaanse nederlandse spaanse europese"
    )
)


class ClubArchive:
    def __init__(self, pages):
        self.rows = {}
        self.frequency = {}
        self.counts = Counter()
        for page in pages:
            meta = page["meta"]
            lang = meta["language"]
            freq = self.frequency.setdefault(lang, Counter())
            for key, section, body in page["rows"]:
                labels = features(section + " " + meta["title"])
                content = features(body)
                row = (meta, section, body, labels, content)
                self.rows[key] = row
                freq.update(labels | content)
                self.counts[lang] += 1

    def listed_capacity(self, question, lang, club_words, identity):
        tokens = set(words(question))
        if not any(predicate(w) == "capacity" for w in tokens):
            return None
        venue_terms = {w for w in tokens - CAPACITY_FRAMING - club_words
                       if predicate(w) not in {"capacity", "stadium"}}
        matches = []
        for key, (meta, section, body, _, _) in self.rows.items():
            source_lang = meta["language"]
            if (not section.startswith("Infobox / ") or infobox_field(section) != "stadium"
                    or meta["title"] != identity["titles"].get(source_lang)
                    or meta["revision"] != identity.get("revisions", {}).get(source_lang)):
                continue
            figures = list(LISTED_SEATS.finditer(body))
            if len(figures) != 1:
                continue
            seats = figures[0]
            if venue_terms <= set(words(body[:seats.start()])):
                count = int(re.sub(r"\D", "", seats[1]))
                matches.append((key, count, source_lang))
        if not matches:
            return None
        matches.sort(key=lambda m: m[2] != lang)
        first, count, source_lang = matches[0]
        conflict = next((k for k, n, _ in matches if n != count), None)
        body = self.rows[first][2]
        conflict = conflict or self.capacity_conflict(first, body, source_lang)
        if RETRIEVAL_TRACE.get() is not None:
            candidates = []
            for key in ([first, conflict] if conflict else [first]):
                ref, citation = self.citation(key)
                candidates.append(dict(ref=ref, source=citation, extraction=self.rows[key][2]))
            record_stage("stadium-listing", candidates)
        if conflict:
            return {"clarify": [first, conflict], "conflict": "capacity"}
        return {"id": first, "quote": body, "stadium_listing": True}

    def club_record(self, question, lang):
        """Prefer explicit club-wide records over individual seasons or national-team records."""
        q = " ".join(words(question))
        if not re.search(r"\b(?:di sempre|record assolut[oi]|all time|miglior marcatore|most appearances|leading goalscorer|record di presenze)\b", q):
            return None
        if re.search(r"\b(?:serie [abcd]|coppa|cup|european|estero|stranier\w*|nazional\w*|season|stagione|(?:18|19|20)\d{2})\b", q):
            return None
        goals = bool(re.search(r"\b(?:gol|reti|marcator\w*|cannonier\w*|goals?|goalscorer|scorer)\b", q))
        appearances = bool(re.search(r"\b(?:presenze|appearances)\b", q))
        if goals == appearances:
            return None
        measure = r"(?:gol|reti|marcatur\w*|marcator\w*|cannonier\w*|goals?\w*|scorer)" if goals else r"(?:presenze|apparizioni|appearances)"
        superlative = r"(?:record\w*|primat\w*|miglior|piu|maggior|leading|most|all time|top)"
        pattern = re.compile(rf"\b(?:{measure}\b.{{0,36}}\b{superlative}|{superlative}\b.{{0,48}}\b{measure})\b")
        choices = []
        for key, (meta, section, body, _, _) in self.rows.items():
            if meta["language"] != lang or not re.search(r"statisti|individual record", section, re.I):
                continue
            for i, sentence in enumerate(SPLIT.split(body)):
                clause = " ".join(words(sentence)).split(" invece ")[0]
                if not pattern.search(clause) or not re.search(r"\b\d+\b", clause):
                    continue
                if re.search(r"\b(?:european|europee|serie a|nazionale|azzurro|foreign|stranier\w*|non italian\w*|nei campionati)\b", clause[:pattern.search(clause).end() + 24]):
                    continue
                score = int(bool(re.search(r"record assoluto|all time|record di marcature|piu presenze|primato di reti|recordman", clause)))
                choices.append((score, "individual" in section.lower(), -i, -len(sentence), key, sentence))
        if choices:
            *_, key, sentence = max(choices)
            return {"id": key, "quote": sentence}
        return None

    def candidate(self, question, lang, ignore, opponents):
        freq = self.frequency.get(lang)
        if not freq:
            record_stage("archive:" + lang, (), "no_sources_in_language")
            return None
        record = self.club_record(question, lang)
        if record:
            if RETRIEVAL_TRACE.get() is not None:
                ref, source = self.citation(record["id"])
                record_stage("club-record:" + lang, [dict(ref=ref, source=source, extraction=record["quote"])])
            return record
        raw = words(question)
        specific = set(raw) - STOP - ignore
        years = {w for w in raw if YEAR(w)}
        decade = historical_decade(question)
        require_score = needs_score(question)
        cues = {"@" + p for w in specific if (p := predicate(w))}
        # Italian player records often describe representing the club as wearing its shirt.
        cues.update(features(question) & {"@scorer_record", "@appearance_record"})
        if ("@scorer_record" in cues or "@appearance_record" in cues) and re.search(r"\bcon la maglia\b", " ".join(raw)):
            cues.discard("@colours")
        named = {
            w
            for term in CAP.findall(question)
            for w in words(term)
            if w in specific and w != raw[0] and len(w) > 2 and not predicate(w)
        }
        phrase = " " + " ".join(raw) + " "
        for team in opponents:
            if " " + team + " " in phrase:
                named.update(set(team.split()) - ignore - STOP)
        # Require all named entities in the matching record, including unknown names.
        detailed = bool(years or decade or named or cues & {"@" + x for x in SLOTS})
        observed = {w for w in specific if len(w) > 2 and freq[w] and not predicate(w)}
        n = self.counts[lang]
        rare = {w for w in observed if freq[w] <= max(2, n * 0.075)}
        if not detailed and not (len(rare) >= 2 or (rare and cues)):
            record_stage("archive:" + lang, (), "no_discriminating_terms")
            return None
        required = years | named
        if "@merger" in cues and re.search(
            r"\b(?:to form|formed|creation|origin|creazione|creacion)\b", phrase
        ):
            cues.add("@foundation")
        date_foundation = "@foundation" in cues and bool(
            re.search(
                r"\b(?:when|date|year|quando|anno|fecha|cuando|ano|wanneer|jaar|datum)\b",
                phrase,
            )
        )
        terms = observed | {c for c in cues if freq[c]} | years | named
        person_query = bool(re.match(r"(?:who|chi|quien|wie)\b", " ".join(raw)))
        determine_architect = "@architect" in cues and person_query
        need_quantity = (
            bool(
                re.match(
                    r"(?:how many|how much|quant[ioa]|cuant[oa]s?|hoeveel)\b",
                    " ".join(raw),
                )
            )
            or "@capacity" in cues
        )
        need_date = date_foundation or bool(
            re.match(r"(?:when|quando|cuando|wanneer)\b", " ".join(raw))
        )
        if not terms or any(not freq[t] for t in required):
            record_stage("archive:" + lang, (), "missing_entity_or_date")
            return None
        weights = {t: 1 + math.log((n + 1) / (freq[t] + 1)) for t in terms}
        ranked = []
        for key, (meta, section, body, labels, content) in self.rows.items():
            if meta["language"] != lang or required - (labels | content):
                continue
            if not within_decade(section + " " + body, decade):
                continue
            field = infobox_field(section)
            if section.startswith("Infobox / ") and not (
                field == "foundation" and date_foundation
            ):
                continue
            if field == "foundation" and date_foundation and not required and not rare:
                ranked.append((1000, key, body))
                continue
            matches = terms & (labels | content)
            # Terms describing the requested detail must be present; a year alone is insufficient.
            strongest = cues & {
                "@" + x for x in SLOTS | {"scorer", "captain", "coach", "president"}
            }
            if strongest - matches or not (rare & matches or named or (cues & matches)):
                continue
            chunks = SPLIT.split(body)
            options = [(s, False) for s in chunks]
            options += [(a + " " + b, True) for a, b in zip(chunks, chunks[1:])]
            # A source can introduce the subject and give the requested value two sentences later.
            # Only admit that wider window if the short extracts cannot carry the same evidence.
            options += [
                (" ".join(chunks[i : i + 3]), 2) for i in range(len(chunks) - 2)
            ]
            best = None
            for quote, pair in options:
                f = features(quote)
                overlap = terms & f
                if required - (f | labels) or strongest - (f | labels):
                    continue
                if require_score and not SCORELINE.search(quote):
                    continue
                if not within_decade(section + " " + quote, decade):
                    continue
                if need_date and not any(YEAR(w) for w in f):
                    continue
                if need_quantity and not re.search(
                    r"\d|\b(?:one|two|three|four|five|ten|dos|tres|due|tre|twee|drie)\b",
                    quote,
                    re.I,
                ):
                    continue
                if determine_architect and not re.search(
                    r"(?:design\w* by|responsible for the design|architect\w*|"
                    r"(?:progettat|disegnat)\w* (?:da|dall)|illustrator\w*|grafico|architett\w*|"
                    r"diseñad\w* por|arquitect\w*|ontworp|ontworpen door)",
                    quote,
                    re.I,
                ):
                    continue
                has_specific_detail = bool(named or cues & {"@scorer_record", "@appearance_record"})
                if not overlap or (rare and not has_specific_detail and not (rare & (f | labels))):
                    continue
                weight = sum(weights[t] for t in terms & labels) * 0.65
                weight += sum(weights[t] for t in overlap)
                if weight < 2.4 or sum(weights[t] for t in matches) < 0.56 * sum(
                    weights.values()
                ):
                    continue
                score = weight - (1.2 * pair) - len(quote) * 0.0003
                if "@ownership" in cues and re.search(r"\b(?:azioni|propriet[àa]|owner|ownership|shares|sold|bought)\b", quote, re.I):
                    score += 1.0
                if best is None or score > best[0]:
                    best = (score, key, quote)
            if best:
                ranked.append(best)
        ranked.sort(reverse=True)
        if RETRIEVAL_TRACE.get() is not None:

            def candidate_rows():
                for score, key, quote in ranked:
                    ref, citation = self.citation(key)
                    yield dict(ref=ref, source=citation, extraction=quote, score=score)

            record_stage("archive:" + lang, candidate_rows())
        if not ranked:
            return None
        top = ranked[0]
        if "@capacity" in cues and not years:
            conflict = self.capacity_conflict(top[1], top[2], lang)
            if conflict:
                return {"clarify": [top[1], conflict], "conflict": "capacity"}
        if len(ranked) > 1 and top[0] - ranked[1][0] < 0.3 and top[2] != ranked[1][2]:
            return {"clarify": [top[1], ranked[1][1]]}
        return {"id": top[1], "quote": top[2], "date_foundation": date_foundation}

    def capacity_conflict(self, key, quote, lang):
        """Two present-tense figures on the same club page need a date or venue."""

        def capacity(text):
            match = SEATS.search(text)
            return int(re.sub(r"\D", "", match[1])) if match else None

        first = capacity(quote)
        row = self.rows[key]
        if first is None or not (row[1] == "Lead" or row[1].startswith("Infobox / ") or PRESENT.search(quote)):
            return None
        for other, (meta, section, body, _, terms) in self.rows.items():
            if other == key or meta != row[0] or "@capacity" not in terms:
                continue
            if section != "Lead" and "@stadium" not in features(section):
                continue
            for sentence in SPLIT.split(body):
                value = capacity(sentence)
                describes_listing = row[1].startswith("Infobox / ") and PRESENT_CAPACITY.search(sentence)
                if value and value != first and (PRESENT.search(sentence) or describes_listing):
                    return other
        return None

    def citation(self, key):
        meta, section, body, _, _ = self.rows[key]
        citation = dict(meta, id=key, section=section, passage=body)
        data = json.dumps(
            citation, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        ref = "history-eu-" + hashlib.sha256(data).hexdigest()
        return ref, citation

    def source(self, key):
        ref, citation = self.citation(key)
        supporter_history.EVIDENCE[ref] = dict(ref=ref, source=citation)
        return ref


@lru_cache(maxsize=4)
def load(path, stamp):
    return json.loads(gzip.decompress(path.read_bytes()))


@lru_cache(maxsize=64)
def index(path, stamp, team):
    return ClubArchive(load(path, stamp).get(team, ()))


def search(pilot, question, lang):
    binding = pilot.get("archive")
    if not binding:
        return None
    archive = index(*binding)
    _, group, club = pilot["member"]
    ignore = set(words(club["name"] + " " + club["short"] + " " + club["initials"]))
    if pilot.get("club_pages"):
        listing = archive.listed_capacity(question, lang, ignore, pilot["club_pages"])
        if listing:
            return listing
    opponents = (
        " ".join(words(c["short"])) for c in group["clubs"] if c["id"] != club["id"]
    )
    opponents = list(opponents)
    hit = archive.candidate(question, lang, ignore, opponents)
    if hit:
        return hit
    # Names, dates and explicitly requested numerical match details can be compared across editions.
    if needs_score(question) and (
        re.search(r"(?:18|19|20)\d\d", question) or len(CAP.findall(question)) >= 2
    ):
        other = "en" if lang != "en" else pilot["language"]
        hit = archive.candidate(question, other, ignore, opponents)
        if hit and "quote" in hit and SCORELINE.search(hit["quote"]):
            return dict(hit, cross_language_score=True)
    return None


# Origin clues sometimes describe two events (the first club and a later refounding).
# Preserve both source passages when one cannot substantiate the whole identification.
ITALIAN_ORIGIN = re.compile(
    r"\b(?:fondat|rifondat|nacque|nato |nata |nascita|diede vita|costituit|"
    r"vide la luce|iniziativa di|nuova societ[àa]|originari|formatosi)",
    re.I,
)
IDENTITY_FRAMING = set(words(
    "società squadra calcio club parliamo parlando sarebbe tuo tua rappresenti tifoso "
    "nuovo nuova gruppo iniziativa nata nato origini originario originaria fondata "
    "nacque fondato football foot ball anno anni oggi primo prima quale dilettanti grazie due nuova sportiva"
))


ENGLISH_ORIGIN = re.compile(
    r"\b(?:re-?)?(?:founded|formed|established|incorporated)|\bearly founders?\b|"
    r"\boriginal(?:ly)? (?:called|named)|\btook its name|\bwas named after", re.I
)


def origin_evidence(archive, question, lang):
    terms = set(words(question)) - STOP - IDENTITY_FRAMING
    years = {w for w in terms if YEAR(w)}
    if lang == "en":
        terms -= set("early start take took grew originally group formed founded which again beginning named first".split())
    origin_pattern = ENGLISH_ORIGIN if lang == "en" else ITALIAN_ORIGIN
    freq = archive.frequency.get(lang, {})
    limit = max(3, archive.counts[lang] * 0.20)
    anchors = {w for w in terms - years if len(w) > 2 and 0 < freq.get(w, 0) <= limit}
    if not anchors:
        return None
    options = []
    for key, (meta, section, body, _, _) in archive.rows.items():
        if meta["language"] != lang or section.startswith("Infobox / "):
            continue
        # A legal designation such as S.S.D. can appear in the middle of a name.
        for sentence in re.split(r"(?<![A-Z]\.[A-Z]\.)(?<=[.!?])\s+(?=[A-ZÀ-Þ0-9“‘«])", body):
            origin = origin_pattern.search(sentence)
            if not origin:
                continue
            # A timeline, club crest or company list can mention a different foundation.
            history = section == "Lead" or section.startswith(("Storia", "History"))
            if not history and re.search(r"tifoseria|supporters?|ultras?", section, re.I):
                continue
            if not history and not re.search(r"\b(?:nata|nato|fondat[oaie])\b.{0,60}\b(?:18|19|20)\d{2}\b", sentence, re.I):
                continue
            tokens = set(words(sentence))
            matched = anchors & tokens
            # A year embedded in a legal club name is not a founding date.
            dates = {y for y in years & tokens if re.search(
                r"\b(?:nel|del|in|of|year|anno|[a-zà-ÿ]+(?:embre|ennaio|ebbraio|arzo|prile|aggio|iugno|uglio|gosto|obre|uary|arch|pril|ay|une|uly|ugust|ember|ober))\s+"
                + y + r"\b", sentence, re.I
            ) or years == {w for w in tokens if YEAR(w)}}
            if not (matched or dates):
                continue
            score = sum(math.log((archive.counts[lang] + 1) / (freq[w] + 1)) for w in matched)
            options.append((score, len(dates), history, -len(sentence), key, sentence, dates))
    named = [opt for opt in options if opt[0] > 0]
    if not named:
        return None
    best = max(named, key=lambda opt: (bool(years and years <= opt[-1]), opt[:5]))
    selected = [best]
    missing = years - best[-1]
    if missing:
        dated = [opt for opt in options if opt[-1] >= missing]
        if not dated:
            return None
        selected.append(max(dated, key=lambda opt: (opt[2], opt[0], opt[3])))
    return dict(text=" ".join(o[5] for o in selected), refs=list(dict.fromkeys(archive.source(o[4]) for o in selected)))


def founding_clue(pilot, question, lang):
    if lang == "en" and pilot.get("archive"):
        return origin_evidence(index(*pilot["archive"]), question, lang)
    if not pilot.get("archive") or not re.search(r"fond|nasc|nacqu|nat[oaie]\b|origin|lice[oa]|student|\b(?:18|19|20)\d{2}\b", question):
        return None
    archive = index(*pilot["archive"])
    if lang == "it":
        clue = origin_evidence(archive, question, lang)
        if clue and "fusione" not in clue["text"].lower():
            return clue
    terms = set(words(question)) - STOP
    years = {w for w in terms if YEAR(w)}
    choices = []
    for key, (meta, section, body, _, _) in archive.rows.items():
        if meta["language"] != lang:
            continue
        for sentence in SPLIT.split(body):
            if not re.search(r"fondat|fondazion|nacque|diede vita|venne costituit", sentence, re.I):
                continue
            tokens = set(words(sentence))
            if years - tokens or not (terms & tokens):
                continue
            choices.append((not years or years == {t for t in tokens if YEAR(t)}, len(terms & tokens), section == "Lead", -len(sentence), key, sentence))
    if choices:
        *_, key, sentence = max(choices)
        refs = [archive.source(key)]
        if lang == "it" and "fusione" in sentence.lower():
            dates = set(re.findall(r"\b(?:18|19)\d{2}\b", sentence))
            for other_key, (meta, _, body, _, _) in archive.rows.items():
                if meta["language"] != "en":
                    continue
                for line in SPLIT.split(body):
                    if not dates.intersection(words(line)) or "founded" not in line.lower():
                        continue
                    parents = re.search(r"merger of (?:the )?(?:[\w-]+ )*?clubs ([A-Z][^.;,]+ and [A-Z][^.;,]+)[.;,]", line)
                    if parents:
                        sentence += " Le società che si unirono furono " + parents[1].replace(" and ", " e ", 1) + "."
                        refs.append(archive.source(other_key))
                        return dict(text=sentence, refs=refs)
        return dict(text=sentence, refs=refs)
    return None


def two_leg_scores(pilot, question, lang):
    """Read both leg scores when the passage identifies the opponent and the return leg."""
    if lang not in {"en", "it"} or not pilot.get("archive"):
        return None
    q = " ".join(words(question))
    if not re.search(r"\b(?:scores|scorelines|punteggi|risultati)\b", q) or not re.search(
        r"\b(?:legs|play ?offs?|play ?outs?|andata|ritorno|spareggi?)\b", q
    ):
        return None
    opponent = re.search(
        r"\b(?i:against|versus|contro)\s+(?:(?i:the|la|il|lo)\s+)?"
        r"([A-ZÀ-Þ][^\W\d_]+(?:\s+[A-ZÀ-Þ][^\W\d_]+)*)", question
    )
    if not opponent or re.search(r"\b(?:next|will|future|prossim\w*|futur\w*)\b", q):
        return None
    name = " ".join(words(opponent[1]))
    years = {int(w) for w in words(question) if YEAR(w)}
    playoff = bool(re.search(r"\b(?:play ?offs?|play ?outs?|spareggi?)\b", q))
    competitions = re.findall(r"\bserie [abcd]\d?\b|\b(?:champions league|europa league|coppa italia)\b", q)
    db = index(*pilot["archive"])
    choices = []
    for key, (meta, section, body, _, terms) in db.rows.items():
        if meta["language"] not in {"it", "en"} or not set(name.split()) <= terms:
            continue
        context = " ".join(words(section + " " + body))
        if playoff and not re.search(r"\b(?:play ?offs?|play ?outs?|spareggi?)\b", context):
            continue
        dates = {int(w) for w in context.split() if YEAR(w)}
        for start, end in re.findall(r"\b((?:18|19|20)\d\d)[–/-](\d\d)\b", body):
            if (int(start) + 1) % 100 == int(end):
                dates.add(int(start) + 1)
        if years - dates or any(comp not in context for comp in competitions):
            continue
        for line in SPLIT.split(body):
            scores = list(SCORELINE.finditer(line))
            if len(scores) != 2 or " " + name + " " not in " " + " ".join(words(line)) + " ":
                continue
            between = " ".join(words(line[scores[0].end():scores[1].start()]))
            # A sentence can start with a first-round tie and end with the
            # aggregate score of a different tie. Bind the second score to its leg.
            if re.search(r"\b(?:ritorno|return leg|second leg)\b(?: \w+){0,6}$", between):
                values = tuple("–".join(re.findall(r"\d+", s[0])) for s in scores)
                choices.append((meta["language"] == lang, key, line, values))
    if len({item[3] for item in choices}) != 1:
        return None
    _, key, line, (first, second) = max(choices)
    if lang == "en":
        text = f"Against {opponent[1]}, the first leg finished {first} and the return leg finished {second}."
    else:
        text = f"Contro {opponent[1]}, l’andata finì {first} e il ritorno {second}."
    return dict(text=text, refs=[db.source(key)]), dict(language=lang, archive_hit=dict(id=key, quote=line))


def ordinal_derby(pilot, question, lang):
    """Find explicit first/last meetings in the requested competition and rivalry."""
    if not pilot.get("archive") or lang not in {"it", "en"}:
        return None
    q = " ".join(words(question))
    first = bool(re.search(r"\b(?:first|prim[oa])\b", q))
    last = bool(re.search(r"\b(?:last|latest|most recent|ultim[oa]|piu recente)\b", q))
    if first == last or not re.search(r"\b(?:derby|stracittadina)\b", q):
        return None
    ordinal = re.compile(r"\b(?:first|prim[oa])\b" if first else r"\b(?:last|latest|most recent|ultim[oa]|piu recente)\b")
    divisions = (r"serie a|massima serie|top (?:division|flight)", r"serie b|seconda serie|second division", r"serie c", r"coppa italia")
    scope = next((d for d in divisions if re.search(r"\b(?:" + d + r")\b", q)), None)
    names = {w for cap in CAP.findall(question) for w in words(cap) if w not in STOP and w not in {"serie", "coppa", "italia", "derby", words(question)[0]}}
    archive = index(*pilot["archive"])
    found = []
    for key, (meta, section, body, _, content) in archive.rows.items():
        if meta["language"] != lang or not re.search(r"rival|derby", section, re.I) or names - content:
            continue
        previous = ""
        for sentence in SPLIT.split(body):
            current = " ".join(words(sentence))
            meeting = "derby" in current or re.search(r"\b(?:first|last) one\b", current) and "derby" in previous
            if meeting and ordinal.search(current) and any(YEAR(w) for w in current.split()):
                context = current if "derby" in current else previous + " " + current
                if scope and not re.search(r"\b(?:" + scope + r")\b", context):
                    previous = current
                    continue
                if not scope and re.search(r"\b(?:first derby played in|primo derby .*giocato nella|ultimo derby giocato in)\b", current):
                    previous = current
                    continue
                wants_score = bool(re.search(r"\b(?:score|scoreline|punteggio|risultato)\b", q))
                if not wants_score or SCORELINE.search(sentence):
                    found.append((key, sentence))
            previous = current
    if len(found) == 1:
        key, quote = found[0]
        if RETRIEVAL_TRACE.get() is not None:
            ref, source = archive.citation(key)
            record_stage("rivalry-history", [dict(ref=ref, source=source, extraction=quote)])
        return dict(id=key, quote=quote)
    return None


def derby_namesake(pilot, question, lang):
    """Reopen the original-language rivalry account explaining the named derby."""
    if (not pilot.get("archive") or not re.search(r"nome|name|riferisce|refer", question)
            or not re.search(r"riferisce|origine|perche|refer|where.*name|named after", question)):
        return None
    archive = index(*pilot["archive"])
    for key, (meta, section, body, _, _) in archive.rows.items():
        if meta["language"] != lang or not re.search(r"rival", section, re.I):
            continue
        for sentence in SPLIT.split(body):
            if not re.search(r"derby.*(?:per la|rifer|deriv)|name of the derby refers", sentence, re.I):
                continue
            names = {w for w in words(sentence) if len(w) > 4 and w in words(question)} - STOP - {"derby", "riferisce", "refers"}
            if names:
                return dict(id=key, quote=sentence)
    return None


def ground_record(pilot, lang, roster_name):
    if lang not in ("it", "en") or not pilot.get("archive") or not pilot.get("club_pages"):
        return None
    archive = index(*pilot["archive"])
    identity = pilot["club_pages"]
    labels = {"it": "Stadio nella scheda del club", "en": "Club profile ground"}
    names = []
    refs = []
    for preferred in (lang, "it" if lang == "en" else "en"):
        for key, (meta, section, body, _, _) in archive.rows.items():
            if (meta["language"] != preferred or infobox_field(section) != "stadium"
                    or meta["title"] != identity["titles"].get(preferred)
                    or meta["revision"] != identity["revisions"].get(preferred)):
                continue
            value = re.sub(r"\s*\([\d., ]+ (?:circa )?posti\)\s*$", "", body.partition("|")[2]).strip()
            if value and (not names or not set(words(value)) <= set(words(names[0]))):
                names.append(value)
                refs.append(archive.source(key))
            break
    if not names or all(set(words(n)) <= set(words(roster_name)) for n in names):
        return None
    return dict(text=labels[lang] + " · " + " / ".join(names) + ".", refs=refs)


def archival_detail_request(question):
    """Explicit properties that a generic club, supporter or latest-match reply cannot supply."""
    q = " ".join(words(question))
    if re.search(r"\b(?:today|latest|next|current|oggi|prossim\w*|ieri|last night)\b", q):
        return False
    return bool(re.search(
        r"\b(?:all time|record assolut[oi]|maggior scarto|punteggio piu largo|who designed|"
        r"chi ha disegnato|chi disegno|who bought|chi acquisto|cambiato nome|"
        r"gemellaggi|crowd size|stand .*dedicated|capienza|capacity|"
        r"inno ufficiale|settlement|treble)\b", q
    ) or (re.match(r"quando|when", q) and re.search(r"\b(?:colours?|colors?|shirts?|maglia|maglie|divisa|strisce)\b", q)) or re.search(
        r"\b(?:official|ufficial\w*|original|originari\w*)\b.*\b(?:anthem|inno|badge|crest|stemma)\b", q
    ))


def official_name(pilot, lang, kind):
    if not pilot.get("archive"):
        return None
    archive = index(*pilot["archive"])
    allowed = {
        "full": {"full name", "nombre", "nombre completo", "volledige naam"},
        "alias": {"nicknames", "nickname s", "soprannomi", "apodo s", "bijnaam"},
    }[kind]
    for target in (lang, "en", pilot["language"]):
        for key, (meta, section, body, _, _) in archive.rows.items():
            if (
                meta["language"] == target
                and section.startswith("Infobox / ")
                and " ".join(words(section[10:])) in allowed
            ):
                return dict(
                    text=body.partition("|")[2].strip() or body,
                    refs=[archive.source(key)],
                )
    return None


def detailed_field(question):
    return any(predicate(w) in SLOTS for w in words(question))


def supports_detail(pilot, story, question, lang):
    team = pilot["member"][2]
    ignore = set(words(team["name"] + " " + team["short"]))
    q = words(question)
    names = {
        w
        for term in CAP.findall(question)
        for w in words(term)
        if w not in STOP | ignore and w != q[0] and not predicate(w)
    }
    required = names | {w for w in q if YEAR(w)}
    requested = {"@" + p for w in q if (p := predicate(w)) in SLOTS}
    answered = features(story["answer"][lang])
    if (required | requested) - answered:
        return False
    # A bare year also appears in unrelated club history. Require another piece of the
    # question to be supported by the answer itself before treating it as an event match.
    if any(YEAR(w) for w in q):
        substance = features(question) - STOP - ignore - required
        return bool(substance & answered)
    return True


DESIGNER = re.compile(
    r"(?i:designed by|disegnat[oa] (?:da|dalla)|progettat[oa] (?:da|dalla)|"
    r"diseñad[oa] por|ontworpen door)\s+"
    r"([A-ZÀ-Þ][\w’'-]*(?:\s+[A-ZÀ-Þ][\w’'-]*){0,4})"
)


def parallel_designer(archive, row, hit, lang):
    """A literal named credit can be aligned when its predicate and object also agree."""
    credit = DESIGNER.search(hit["quote"])
    if not credit:
        return None
    roles = features(hit["quote"]) & {
        "@mascot",
        "@crest",
        "@stadium",
        "@anthem",
        "@training",
    }
    if not roles:
        return None
    actor = words(credit[1])
    objects = {
        w
        for term in CAP.findall(hit["quote"])
        for w in words(term)
        if w not in actor and w not in STOP and w not in words(row[0]["title"])
    }
    for key, (meta, _, body, _, content) in archive.rows.items():
        if meta["language"] != lang or not roles <= content:
            continue
        for sentence in SPLIT.split(body):
            other = DESIGNER.search(sentence)
            if other and words(other[1]) == actor and objects & features(sentence):
                return key, sentence
    return None


def respond(pilot, hit, lang, continuation=False):
    archive = index(*pilot["archive"])
    if hit.get("clarify"):
        refs = [archive.source(k) for k in hit["clarify"]]
        text = (
            CAPACITY_CONFLICT[lang]
            if hit.get("conflict") == "capacity"
            else CLARIFY[lang]
        )
        return dict(text=text, refs=refs), dict(language=lang)
    key = hit["id"]
    row = archive.rows.get(key)
    current_ref = archive.source(key) if row else None
    original_ref = hit.get("original_ref") or current_ref
    if original_ref is None:
        return None
    if original_ref != current_ref:
        text = hit["quote"] if hit.get("source_language") == lang else NO_PARALLEL[lang]
        return dict(text=text, refs=[original_ref]), dict(
            language=lang, archive_hit=hit
        )
    same_language = row[0]["language"] == lang
    refs = [original_ref]
    quote = hit["quote"]
    if same_language and continuation:
        remainder = row[2].partition(quote)[2].strip()
        if remainder:
            quote = SPLIT.split(remainder)[0]
            hit = dict(hit, quote=quote)
        else:
            quote = {
                "en": "That's all the detail this passage gives.",
                "it": "Questo è tutto ciò che dice il passo.",
                "es": "Ese es todo el detalle que da el pasaje.",
                "nl": "Meer details geeft deze passage niet.",
            }[lang]
    if not same_language:
        # Only align a structured fact logically identified by its field and literal value.
        # The overlapping year is the only precision guaranteed by both page editions.
        quote = NO_PARALLEL[lang]
        if hit.get("stadium_listing"):
            quote = f"{STADIUM_LISTING[lang]} · {row[2]} ({row[0]['language']})."
        literal = (
            SCORELINE.search(hit["quote"]) if hit.get("cross_language_score") else None
        )
        if literal:
            label = {
                "en": "Recorded score",
                "it": "Punteggio registrato",
                "es": "Marcador registrado",
                "nl": "Geregistreerde uitslag",
            }[lang]
            quote = f"{label} · {literal[0]}. “{hit['quote']}” ({row[0]['language']})."
        parallel = parallel_designer(archive, row, hit, lang)
        if parallel:
            other_key, quote = parallel
            refs.append(archive.source(other_key))
        elif hit.get("date_foundation") and infobox_field(row[1]) == "foundation":
            original_years = {w for w in words(row[2]) if YEAR(w)}
            for other_key, (meta, section, body, _, _) in archive.rows.items():
                if meta["language"] != lang or infobox_field(section) != "foundation":
                    continue
                years = original_years & {w for w in words(body) if YEAR(w)}
                if len(years) == 1:
                    quote = FOUNDING[lang] + " · " + next(iter(years)) + "."
                    refs.append(archive.source(other_key))
                    break
    discussion = dict(
        language=lang,
        archive_hit=dict(
            hit, original_ref=original_ref, source_language=row[0]["language"]
        ),
    )
    return dict(text=quote, refs=refs), discussion
