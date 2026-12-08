"""Choose an evidence-backed example for a supporter who asks for an open historical story."""
import re

from . import bilingual_archive as archive
from . import matchday, supporter_history
from .bilingual_intents import mentions, predictive

CHOICE = (
    r"look\w*|mention|recommend|provide|indicate|pick|choose|give me|name (?:one|a)|tell (?:me|us)|take (?:me|us) back|think of|"
    r"walk (?:me|us) through|share|describe|recount|remember|recall|example|"
    r"which|what|how|one|a|an|any|"
    r"scegli\w*|indic\w*|raccont\w*|ricord\w*|descriv\w*|dimmi|fammi|citami|"
    r"quale|quali|qual e|che cosa|cita|nomina|parlami|un|uno|una|"
    r"noem|vertel|kies|welk|welke|beschrijf|herinner|geschiedenis"
)
HISTORY = (
    r"histor\w*|past|ever|memorable|remember\w*|unforgettable|folklore|"
    r"defining|famous|significant|important|stand\w* out|worth celebrat\w*|"
    r"noteworthy|reputation|slipped away|what .*cost|at stake|still .*painful|history|stor\w*|passato|dimentic\w*|posta in palio|significativ\w*|epic\w*|fondamental\w*|importantissimo|importan\w*|decisiv\w*|memorabil\w*|ricord\w*|"
    r"indimenticabil\w*|lasciato il segno|rimast\w*|traguard\w*|"
    r"geschiedenis|historisch|historische|memorabel\w*|belangrijk\w*|"
    r"legendarisch|beroemd\w*|onvergetelijk\w*|hoogtepunt\w*|bijgebleven|blijft .*bij|vroeger|ooit"
)
TOPICS = {
    "painful_defeat": r"defeats?|loss(?:es)?|losing|lost|setbacks?|heartbreak\w*|knockout blow|near miss(?:es)?|missed out|missed promotion|fell short|falling short|failed to advance|knocked out|eliminat\w*|playoff defeat|relegat\w*|dropped out|sconfitt\w*|retroces\w*|discesa|declass\w*|delusion\w*|batost\w*|disfatt\w*|amarezz\w*|eliminazion\w*|tegenslag\w*|nederlaag\w*|verlies\w*|uitgeschakeld",
    "defining_victory": r"victor(?:y|ies|ious)|wins?|won|triumph\w*|winning|success(?:es)?|silverware|high point|famous result|giorno di gloria|notte di gloria|troph(?:y|ies)|title|vittori\w*|success[oi]|trionf\w*|vint[aoei]|vincente|trofe\w*|impresa|bekerwinst|bekerzege|bekerfinale|bekerwedstrijd|wonnen|zege\w*|overwinning\w*|prijs\w*|kampioen\w*|hoogtepunt\w*",
    "turning_point": r"turning point|watershed|transition|chang\w*|transformation|rise|climb|journey|progression|lower tiers|top flight|top-flight|reached the top|path to serie a|svolta|cambiament\w*|passaggio decisivo|trasformazion\w*|keerpunt|ommekeer|omslag|terugkeer|promotie|degradatie",
    "legend": r"legends?|icons?|heroes|hero|folklore|club greats?|greats?|figura|protagonist[ai]|former favo(?:u)?rite|players?|footballers?|captain|coaches?|managers?|head coach|goal scorers?|top scorers?|leading scorer|record scorer|allenator\w*|leggend\w*|bandier[ae]|fuoriclasse|giocator\w*|calciator\w*|beniamin\w*|campione simbolo|clubicoon\w*|held\w*|legende\w*|speler\w*|voetballer\w*",
    "tradition": r"tradit\w*|culture|ritual\w*|practice|rit[oi]|usanze?|tifoseri\w*|fan culture|supporters? club culture|supporters? culture|club culture|matchday culture|customs?|chants?|anthem|cultura|abitudin\w*|cori|inno|supporterscultuur|clubcultuur|supporterslied|clublied|aanhang|spandoeken|sfeer",
}
CURRENT = r"today|currently|just played|(?:last|latest|upcoming|next|recent) (?:league |serie a |competitive )?(?:match|fixture|game|win|defeat|result)|this season|last season|this week|at the moment|oggi|attual\w*|adesso|prossim\w*|ultima (?:gara|partita|vittoria)|ultimo (?:incontro|risultato)|questa stagione|quest anno|in questo momento"
SPECIFIC = r"first|maiden|primo titolo|primo successo|prima coppa|earliest|biggest|largest|record margin|highest.scoring|all time (?:top|leading)|first ever|first time|longest|unbeaten run|record di|primo in assoluto|prima volta|prima vittoria|maggior\w*|piu larg\w*|capocannoniere|maglia numero|leading scorer|top scorer"
SCORER = r"who scored|goalscorers?|name the scorers?|chi (?:ha segnato|segno|fece gol)|marcator\w*"
CONSTRAINTS = (
    (r"european|continental|europe[oaie]|in europa", r"europe\w*|champions league|uefa|europa|coppa dei campioni|coppa delle coppe"),
    (r"finals?|final[ei]", r"finals?|final[ei]"),
    (r"derby|stracittadin\w*", r"derby|stracittadin\w*"),
    (r"away|in trasferta", r"away|in trasferta|sul campo"),
    (r"at home|in casa", r"at home|in casa|casaling\w*"),
    (r"promot\w*|promozion\w*|salire di categoria", r"promot\w*|promozion\w*|promoss\w*|salire di categoria|play.?offs?"),
    (r"coppa italia|serie [abcd](?:1|2)?|champions league|europa league|supercoppa|cup winners cup", None),
    (r"goalkeepers?|keepers?|portier\w*", r"goalkeepers?|keepers?|portier\w*"),
    (r"coach(?:es)?|managers?|allenator\w*", r"coach\w*|manag\w*|allena\w*"),
    (r"captains?|capitan\w*", r"captains?|capitan\w*"),
    # A request for an example can still specify the kind of event it must illustrate.
    (r"ownership|takeover|proprieta|assetto societario", r"owner\w*|stake|takeover|propriet\w*|societa controllante|assetto societario|cambi\w* (?:due volte )?proprieta"),
    (r"bankrupt\w*|insolven\w*|falliment\w*", r"bankrupt\w*|insolven\w*|falliment\w*"),
    (r"sponsor\w*", r"sponsor\w*"),
    (r"shoot ?out|ai (?:calci di )?rigore|ai rigori", r"shoot ?out|on penalties|ai (?:calci di )?rigore|ai rigori"),
    (r"youth development|academy|vivaio|settore giovanile|formazione dei giovani", r"youth|academy|vivaio|settore giovanile|formazione dei giovani"),
    (r"(?:shirt|jersey|number) .*retired|retired .*?(?:shirt|number|jersey)|ritirat\w* (?:la |il )?(?:maglia|numero)|maglia ritirata", r"retired .*?(?:number|shirt|jersey)|(?:shirt|number|jersey) .*retired|ritir\w* .*?(?:maglia|numero)|maglia ritirata"),
    (r"chants?|songs?|anthem|cori|canto|inno", r"chants?|sing\w*|song|anthem|cant\w*|coro|cori|inno"),
    (r"friendship|friendships|twinning|alliance|ties with|customs?|custom", r"friend\w*|twin\w*|alliance|ties with|custom\w*|supporters'? clubs?|supporters groups?"),
    (r"protest|boycott|boicott\w*|protesta", r"protest\w*|boycott\w*|boicott\w*"),
    (r"top flight|top-flight|serie a", r"top flight|top-flight|serie a"),
)
ACHIEVEMENT = r"to win the|win the cup|vinse (?:la|il)|maggior scarto|widest .*margin|first|maiden|ended|earn\w*|secur\w*|trophy|title|qualif\w*|promotion|promoted|survival|advanced|lifted|clinched|scudett\w*|champions|avoid\w*|primo|prima|conquist\w*|garant\w*|promozion\w*|promoss\w*|salvezza|qualific\w*|accesso|passaggio|trofeo|titolo|valse|rimont\w*|permis\w*|eerste|landstitel|eredivisietitel|beker|kampioen|halve finale|plaatsing|cup final|nella finale|piu ampi\w*|widest victory|hat trick|tripletta"
OPPONENT = r"against|beat|defeated|over|versus|vs|overcame|contro|batt\w*|sconfis\w*|super\w*|impos\w*|tegen|uit bij|versloeg|wonnen van|won van"
GENERIC_CAPS = set(archive.words("English Italian European Europe Champions League Europa Cup Serie Coppa Italia A B Who Which Why What Tell Give Name Pick Choose How Mention And Chi Come Che Quale Quali Where Explain Which Name Give Share What Poi Quanto Dimmi Perché In Contro Raccontami Dimmi Indica Scegli Avversario Contro Partita Quanto Risultato"))
MARKED_DETAIL = r"that particular|that exact|in which year did|who scored (?:our|their|the) (?:winning|only)|the game when|the time when|quella precisa|in che anno (?:fu|venne)|chi segno il (?:gol|rigore)|la partita in cui"

def rivalry_qualifier(pilot, question, q):
    """Distinguish a city derby from a broader rivalry or the main rival."""
    if not mentions(q, r"derby|rival\w*|stracittadin\w*"):
        return None
    city = mentions(q, r"city derby|city rival\w*|same city|crosstown|cross town|stracittadin\w*|derby cittadino")
    principal = mentions(q, r"main rivals?|(?:biggest|fiercest|bitterest|strongest|greatest) rival\w*|"
                            r"(?:matter|mean)\w* (?:the )?most|most strongly|most keenly|piu sentita|piu sentito|principale")
    if not (city or principal) or mentions(q, r"score\w*|scorers?|punteggio|quando|when|ultimo|ultima|first|prima|last|name refers|nome .*riferisce"):
        return None
    own = set(archive.words(pilot["member"][2]["name"]))
    caps = {word for label in archive.CAP.findall(question) for word in archive.words(label)}
    if caps - own - GENERIC_CAPS - {q.split()[0]}:
        return None
    candidates = []
    for story in pilot["stories"].values():
        if story["topic"] != "rivalry":
            continue
        summary = " ".join(archive.words(" ".join(story["answer"].values())))
        passages = [(supporter_history.EVIDENCE.get(ref) or {}).get("source", {}).get("passage", "")
                    for ref in story["refs"]]
        civic = r"city rival\w*|city derby|inner city|same city|fellow \w+ club|ground sharing|share the stadio|share a ground|cittadin\w*|stracittadin\w*|condivide lo stadio"
        main = r"most keenly felt|main rival\w*|(?:bitterest|fiercest|strongest|biggest) rival\w*|first and foremost|most significant|piu sentit\w*|principale rival\w*"
        secondary = r"second most|seconda .*sentita|secondo .*sentito"
        predicate = civic if city else main
        # A single paragraph can name several derbies. Bind its superlative to
        # the named opponent in that sentence before using it to select a story.
        evidence_names = {w for passage in passages for sentence in archive.SPLIT.split(passage)
                          if mentions(" ".join(archive.words(sentence)), predicate)
                          for label in archive.CAP.findall(sentence) for w in archive.words(label)}
        evidence_names -= own | GENERIC_CAPS | {"derby", "the", "la", "il"}
        score = 2 * mentions(summary, predicate) + bool(evidence_names & set(summary.split()))
        if principal and mentions(summary, secondary):
            continue
        if score:
            candidates.append((score, story))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def career_league_record(pilot, q):
    """Resolve career totals only when the question has the same scope as the cited ranking."""
    if not mentions(q, r"league|campionat[oi]"):
        return None
    # An extra name, date, competition, role or modifier can narrow the record.
    # Leave those questions to the detailed lookup.
    own = set(archive.words(pilot["member"][2]["name"] + " " + pilot["member"][2]["short"]))
    if set(q.split()) - own - LEAGUE_RECORD_WORDS:
        return None
    if not mentions(q, r"all time|of all time|across the years|tutti i tempi|nella storia|storica|fra tutti|record|primatista|the most|piu|than anyone else"):
        return None
    goals = mentions(q, r"scor\w*|goals?|marcator\w*|capocannonier\w*|segnat\w*|gol|reti")
    appearances = mentions(q, r"appearances?|presenze|partite giocate|matches played|sceso in campo")
    if goals == appearances:
        return None
    key = "record-league-" + ("goals" if goals else "appearances")
    story = pilot["stories"].get(key)
    if not story:
        return None
    passages = [(supporter_history.EVIDENCE.get(ref) or {}).get("source", {}).get("passage", "")
                for ref in story["refs"]]
    field = r"record di reti|goals record" if goals else r"record di presenze|appearance record"
    if (any(re.search(field, p, re.I) for p in passages) and
            any(re.search(r"coppe escluse|excluding cups", p, re.I) for p in passages)):
        return story
    return None


LEAGUE_RECORD_WORDS = set(archive.words("""
    who whose which player footballer has the most league goal goals scorer scored scoring top tops
    holds our club career all time ever of list heads appearances matches played across years charts
    more than anyone else this for name what is record with in history and
    e chi qual quale il lo la le i un una del della di dei delle a in nei nel nella con per che ha
    hanno al tutti tempi fra quelli noi giocato segnato piu reti gol campionato campionati
    presenze partite giocate sceso campo volte capocannoniere marcatori marcatore guida
    classifica storica storia primatista detiene club squadra calciatore giocatore record
"""))


def implied_history(pilot, question, q):
    """Resolve an indirect request only when a reviewed account supports both clues."""
    promotion = mentions(q, r"going up|go up|promotion|promozion\w*|massima serie|salire|categoria superiore")
    close = mentions(q, r"within (?:a|one) game|slip\w* away|came close|narrowly miss\w*|sfuggi\w*|sfior\w*|a un passo")
    returning = mentions(q, r"came back|returned|torno|ritorno")
    interval = mentions(q, r"generation|decades|thirty years|trent anni|decenni")
    survival = mentions(q, r"stay up|survival|salvezza")
    if promotion and close:
        topic, required = "painful_defeat", [r"promot\w*", r"lost|missed|denied|cost"]
    elif promotion and returning and interval:
        gap = r"(?:30|thirty) years earlier" if mentions(q, r"thirty years|trent anni") else r"(?:[2-9]\d|thirty|twenty) years earlier"
        topic, required = "legend", [r"promot\w*", gap]
    elif survival and mentions(q, r"financ\w* .*collaps\w*|bankrupt\w*|falliment\w*|dilettanti"):
        topic, required = "turning_point", [r"bankrupt\w*|insolven\w*", r"relegation|stayed up|survival"]
    else:
        return None
    # Named matches, particular seasons and playing roles require their own evidence.
    names = {w for token in archive.CAP.findall(question) for w in archive.words(token)}
    own = set(archive.words(pilot["member"][2]["name"]))
    if (names - own - GENERIC_CAPS - {q.split()[0]} or
            mentions(q, r"against|versus|contro|keepers?|goalkeepers?|strikers?|defenders?|forwards?|midfielders?|portier\w*|attaccant\w*|difensor\w*|centrocampist\w*")):
        return None
    qualifiers = re.sub(r"\bslip\w* away\b", "", q)
    constraints = [pattern or re.escape(match[0])
                   for term, pattern in CONSTRAINTS
                   if (match := re.search(r"\b(?:" + term + r")\b", qualifiers))]
    for story in pilot["stories"].values():
        if story["topic"] != topic:
            continue
        evidence = " ".join(archive.words(story["answer"]["en"] + " " + story["followup"]["en"]))
        if all(mentions(evidence, term) for term in required + constraints):
            return story
    return None


def top_flight_story(pilot, question, q):
    """Match the division and milestone in the cited account, across editorial topics."""
    person = mentions(q, r"who|figure|player|manager|protagonista|giocatore|allenatore")
    debut = mentions(q, r"first|debut\w*|inaugural|prim[oa]|esordio")
    division = mentions(q, r"serie a|top flight|massima serie|(?:anno|stagione) in a")
    ascent = mentions(q, r"leap|reach\w*|promot\w*|salire|salto|promozion\w*")
    setback = mentions(q, r"setback|missed out|battuta d arresto|sfior\w*")
    if not (division and (person and debut or ascent or setback)):
        return None
    # A named opponent, person, year or scoring constraint needs a more specific route.
    own = set(archive.words(pilot["member"][2]["name"]))
    names = {w for token in archive.CAP.findall(question) for w in archive.words(token)}
    if names - own - GENERIC_CAPS - {q.split()[0]} or re.search(r"\d", q) or mentions(q, r"contro|against|record|gol|goals?|points?|punti"):
        return None
    for story in pilot["stories"].values():
        evidence = " ".join(archive.words(story["answer"]["en"] + " " + story["followup"]["en"]))
        if not mentions(evidence, r"serie a|top flight"):
            continue
        if person and debut:
            if mentions(evidence, r"(?:serie a|top flight) debutant") and mentions(evidence, r"guided|coached|scored"):
                return story
        elif setback:
            if story["topic"] == "painful_defeat" and mentions(evidence, r"promotion") and mentions(evidence, r"lost|missed"):
                return story
        elif ascent and re.search(r"(?:reached|promotion to|promoted to) (?:the )?(?:serie a|top flight) for the first time", evidence):
            return story
    return None


def english_open_story_hint(q):
    """Recover open-story intent for English examples when the subject is implicit."""
    promotion_era = mentions(q, r"promot\w*|playoff\w*|play-off\w*|campaign|qualif\w*|division|league place|serie a|top.flight|stay|run")
    setback = promotion_era and mentions(
        q, r"near miss|missed out|missed promotion|fell short|falling short|failed to advance|knocked out|eliminat\w*|lost|loss|defeat|setback|heartbreak|relegat\w*|dropped out|came to an end|ended"
    )
    positive_victory = mentions(q, r"\b(?:beat|defeated|won|victory|win)\b") and not mentions(
        q, r"\b(?:lost|loss|defeat|knocked out|eliminat\w*|fell short)\b"
    )
    person = (mentions(q, r"captain|coach\w*|manager\w*|player|footballer|figure|leader|goal scorers?|top scorers?|leading scorer|record scorer|icon|legend|newcomer|greats?|who .*remember|someone|person")
              and mentions(q, r"impact|legacy|significance|role|shaped|led|guided|matter\w*|era|period|remember\w*|importance|tenure|career|spell|milestone|achiev\w*|contribut\w*|record|earn (?:that|their|a) place"))
    person = person or (
        q.startswith("who ") and mentions(q, r"past|club history")
        and mentions(q, r"achiev\w*|contribut\w*|accomplish\w*|earn (?:that|their|a) place")
    )
    culture = (mentions(q, r"supporters?|fans|crowd|terrace|team'?s fans")
               and mentions(q, r"culture|tradit\w*|chant|anthem|song|matchday|ritual|ties|friendship|twinning|customs?|custom|customary"))
    trajectory = mentions(q, r"lower tiers|lower divisions|top.flight|top flight|rise|climb|journey|progression|reached the top|go from .* to|(?:what|which) moment chang\w* .*course")
    def position(pattern):
        match = re.search(r"\b(?:" + pattern + r")\b", q)
        return match.start() if match else len(q)

    return {"setback": bool(setback and not positive_victory),
            "person": bool(person), "culture": bool(culture),
            "trajectory": bool(trajectory),
            "position": {"painful_defeat": position(r"near miss|missed out|missed promotion|fell short|falling short|failed to advance|knocked out|eliminat\w*|lost|loss|defeat|setback|heartbreak|relegat\w*|dropped out"),
                         "legend": position(r"captain|coach\w*|manager\w*|player|footballer|figure|leader|goal scorers?|top scorers?|leading scorer|record scorer|icon|legend|greats?"),
                          "tradition": position(r"supporters?|fans|crowd|terrace|culture|tradit\w*|chant|anthem|song|matchday|ritual|ties|friendship|twinning|customs?|custom"),
                          "turning_point": position(r"lower tiers|lower divisions|top.flight|top flight|rise|climb|journey|progression|reached the top|go from .* to")}}


# Alternatives name two candidates for one fact. Search for either name within
# the same scoped account instead of treating both as required opponents.
ALTERNATIVES = re.compile(
    r"\b(?P<left>[A-Z?-?][\w'-]*(?: [A-Z?-?][\w'-]*){0,3})(?: won| win| vinse)?\s*,?\s+"
    r"(?:or|of|oppure|o) (?:was (?:it )?|era )?"
    r"(?P<right>[A-Z?-?][\w'-]*(?: [A-Z?-?][\w'-]*){0,3})\b"
)
CUP = r"cup|coppa|beker|bekertoernooi"
CUP_NAMES = (
    r"coppa italia|italian cup",
    r"knvb cup|knvb beker|dutch cup",
    r"fa cup",
    r"champions league|europa league|uefa cup",
)
APPEARANCES = r"appearances?|presenze|partite giocate|matches played"
RECORD = r"record|primat\w*|most|piu"
DECIDER = r"how .{0,45}(?:decided|settled)|come .{0,45}decis\w*|hoe .{0,45}beslist"


def comparison_story(pilot, question, lang, temporal):
    """Return a uniquely supported dated cup fact or an overall appearance record."""
    pair = ALTERNATIVES.search(question)
    if not pair:
        return False, None
    alternatives = tuple(" ".join(archive.words(pair[key])) for key in ("left", "right"))
    if alternatives[0] == alternatives[1]:
        return False, None
    q = " ".join(archive.words(question))
    years = set(re.findall(r"\b(?:18|19|20)\d{2}\b", temporal))
    cup = len(years) == 1 and mentions(q, CUP) and mentions(q, r"final\w*|win|won|batt\w*|vin\w*")
    count = (
        not years and not mentions(q, CUP + r"|league|serie a|eredivisie|campionat\w*|divisie")
        and mentions(q, APPEARANCES) and mentions(q, RECORD)
    )
    if not (cup or count):
        return False, None
    decide = cup and mentions(q, DECIDER)
    named_cups = [pattern for pattern in CUP_NAMES if mentions(q, pattern)]
    if cup and len(named_cups) > 1:
        return True, None
    candidates = []
    for story in pilot["stories"].values():
        en = " ".join(archive.words(story["answer"]["en"]))
        localized = " ".join(archive.words(story["answer"][lang]))
        if sum(f" {name} " in f" {en} " or f" {name} " in f" {localized} " for name in alternatives) != 1:
            continue
        if cup:
            if story["topic"] != "defining_victory" or not years <= set(en.split()) or not mentions(en, CUP):
                continue
            if any(not (mentions(en, pattern) or mentions(localized, pattern)) for pattern in named_cups):
                continue
            if mentions(q, r"final|finale") and not mentions(en, r"final|to win|to lift"):
                continue
            if decide and not mentions(en, r"penalties|shoot ?out|extra time|replay|golden goal"):
                continue
        else:
            answer = (localized, en)
            holder = "|".join(re.escape(name) for name in alternatives)
            if story["topic"] != "legend" or not any(
                mentions(line, rf"(?:{holder}) (?:holds|has|detiene|ha) .{{0,65}}(?:{RECORD})")
                and mentions(line, APPEARANCES) and re.search(r"\b\d+\b", line)
                for line in answer
            ):
                continue
        candidates.append(story)
    return True, candidates[0] if len(candidates) == 1 else None


def choose(pilot, question, lang):
    code = pilot["member"][0]
    if code not in {"SA", "DED"} or lang not in ({"en", "it"} if code == "SA" else {"en", "nl"}):
        return None
    q = " ".join(archive.words(question))
    league_record = career_league_record(pilot, q)
    if league_record:
        return league_record
    if not (mentions(q, CURRENT) or predictive(q)):
        milestone = top_flight_story(pilot, question, q)
        if milestone:
            return milestone
    if (mentions(q, CURRENT) or mentions(q, r"next (?:season|year)|anno prossimo")
            or mentions(q, SPECIFIC)
            or mentions(q, MARKED_DETAIL) or predictive(q)
            or archive.SCORELINE.search(question)):
        return None
    years = set(re.findall(r"\b(?:18|19|20)\d{2}\b", q))
    decade = archive.historical_decade(question)
    if not (years or decade):
        implied = implied_history(pilot, question, q)
        if implied:
            return implied
    rivalry = rivalry_qualifier(pilot, question, q) if code == "SA" and not (years or decade) else None
    if rivalry:
        return rivalry
    topics = [key for key, word in TOPICS.items() if mentions(q, word)]
    english_hint = english_open_story_hint(q) if lang == "en" else {}
    if english_hint.get("setback") and "painful_defeat" not in topics:
        topics.append("painful_defeat")
    if english_hint.get("person") and "legend" not in topics:
        topics.append("legend")
    if english_hint.get("culture") and "tradition" not in topics:
        topics.append("tradition")
    if english_hint.get("trajectory") and "turning_point" not in topics:
        topics.append("turning_point")
    if code == "SA" and lang == "it" and "legend" in topics and mentions(q, r"ricord\w*|merit\w*") and not re.search(r"\b(?:18|19|20)\d\d", q):
        topics=["legend"]
    english_open = any(english_hint.get(key, False) for key in ("setback", "person", "culture", "trajectory"))
    dutch_person = (lang == "nl" and mentions(q, r"^wie|^welke (?:persoon|oud|speler|trainer)")
                    and mentions(q, r"verleden|(?:club)?geschiedenis|vroeger")
                    and mentions(q, r"betekend|betekent|betekenis|bijgedragen|bijdrage|verdien\w*"))
    dutch_culture = lang == "nl" and mentions(q, r"supporterscultuur|clubcultuur") and mentions(
        q, r"^hoe|noem|beschrijf|^welke (?:gewoonte|traditie|vereniging)"
    )
    if dutch_person and "legend" not in topics:
        topics.append("legend")
    if not mentions(q, CHOICE) and not (english_open or dutch_person or dutch_culture):
        return None
    if not topics or re.search(r"\b(?:exactly|precisamente|esattamente) \d+", q):
        return None
    numeric_claim = re.search(r"\b(\d+) (points?|punti|goals?|gol|reti|partite|appearances?|matches?)\b", q)
    if numeric_claim and not (code == "SA" and lang == "en" and english_hint.get("person")):
        return None
    # Ask what the supporter wants explained. People may remember a win and a
    # player may appear in a supporters' song without changing the subject.
    active_hints = [topic for topic, flag in (("painful_defeat", english_hint.get("setback")),
                                               ("legend", english_hint.get("person")),
                                               ("tradition", english_hint.get("culture")),
                                               ("turning_point", english_hint.get("trajectory"))) if flag]
    if dutch_person:
        topic = "legend"
    elif dutch_culture:
        topic = "tradition"
    elif active_hints:
        topic = min(active_hints, key=lambda candidate: (english_hint["position"][candidate], active_hints.index(candidate)))
    else:
        positions = []
        for priority, candidate in enumerate(topics):
            match = re.search(r"\b(?:" + TOPICS[candidate] + r")\b", q)
            if match:
                positions.append((match.start(), priority, candidate))
        if not positions:
            return None
        topic = min(positions)[2]
    if "tradition" in topics and mentions(q, r"traditi\w*|cultur\w*|ritual\w*|rit[oi]|usanze?|cori|anthem|song"):
        topic = "tradition"
    if not active_hints and "turning_point" in topics and not mentions(q, TOPICS["defining_victory"]+"|"+TOPICS["painful_defeat"]):
        topic = "turning_point"
    opened = mentions(q, HISTORY) or mentions(q, r"example|pick|choose|(?:name|recommend|identify|cita|nomina|indicami|parlami di) (?:one|an?|un|una)|tell (?:me|us) about (?:one|an?|a memorable)|what is one|give me (?:one|a|an)|one (?:club|of|win|loss)|significan\w*|what .* (?:cost|meant)|scegli\w*|esempio|raccont\w*|spieg\w*|perche|che cosa .*gioco") or english_open
    # The indefinite noun itself invites a choice even without an adjective
    # such as "historic": "a win", "una sconfitta", "un cambiamento".
    open_subject = re.search(r"\b(?:an?|one|un|una|uno)\s+(?:(?:particularly|really|famous|great|important|former|beloved|historic|painful|major|notable|our|nostr[oa]|brutt[oa]|bell[ao])\s+){0,2}(?:" + TOPICS[topic] + r")\b", q)
    if lang == "nl" and topic == "defining_victory" and mentions(q, r"bijgebleven|memorab\w*|hoogtepunt\w*"):
        opened = True
    if not (opened or open_subject or dutch_person or dutch_culture):
        return None
    team = pilot["member"][2]
    group = pilot["member"][1]
    requested_teams = (
        matchday.mentioned_serie_a_ids(group, question) - {team["id"]}
        if code == "SA"
        else set()
    )
    ignored = set(GENERIC_CAPS)
    for label in [team["name"], team["short"], *pilot.get("aliases", ())]:
        ignored.update(archive.words(label))
    names = set()
    first = archive.words(question)[0]
    for token in archive.CAP.finditer(question):
        word = archive.words(token[0])[0]
        before = question[:token.start()].rstrip()
        if word in ignored or word == first or before and before[-1] in ".?!:;":
            continue
        if dutch_person and before.casefold().endswith("oud-"):
            continue
        if decade and archive.historical_decade("anni " + word) == decade:
            continue
        names.add(word)
    # A named restriction is allowed only when the supporter asks for an example.
    # Direct questions about a particular historical incident use archival retrieval.
    invitation = bool(open_subject) or (opened and lang == "nl" and not (names or years or decade)) or mentions(q, r"example|pick|choose|memorable|give me one|one notable|esempio|scegli\w*|memorabil\w*") or english_open
    if topic == "painful_defeat" and decade and mentions(q, r"ricord\w*|remember\w*"):
        invitation = True
    if (requested_teams or names or years or decade) and not invitation:
        return None
    opponent_slot = re.search(r"\b(?:against|over|contro|versus|vs) (?!chi\b|whom\b|which\b|who\b|how\b|what\b|and\b|quale\b|quali\b|un avversario\b|a rival\b|our opponents?\b|the opposition\b)[a-z]+", q)
    if opponent_slot and not (requested_teams or names):
        return None
    requirements = []
    constraint_text = re.sub(r"\bfinal (?:score|scoreline|result|whistle|outcome)\b|\b(?:risultato|punteggio) finale\b", "", q)
    for constraint, evidence in CONSTRAINTS:
        hit = re.search(r"\b(?:"+constraint+r")\b", constraint_text)
        if hit:
            requirements.append(evidence or re.escape(hit[0]))
    score_required = topic == "defining_victory" or archive.needs_score(question)
    wants_player = topic == "legend" and mentions(q, r"players?|footballers?|calciator\w*|giocator\w*")
    best, best_quality = None, -1
    for story in pilot["stories"].values():
        if story["topic"] != topic:
            continue
        main = " ".join(story["answer"].values())
        main_words = set(archive.words(main))
        if not (names | years).issubset(main_words):
            continue
        if decade and not archive.within_decade(main, decade):
            continue
        if requested_teams and not requested_teams.issubset(matchday.mentioned_serie_a_ids(group, main)):
            continue
        text = story["answer"][lang] + " " + story["followup"][lang]
        terms = " ".join(archive.words(text))
        if numeric_claim and not re.search(r"\b" + re.escape(numeric_claim.group(1)) + r"\b", terms):
            continue
        scope_terms = terms
        if numeric_claim and topic == "legend" and mentions(q, r"top flight era"):
            sections = [(supporter_history.EVIDENCE.get(ref) or {}).get("source", {}).get("section", "") for ref in story["refs"]]
            scope_terms += " " + " ".join(archive.words(" ".join(sections)))
        if not all(mentions(scope_terms, required) for required in requirements):
            continue
        if (topic == "tradition" and english_hint.get("culture")
                and not mentions(q, r"protest|boycott|boicott\w*")
                and mentions(terms, r"protest|boycott|boicott\w*")):
            continue
        score = bool(archive.SCORELINE.search(text))
        if score_required and not score:
            continue
        if mentions(q, r"which year|what year|in which season|in che anno|quale stagione") and not re.search(r"\b(?:18|19|20)\d\d\b", terms):
            continue
        achievement = mentions(terms, ACHIEVEMENT)
        opponent = mentions(terms, OPPONENT)
        if topic == "defining_victory" and not (achievement and opponent):
            continue
        if mentions(q, SCORER) and not mentions(terms, r"scored|netted|goalscorer\w*|segno|segnat\w*|marc\w*|doppietta|tripletta"):
            continue
        player = mentions(terms, r"player|played|footballer|scor\w*|goals|appearances|captain|striker|keeper|midfielder|forward|winger|gioc\w*|calciator\w*|segn\w*|gol|presenz\w*|capitan\w*|attaccante|portiere|centrocampista")
        if wants_player and not player:
            continue
        quality = 3*score + 2*achievement + opponent + bool(re.search(r"\b(?:18|19|20)\d\d\b", terms)) + (player and topic=="legend")
        if quality > best_quality:
            best, best_quality = story, quality
    return best
