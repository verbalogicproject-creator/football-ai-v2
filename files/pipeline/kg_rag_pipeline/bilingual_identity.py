"""Find the requested identity clues in the club's own reviewed stories and page."""
import math
import re
from collections import Counter

from . import bilingual_archive as archive, bilingual_intents

FRAMING = set(archive.words("""
give identify identifying name name's naming tell called club clubs team side soccer football
games now today modern currently here looking thinking talking am describing describe refers refer
it it's original originally began under history early started life means meaning popular known
goes by nicknamed nickname names supporters uses use comes come was were born founded formed
founded foundation years wears colours colors called along also together find out would this its
his own now date from got gets took chosen place one what team your me whose shares sometimes
badge crest emblem stemma
football society first named colors colours and wears wearing nicknames choose founded refounded got mind describing described have clues roots going back
club squadra societa formazione chiami chiamano chiama colore colori chiamata detto detta detti soprannome
soprannomi prende nascita fondata fondato nata nato oggi detta come quale parlando tratta sai sapresti
sono qual dire nome calcio suoi sue portano appartiene chiamare rappresenti anche nome era origini originario questi indizi sta sto stai descrivo descrivendo pensando parlo riconosci vecchio detto anche tua
"""))
EN_ID = re.compile(r"\b(?:which|what) (?:is (?:the )?)?(?:serie a |[a-z]{3,} )?(?:club|team|side)\b|\b(?:identify|name|guess) (?:the |this |that |our |my )?(?:football )?(?:team|side|club)\b|\bwho (?:are (?:they|we)|is (?:it|that)|am i (?:thinking|talking)|could (?:it|that) be)\b|\bwhat s (?:the |this )?(?:football )?club called")
IT_ID = re.compile(r"\b(?:quale|che) (?:societa|club|squadra|formazione)\b|\bqual e (?:il|la) (?:squadra|club|societa)\b|\b(?:di chi|di quale) si tratta\b|\b(?:come si chiama|nome de(?:l|lla)) (?:la |il )?(?:squadra|club|societa)\b|\b(?:indovina|identifica) (?:il|la) (?:squadra|club|societa)\b")
# These forms identify a club by clues without an explicit “which club?”.
EN_RIDDLE = re.compile(
    r"\b(?:i (?:m|am) (?:describing|thinking of)|who (?:am i (?:describing|thinking of)|"
    r"have i (?:described|got in mind))|whose (?:club|team|colou?rs|crest|badge|shirt)|"
    r"which (?:side|team) am i describing|who are (?:we|they)|what team are we)\b"
)
NL_ID = re.compile(
    r"\b(?:welke|wat is|wat voor) (?:[a-z]{3,} )?(?:voetbal)?(?:club|ploeg|team)\b|"
    r"\bvan welke (?:club|ploeg|team)\b|\bvoor welke club\b"
)
NL_RIDDLE = re.compile(
    r"\b(?:ik denk aan|ik beschrijf|wie beschrijf ik|mijn aanwijzingen zijn|"
    r"welke club bedoel ik|over welke club heb(?:ben)? (?:ik|we|wij) het|"
    r"welke club zijn (?:we|wij)|van welke club zijn deze kenmerken)\b"
)
IT_RIDDLE = re.compile(
    r"\b(?:ti (?:sto descrivendo|descrivo)|sto pensando (?:a|ai|alla)|chi sto descrivendo|"
    r"di chi (?:parlo|sto parlando)|(?:mi )?riconosci la squadra|i miei indizi sono|"
    r"chi siamo|come ci chiamiamo|di quale squadra facciamo parte|"
    r"la nostra squadra|il nostro club|(?:noi )?abbiamo vinto|siamo nat[ei]|noi vincemmo)\b"
)
OTHER = re.compile(r"\b(?:opponents?|against|which rival|rivals?|defeated|knocked|eliminated|beat|beaten|scored|won|winners?|overtook|currently leads|table|standings|manager|coach|avversar\w*|rival\w*|contro|sconf\w*|elimin\w*|batt[eu]\w*|vinse|vinto|segno|precede|classifica|allena\w*)\b")
ORIGIN = re.compile(r"\b(?:re ?found\w*|re ?form\w*|establish\w*|named|nicknamed|merg\w*|formed|colou?rs?|badge|crest|shirts?|fond\w*|rifond\w*|denomina\w*|nacque|nascita|costitui\w*|soprannom\w*|color\w*|simbolo|magli[ae]|stemma)\b")
NUMBER_VALUES = {
    "zero": "0", "one": "1", "first": "1", "uno": "1", "una": "1", "primo": "1", "prima": "1",
    "two": "2", "second": "2", "due": "2", "secondo": "2", "seconda": "2",
    "three": "3", "third": "3", "tre": "3", "terzo": "3", "terza": "3",
    "four": "4", "fourth": "4", "quattro": "4", "quarto": "4", "quarta": "4",
    "five": "5", "fifth": "5", "cinque": "5", "quinto": "5", "quinta": "5",
    "six": "6", "sixth": "6", "sei": "6", "sesto": "6", "sesta": "6",
    "seven": "7", "seventh": "7", "sette": "7", "settimo": "7", "settima": "7",
    "eight": "8", "eighth": "8", "otto": "8", "ottavo": "8", "ottava": "8",
    "nine": "9", "ninth": "9", "nove": "9", "nono": "9", "nona": "9",
    "ten": "10", "tenth": "10", "dieci": "10", "decimo": "10", "decima": "10",
    "eleven": "11", "eleventh": "11", "undici": "11", "undicesimo": "11", "undicesima": "11",
    "twelve": "12", "twelfth": "12", "dodici": "12", "dodicesimo": "12", "dodicesima": "12",
    "thirteen": "13", "thirteenth": "13", "tredici": "13", "tredicesimo": "13", "tredicesima": "13",
    "fourteen": "14", "fourteenth": "14", "quattordici": "14", "quattordicesimo": "14", "quattordicesima": "14",
    "fifteen": "15", "fifteenth": "15", "quindici": "15", "quindicesimo": "15", "quindicesima": "15",
    "sixteen": "16", "sixteenth": "16", "sedici": "16", "sedicesimo": "16", "sedicesima": "16",
    "seventeen": "17", "seventeenth": "17", "diciassette": "17", "diciassettesimo": "17", "diciassettesima": "17",
    "eighteen": "18", "eighteenth": "18", "diciotto": "18", "diciottesimo": "18", "diciottesima": "18",
    "nineteen": "19", "nineteenth": "19", "diciannove": "19", "diciannovesimo": "19", "diciannovesima": "19",
    "twenty": "20", "twentieth": "20", "venti": "20", "ventesimo": "20", "ventesima": "20",
}


SPORTING_NUMBER_TERMS = re.compile(
    r"\b(?:title\w*|league|champion\w*|cup|coppa|troph\w*|scudett\w*|"
    r"titoli|campionat\w*|trofe\w*|final\w*|tournament\w*)\b"
)


def sporting_number_claims(text):
    tokens = archive.words(text)
    result = set()
    for i, token in enumerate(tokens):
        if token not in NUMBER_VALUES and not token.isdigit():
            continue
        nearby = " ".join(tokens[max(0, i - 3):i + 4])
        if SPORTING_NUMBER_TERMS.search(nearby):
            result.add(NUMBER_VALUES.get(token, token))
    return result

def is_dutch_clue(question, lang):
    if lang not in {"en", "nl"}:
        return False
    q = norm(question)
    framing = EN_ID if lang == "en" else NL_ID
    riddle = EN_RIDDLE if lang == "en" else NL_RIDDLE
    dutch_origin = (r"opricht\w*|opgericht|ontsta\w*|ontstond|voortgekom\w*|voortkomen|fusie|fuseer\w*|samengegaan|"
                    r"begon onder|heette|bijnam\w*|kleuren|tenue|geschiedenis")
    return bool(
        (riddle.search(q) or framing.search(q) and (lang == "nl" or bilingual_intents.asks_club_identity(q)))
        and re.search(ORIGIN.pattern + "|" + dutch_origin, q)
    )

def norm(text):
    return " ".join(archive.words(text))

def asks_about_another_club(q):
    direct_opponent = re.search(
        r"\b(?:which|what) (?:football )?(?:club|team|side) (?:did|does|do|had|has|have)\b"
        r".*\b(?:defeat\w*|beat\w*|fac(?:e|ed)|play(?:ed)?|eliminat\w*|knock\w*|meet|met|overcom\w*)\b|"
        r"\b(?:con|contro) (?:quale|che) (?:squadra|club|societa|formazione)\b|"
        r"\b(?:which|what|who) (?:opponent|rival) (?:did|does|do)\b|"
        r"\b(?:quale|che) avversari\w* (?:ha|hanno|ebbe|ebbero)\b", q)
    if direct_opponent:
        return True
    if OTHER.search(q):
        # A club named as the grammatical subject is an identity clue; a club
        # asked for as the object of an opponent question remains out of scope.
        identity_subject = re.search(
            r"\b(?:our|my) (?:club|team|side) (?:has |have |had )?(?:won|beat|"
            r"defeated|claimed|lifted|took|became|was)\b|"
            r"\bwe (?:won|beat|defeated|claimed|lifted|took|became)\b|"
            r"\b(?:club|team|side) (?:that|which|who) (?:won|beat|defeated|"
            r"claimed|lifted|took|became)\b|"
            r"\b(?:il|la|nostro|nostra) (?:club|squadra|formazione) "
            r"(?:che )?(?:vinse|ha vinto|vinci\w*|batt\w*|conquist\w*|divenne|era)\b|"
            r"\bnoi (?:vincemmo|abbiamo vinto|vincemmo|conquistammo)\b|"
            r"\b(?:club|squadra|formazione) che (?:vinse|ha vinto|conquist\w*|"
            r"batt\w*|divenne)\b", q)
        if not identity_subject:
            return True
    return False


def is_clue_question(question, lang):
    """Recognize a club-identification riddle that must be supported by its clues."""
    if lang not in {"en", "it"}:
        return False
    q = norm(question)
    explicit = (EN_ID if lang == "en" else IT_ID).search(q)
    informal = (EN_RIDDLE if lang == "en" else IT_RIDDLE).search(q)
    if not (explicit or informal):
        return False
    if asks_about_another_club(q) and not informal:
        return False
    facts = re.search(
        r"\b(?:found\w*|formed|established|born|refound\w*|reform\w*|"
        r"colour\w*|color\w*|shirt\w*|kit|crest|badge|nickname\w*|"
        r"fond\w*|nasc\w*|costituit\w*|rifond\w*|magli\w*|"
        r"soprannom\w*|stemma|mascott\w*|mascotte|foundation|history|origini|year|"
        r"titles?|league|cup|troph\w*|honou?rs?|champion\w*|continental|won|beat|"
        r"scudett\w*|titoli|coppa|trofe\w*|campionat\w*|vinse|vinto|conquist\w*)\b",
        q,
    )
    names = [name for name in archive.CAP.findall(question)
             if norm(name) not in {"which", "what", "who", "quale", "quali", "chi"}]
    dates = re.search(r"\b(?:18|19|20)\d{2}\b", q)
    return bool(facts or dates or names)

def resolve(pilot, question, lang):
    code = pilot["member"][0]
    if lang not in ({"en", "it"} if code == "SA" else {"en", "nl"} if code == "DED" else set()) or not pilot.get("archive"):
        return None
    q = norm(question)
    explicit = (EN_ID if lang == "en" else NL_ID if lang == "nl" else IT_ID).search(q)
    informal = (EN_RIDDLE if lang == "en" else NL_RIDDLE if lang == "nl" else IT_RIDDLE).search(q)
    if not (explicit or informal) or asks_about_another_club(q) and not informal:
        return None
    team = pilot["member"][2]
    requested = {w for w in q.split() if len(w) > 2} - FRAMING - archive.STOP
    requested -= {word for word in archive.words(team["name"] + " " + team["short"]) if not word.isdigit()}
    years = {w for w in requested if re.fullmatch(r"(?:1[5-9]|20)\d\d", w)}
    if not requested - years:
        return None
    named = {norm(w) for w in archive.CAP.findall(question)} & requested - {
        q.split()[0], "which", "what", "who", "quale", "che", "quali", "chi", "welke", "onze",
    }
    # Preserve the legacy multi-source foundation account, including the named
    # predecessors or distinct dates in refounding questions.
    origin = re.search(r"\b(?:founded|refounded|formed|born|founding|established|fondat\w*|nasc\w*|nacqu\w*|nat[oa]|costituit\w*)\b", q)
    restart = re.search(r"\b(?:ripart\w*|ricominc\w*|rifond\w*|restart\w*|refound\w*)\b", q)
    if (origin or restart) and not sporting_number_claims(q):
        historical = archive.founding_clue(pilot, q, lang)
        if historical:
            supplied = set(archive.words(historical["text"]))
            non_year_clues = requested - years
            supported_non_year = non_year_clues & supplied
            historical_match = (
                restart and named and years and (named | years) <= supplied
                or (requested - supplied) <= years
                or (
                    not informal
                    and years
                    and years <= supplied
                    and not re.search(
                        r"composer|compositor\w*|name of|named after|prende il nome|named for",
                        q,
                    )
                    and not re.search(
                        r"nickname|nicknamed|colo[u]?rs?|griffin|simbol\w*|"
                        r"soprannom\w*|maglia|mascot|known as|goes by|also",
                        q,
                    )
                )
            )
            if supported_non_year and historical_match:
                return historical
    corpus = archive.index(*pilot["archive"])
    options = []
    for s in pilot["stories"].values():
        if s["topic"] != "identity":
            continue
        options.append((s["answer"][lang], tuple(s["refs"]), 1.4))
        options.append((s["answer"][lang] + " " + s["followup"][lang], tuple(s["refs"]), 1.3))
    # Club-page sections define identity. Source rows for games and other clubs
    # can mention exactly the same cities, colours and years by coincidence.
    identity = pilot.get("club_pages", {})
    title = identity.get("titles", {}).get(lang)
    revision = identity.get("revisions", {}).get(lang)
    for key, (meta, section, body, _, _) in corpus.rows.items():
        if meta["language"] != lang or (title and meta["title"] != title) or (revision and meta["revision"] != revision):
            continue
        heading = norm(section)
        leading = section == "Lead"
        identity_section = re.search(r"nickname|soprannom|colour|colors|colori|names?\b|denominazion|simbol|symbols|fondazion|foundation|founding|origini|crest|stemma", heading)
        history = heading.startswith(("history", "storia", "historie", "geschiedenis", "infobox founded",
                                      "infobox fondazione", "infobox opgericht"))
        if not (leading or identity_section or history):
            continue
        for sentence in re.split(r"(?<![A-Z]\.[A-Z]\.)(?<=[.!?])\s+(?=[A-ZÀ-Þ0-9“‘«])", body):
            text = sentence.strip()
            if len(text) > 570 or len(text)<12:
                continue
            if not (leading or identity_section or ORIGIN.search(norm(text))):
                continue
            options.append((text, key, 1.1 if leading or identity_section else 1.0))
    if not options:
        return None
    entries = []
    for text, ref, weight in options:
        words = set(archive.words(text))
        hits = words & requested
        if lang == "en":
            hits.update(w for w in requested if len(w) > 3 and w + "s" in words)
        elif lang == "nl":
            # Dutch place adjectives can add -se to the name of the place.
            hits.update(w for w in named if len(w) > 5 and w.endswith("se") and w[:-2] in words)
        entries.append((text, ref, weight, hits))
    counts = Counter(t for _,_,_,hits in entries for t in hits)
    distinctive = {t for t in requested if counts[t]}
    claimed_numbers = sporting_number_claims(q)
    supported_numbers = set().union(*(sporting_number_claims(text) for text, _, _, _ in entries))
    if claimed_numbers - supported_numbers:
        return None
    colours = requested & set("blue black white red yellow green purple maroon pink grey navy bianco nera nero bianche rosso rossa giallo verde viola granata azzurro blu rosa".split())
    if not distinctive or (years | colours) - distinctive:
        return None
    if named - distinctive:
        return None
    # A name, date or two independent matching words anchors an identification.
    if not years and not named and len(distinctive)<2:
        return None
    weights = {t: math.log1p(len(entries)/counts[t]) for t in distinctive}
    refs, sentences = [], []
    uncovered = set(distinctive)
    for _ in range(2):
        required = uncovered & (years | named | colours)
        ranked = [(len(hits & required), sum(weights[w] for w in hits & uncovered)*quality, -len(text), text, ref, hits)
                  for text,ref,quality,hits in entries if hits & uncovered and text not in sentences]
        if not ranked:
            break
        _, score, _, text, ref, hits = max(ranked, key=lambda r: r[:4])
        if sentences and score < 2.5 and not hits & (years | named | colours):
            break
        sentences.append(text)
        refs.extend([corpus.source(ref)] if isinstance(ref,str) else ref)
        uncovered -= hits
    if not sentences or uncovered & (years | named | colours):
        return None
    answer = " ".join(sentences)
    if norm(team["short"]) not in norm(answer):
        answer = team["name"] + ". " + answer
    return dict(text=answer, refs=list(dict.fromkeys(refs)))
