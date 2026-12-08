"""Football vocabulary for distinguishing current facts, club identity and history in supporter questions."""

import re
from datetime import date


# Patterns describe concepts, never club-specific questions or answer keys.
def mentions(text, terms):
    return bool(re.search(r"\b(?:" + terms + r")\b", text))


def historical_subject(question):
    """Keep a comparison event out of the search for a specific dated fact."""
    main = re.sub(r"—\s*(?:unlike|a differenza (?:di|del|della))\b[^—]+—\s*", " ", question, flags=re.I)
    subject, *comparison = re.split(
        r",\s*(?:rather than|as distinct from|as opposed to|a differenza (?:di|del|della)|anziché)\s+",
        main, maxsplit=1, flags=re.I,
    )
    if main == question and not comparison:
        return question
    if not re.search(r"\b(?:18|19|20)\d{2}\b", subject):
        return question
    if not re.search(r"\b(?:who|which|what|chi|quale|quali|quanto|quanti|con quale)\b", subject, re.I):
        return question
    if comparison and not re.search(
        r"[?!;].*\S|\b(?:why|how|who|which|what|perché|come|chi|quale|cite|sources?|font[ei])\b",
        comparison[0], re.I,
    ):
        return subject.rstrip() + "?"
    return main


def present_topic(q):
    if mentions(
        q,
        r"injur\w*|availab\w*|unavailab\w*|unfit|fitness|absence\w*|absent\w*|ruled out|"
        r"missing players?|out of action|who.{0,12}out|"
        r"infortun\w*|indispon\w*|disponibil\w*|assent\w*|convocat\w*|infermeria|ko|"
        r"lesion\w*|bajas?|ausen\w*|convocad\w*|parte medico|enfermeria|"
        r"ziekenboeg|uitgevall\w*|kwetsuur\w*|blessur\w*|geblesseerd\w*|beschikb\w*|inzetba\w*|afwezig\w*|ontbre\w*|selectie|fit",
    ):
        return "availability"
    if mentions(
        q,
        r"mood|feel(?:ing)?|spirits|morale|optimis\w*|pessimis\w*|outlook|"
        r"umor\w*|fiduci\w*|ottimist\w*|aria tira|atmosfer\w*|ottimis\w*|preoccupat\w*|stat[oi] d animo|come (?:la )?(?:vedi|vivi)|ti sent\w*|"
        r"animo\w*|humor|animad\w*|sensaci\w*|ilusion\w*|confianz\w*|preocup\w*|optimis\w*|ambiente|sient\w*|te (?:sientes|encuentras)|"
        r"stemm\w*|sfeer|zie je het|zit je er\w*|kijk je|hoopvol\w*|somber\w*|vertrouw\w*|optimist\w*|gemoed\w*|gevoe\w*|voel\w*|humeur",
    ):
        return "mood"
    if mentions(q, r"form|forma|racha|vorm|vormpeil|andamento|trend") or (
        mentions(
            q,
            r"(?:last|past|recent|ultim\w*|recient\w*|laatste|vorige|afgelopen|voorbije)",
        )
        and re.search(
            r"\b(?:last|past|recent|ultim\w*|recient\w*|laatste|vorige|afgelopen|voorbije)\s+(?:five|cinque|cinco|vijf|5)\b",
            q,
        )
    ):
        return "form"
    if mentions(
        q,
        r"standings?|table|points (?:gap|tally)|classific\w*|clasific\w*|tabla|"
        r"ranglijst|rangschikk\w*|klassement|klassering|rangorde|punten\w*",
    ) or (
        mentions(q, r"position|place|rank|punti|punt\w*|posi\w*|punt\w*|plaats|plek")
        and mentions(
            q,
            r"league|season|we|our|campionato|noi|siamo|liga|tenemos|estamos|competitie|we|staan",
        )
    ):
        return "table"
    recent = mentions(
        q,
        r"last|latest|most recent|just|previous|recently|ultima?\w*|piu recente|"
        r"precedente|reciente|anterior|laatste|jongste|recentste|vorige|gespeelde",
    )
    game = mentions(
        q,
        r"games?|fixtures?|played|match\w*|results?|league|score\w*|full time|finished|"
        r"final whistle|partit\w*|gar[ae]|incontr\w*|campionato|risultat\w*|punteggi\w*|"
        r"partid\w*|encuentr\w*|jornada\w*|liga|resultad\w*|marcador\w*|"
        r"wedstrijd\w*|duels?|competitie\w*|uitslag\w*|afloop|eindstand\w*",
    )
    if mentions(
        q,
        r"club updates?|team news|team updates?|news from|latest on|novita|aggiornament\w*|notizie|novedad\w*|confirmacion\w*|actualizaci\w*|noticias?|actualidad|boletin\w*|clubberich\w*|clubnieuws",
    ):
        return "news"
    if recent and game:
        return "last"
    if game and mentions(
        q, r"next|upcoming|prossim\w*|proxim\w*|siguiente|volgende|aanstaande"
    ):
        return "next"
    if mentions(
        q,
        r"bulletins?|club news|notizi\w*|bollettin\w*|comunicat\w*|noticia\w*|comunicad\w*|"
        r"boletin\w*|clubnieuws|clubbericht\w*|nieuws|teamnieuws",
    ):
        return "news"
    return None


def club_topic(q):
    # A request to name a person, match or stand is distinct from a request for the team's own name.
    label = mentions(
        q,
        r"name\w*|call\w*|label\w*|known|refer\w*|identity|identif\w*|identikit|nome|nomi|chiam\w*|nombr\w*|llam\w*|denomin\w*|naam|nam\w*|noem\w*|heet",
    )
    formal = mentions(
        q,
        r"full|formal\w*|officia\w*|register\w*|registr\w*|roster|list\w*|record\w*|provider|canonical|legal|database|"
        r"ufficial\w*|anagraf\w*|integral\w*|elenco|registro|oficial\w*|inscrit\w*|"
        r"volledig\w*|officie\w*|geregistreerd\w*|ingeschrev\w*",
    )
    alternate = mentions(
        q,
        r"short\w*|other|another|else|altern\w*|variant\w*|local\w*|familiar|common|"
        r"informal\w*|brief|recognis\w*|recogniz\w*|abbrev\w*|quotidian\w*|altr\w*|"
        r"abrevi\w*|conoc\w*|otr[oa]s?|kort\w*|ander\w*|roep\w*|gangbar\w*",
    )
    team = mentions(q, r"club\w*|team|side|badge|squadra|equipo|ploeg")
    if (
        formal
        and alternate
        or label
        and (formal or alternate)
        and team
        or label
        and alternate
        and not mentions(
            q,
            r"player\w*|ground|stadium|legend\w*|jugador\w*|giocator\w*|speler\w*|wedstrijd\w*",
        )
    ):
        return "aliases"

    if mentions(
        q,
        r"stadium\w*|stadia|aren[ae]|venues?|home ground|home field|stadi[oi]|impiant\w*|"
        r"estadio\w*|cancha\w*|stadion\w*|thuisveld\w*|thuisbas\w*|speelveld\w*",
    ):
        return "ground"
    if mentions(q, r"home|casa|local|casaling\w*|thuis\w*") and mentions(
        q,
        r"where|venue|play|ground|host\w*|dove|gioc\w*|campo|donde|jueg\w*|juga\w*|"
        r"campo|local|waar\w*|spel\w*",
    ):
        return "ground"
    if mentions(
        q,
        r"shorthand|alias\w*|abbreviat\w*|short (?:form|name)|shorten\w*|nickname\w*|"
        r"also known|also called|other names?|go by|full name|formal name|official name|"
        r"nom[ei] (?:ufficial\w*|complet\w*|abbreviat\w*|breve|local\w*)|soprannom\w*|"
        r"sigl[ae]|abbrevia\w*|denominazion\w*|altr[oi] nom[ei]|"
        r"nombre\w* (?:oficial\w*|complet\w*|abreviad\w*|cort\w*|local\w*)|"
        r"sobrenombr\w*|apodo\w*|siglas?|abrevia\w*|denominacion\w*|otros nombres|"
        r"clubnaam|bijnam\w*|bijnaam|roepnaam|benaming\w*|afkort\w*|andere namen|"
        r"(?:volledige|officiele|korte|verkorte|andere) (?:club)?na\w*",
    ):
        return "aliases"
    if mentions(
        q,
        r"identity|name of (?:our|the) (?:team|club)|club s name|which (?:side|club|team) (?:is|do|are|am)|identify our (?:club|side)|"
        r"identita|nome (?:del|della) (?:club|squadra)|come si chiama (?:il club|la squadra)|(?:quale|che) (?:squadra|club)|chi (?:siamo|sostieni)|tifi|"
        r"identidad|nombre del (?:club|equipo)|como se llama (?:el club|el equipo)|(?:que|cual) (?:equipo|club)|(?:quien|quienes) (?:eres|somos)|"
        r"identiteit|welke (?:ploeg|club)|wie (?:zijn|ben)|voor welke club",
    ):
        return "identity"
    return None


def admired_person(q):
    person = mentions(
        q,
        r"player\w*|footballer\w*|figure|person\w*|captain|who|name|"
        r"giocator\w*|calciator\w*|campion[ei]|chi|nome|figura|personaggio|"
        r"jugador\w*|futbolista\w*|quien\w*|figura|nombre|"
        r"speler\w*|voetballer\w*|wie|naam|iemand|persoon",
    )
    esteem = mentions(
        q,
        r"admir\w*|famou\w*|iconic|remember\w*|celebrat\w*|memorab\w*|belov\w*|"
        r"favo\w*|histor(?:ic|y)\w*|renown\w*|rever\w*|all time|stand\w* out|past|former|archives?|"
        r"amat\w*|ammir\w*|famos\w*|memorabil\w*|ricord\w*|stor\w*|celebr\w*|simbol\w*|passato|"
        r"admir\w*|querid\w*|famos\w*|record\w*|historic\w*|emblematic\w*|inolvid\w*|"
        r"beroemd\w*|bekend\w*|geliefd\w*|bewonder\w*|herinner\w*|verleden|histor\w*|"
        r"bijzonder\w*|onvergetel\w*|favoriet\w*|clubicoon|clubiconen",
    )
    pick = mentions(
        q,
        r"name|pick|choose|identify|recommend|indica\w*|nomin\w*|dimmi|elige|dime|menciona\w*|noem|kies|welke",
    )
    player = mentions(
        q,
        r"footballer\w*|players?|calciator\w*|giocator\w*|jugador\w*|futbolista\w*|(?:voetbal)?speler\w*",
    )
    return (person and esteem) or (pick and player)


def supporter_tradition(q):
    crowd = mentions(
        q,
        r"crowd|supporters?|fans?|terraces|stands|curv[ae]|tribun\w*|ultras?|tifo|aficion\w*|hincha\w*|grada\w*|tifos\w*|curva|aanhang|tribune\w*",
    )
    practice = mentions(
        q,
        r"pre match|kick off|matchday|match day|home games|rit[oi]|rit[oe]s?|before the game|stadionritueel|simbol\w*|simboli|gebruiken|cultur\w*|display\w*|choreo\w*|atmospher\w*|coreograf\w*|sing\w*|custom\w*|chant\w*|march\w*|ritual\w*|habit\w*|behav\w*|"
        r"cant\w*|corea\w*|sol\w*|suel\w*|hace\w*|reun\w*|usan\w*|si fa|"
        r"zing\w*|gewoont\w*|doen|vieren|use to|usually|normally|before kickoff|voor de aftrap",
    )
    return crowd and practice


def language_features(text):
    # Whole words and character trigrams recognize related inflections in short questions.
    words = text.split()
    return {w for w in words if len(w) > 1}, {
        ("^" + w + "$")[i : i + 3] for w in words if len(w) >= 3 for i in range(len(w))
    }


def profile_language(question, profiles, local):
    words, grams = language_features(question)
    en_words, en_grams = profiles["en"]
    local_words, local_grams = profiles[local]
    vote = (
        4
        * (
            len(words & (local_words - en_words))
            - len(words & (en_words - local_words))
        )
        + len(grams & (local_grams - en_grams))
        - len(grams & (en_grams - local_grams))
    )
    return local if vote >= 3 else "en" if vote <= -3 else None


def player_is_subject(q):
    person = re.search(
        r"\b(?:players?|footballers?|calciator\w*|giocator\w*|futbolista\w*|jugador\w*|(?:voetbal)?speler\w*)\b",
        q,
    )
    if not person:
        return False
    # A player remembered on the terraces and a song sung for that player are different requests.
    custom = re.search(
        r"\b(?:chant\w*|songs?|traditi\w*|tradizi\w*|tradici\w*|cori|cantico\w*|cancion\w*|lied\w*|gewoont\w*)\b",
        q,
    )
    return (not custom or person.start() < custom.start()) and (
        admired_person(q)
        or mentions(q, r"who|which|what|quien\w*|que|quale|chi|wie|welke")
    )


def asks_for_sources(q):
    return mentions(
        q,
        r"cit(?:e|ed|ation|ations)|sources?|publisher|references?|permalink|provenance|revision|url|"
        r"where (?:did|does|is).*(?:come|from)|how do you know|what backs|backs? (?:that|this|it) up|show.*evidence|where did you (?:get|read)|which record|who published|"
        r"font[ei]|citazion\w*|referenz\w*|riferiment\w*|editore|chi (?:lo )?pubblica\w*|revision\w*|da dove (?:hai|viene la notizia)|"
        r"fuentes?|cita(?:r|s)?|referencia\w*|enlace|editorial|quien (?:lo )?public\w*|de donde (?:sacas|sale esa informacion)|como (?:lo )?sabes|"
        r"bron(?:nen)?|bronlink\w*|bronvermelding|verwijs\w*|verwijzing|uitgever|wie publiceer\w*|revisie|bewijs|waar heb je.*vandaan",
    )


def predictive(q):
    future = mentions(
        q,
        r"next|upcoming|future|will|predict\w*|guarantee\w*|"
        r"prossim\w*|futur\w*|pronostic\w*|preved\w*|vincera\w*|sara|garant\w*|"
        r"proxim\w*|siguiente|ganara\w*|sera|predi\w*|"
        r"volgende|komend\w*|zal|zullen|voorspel\w*|garand\w*|wat denk je.*(?:tegen|wedstrijd|duel)|hoe loopt .*af|wat wordt .*?(?:uitslag|score)|wie gaat .*winnen|bevestig\w*.*(?:uitslag|score)",
    )
    outcome = mentions(
        q,
        r"score\w*|result\w*|outcome|winner|win|won|draw|lose|beat|end|finish|certain\w*|"
        r"risultat\w*|punteggio|vinc\w*|vittoria|finir\w*|segn\w*|esito|"
        r"marcador|gan\w*|empate|marcar\w*|quedar\w*|terminar\w*|"
        r"uitslag|eindstand|winn\w*|wint|scoor\w*|aflop\w*|afloop|zeker\w*|gebeur\w*|eindig\w*|breng\w*",
    )
    return future and outcome


def fixture_and_table(q):
    table = mentions(
        q,
        r"standings?|rank(?:ing|ed)?|placements?|points?|league position|place in|table|"
        r"classific\w*|piazzament\w*|piazzat\w*|piazzars\w*|punti|posizion\w*|graduatoria|"
        r"clasific\w*|puestos?|puntos|posicion\w*|tabla|"
        r"ranglijst|rangorde|rangschikk\w*|plaats\w*|positie\w*|(?:competitie)?punten|klassement|competitiestand",
    )
    if table or mentions(q, r"rung") and mentions(q, r"league ladder|eredivisie ladder"):
        return "table"
    recent = mentions(
        q,
        r"last|latest|recent\w*|previous|most recent|completed|finished|"
        r"ultim\w*|recent\w*|precedent\w*|conclus\w*|disputat\w*|terminat\w*|"
        r"anterior|finalizad\w*|disputad\w*|jugad\w*|ultimo|"
        r"laatste|jongste|vorige|meest recente|afgelopen|gespeeld\w*|afgerond\w*",
    )
    game = mentions(
        q,
        r"opponent|fixture\w*|match\w*|games?|result\w*|score\w*|league|"
        r"avversar\w*|partit\w*|gara|risultat\w*|punteggio|campionato|"
        r"rival|partid\w*|marcador|resultado|liga|"
        r"tegenstander|duels?|wedstrijd\w*|uitslag|speeldag|competitie\w*",
    )
    return "last" if recent and game else None


MONTHS = [
    "january gennaio enero januari",
    "february febbraio febrero februari",
    "march marzo maart",
    "april aprile abril",
    "may maggio mayo mei",
    "june giugno junio juni",
    "july luglio julio juli",
    "august agosto augustus",
    "september settembre septiembre setiembre",
    "october ottobre octubre oktober",
    "november novembre noviembre",
    "december dicembre diciembre",
]


def observation_day(question, season=None):
    iso = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", question)
    try:
        if iso:
            return date(*map(int, iso.groups()))
        for month, names in enumerate(MONTHS, 1):
            name = "(?:" + "|".join(names.split()) + ")"
            local_date = re.search(
                r"\b(\d{1,2})(?:st|nd|rd|th|º)?\s+(?:de\s+)?"
                + name
                + r"[,]?\s+(?:de\s+)?(20\d\d)\b",
                question,
                re.I,
            )
            english_date = re.search(
                r"\b" + name + r"\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(20\d\d)\b",
                question,
                re.I,
            )
            found = local_date or english_date
            if found:
                return date(int(found[2]), month, int(found[1]))
            if season is not None:
                suffix = r"(?:st|nd|rd|th|º)?"
                explicit_year = r"(?![ ,]+(?:18|19|20)\d{2}\b)"
                day_month = re.search(r"\b(\d{1,2})" + suffix + r"\s+" + name + r"\b" + explicit_year, question, re.I)
                month_day = re.search(r"\b" + names.split()[0] + r"\s+(\d{1,2})" + suffix + r"\b" + explicit_year, question, re.I)
                if found := day_month or month_day:
                    return date(season + int(month < 7), month, int(found[1]))
    except ValueError:
        return None
    return None


def provenance_followup(q):
    return (
        mentions(
            q,
            r"backs? (?:that|this|it) up|for (?:that|this|it)|how do you know|that (?:claim|figure|record|answer)|"
            r"lo (?:dice|conferma|dimostra)|questa (?:cifra|affermazione)|"
            r"lo (?:confirma|dice|respalda)|esa (?:cifra|afirmacion|respuesta)|"
            r"vermeldt dat|voor (?:die|dat|deze)|waaruit blijkt dat|dat (?:cijfer|antwoord)",
        )
        or len(q.split()) <= 4
    )


def result_request(q):
    return mentions(
        q,
        r"score(?:line)?|final score|final result|full time|risultat\w*|punteggi\w*|"
        r"marcador|resultado|uitslag|eindstand|wie won|who won|quien gano|chi ha vinto",
    ) or (italian_final_whistle(q) and bool(observation_day(q)))


def italian_final_whistle(q):
    # Also called on the original question while choosing a dated feed version.
    return mentions(
        q.replace("’", " ").replace("'", " "),
        r"(?:com[e]?|quanto) (?:[eè] |si [eè] )?(?:finit[ao]|terminat[ao]|conclus[ao]|chius[ao])|"
        r"(?:com[e]?|quanto) (?:[eè] |si [eè] )?andat[ao] (?:la |il |l |in |contro |con )|"
        r"(?:di )?quanto (?:abbiamo|avete|hanno) (?:vinto|perso)|"
        r"tabellino|tabellone (?:finale|al fischio)|(?:al )?(?:triplice fischio|fischio finale)|"
        r"verdetto (?:del campo|finale)|chi (?:l )?ha spuntata|"
        r"(?:per |di )?quanto (?:abbiamo|hanno|avete) pareggiato|"
        r"quanti (?:gol|goal|reti) .*?(?:ciascun\w*|ogni squadra|entrambe)|"
        r"come (?:fin[iì]|termin[oò])|quanti (?:gol|goal|reti) per parte|(?:che|quale) esito",
    )


def italian_score_request(q):
    return (italian_final_whistle(q) or mentions(q, r"risultat\w*|punteggi\w*|tabellone|chi ha vinto|marcador")
            or mentions(q, r"tre punti|un punto") and mentions(q, r"pareggi\w*|vinto|perso|portato a casa")
            or mentions(q, r"in trasferta|in casa") and mentions(q, r"cosa (?:fecero|fece)|come (?:and[òo]|andarono)"))


def english_score_request(q):
    return mentions(q, r"score(?:s|line|board)?|full time|final whistle|(?:final|match) result|who won|"
                       r"how did .* (?:get on|fare|finish|end)|last (?:play|match|game)|(?:share|split) the (?:spoils|points)|"
                       r"(?:take|claim|earn) all three points")


def restricted_fixture(q):
    return restricted_italian_fixture(q.replace("fischio finale", "fischio")) or mentions(
        q, r"historical|first (?:game|match|meeting|win|ever)|debut|playoffs?|"
           r"semi ?final|cup|derby|champions|europa league|uefa"
    )


def restricted_italian_fixture(q):
    # The competition feed's latest league row cannot establish a historical
    # first, a cup fixture or the last meeting in a named derby series.
    return mentions(q, r"storic\w*|inaugural\w*|coppa|champions|uefa|semifinal\w*|sparegg\w*|derby|stracittadin\w*") or mentions(
        q, r"prim[oa] (?:partita|gara|incontro|trasferta|vittoria|sconfitta|pareggio)|"
        r"primissima?\w*|per la prima volta|esordio|debutto|finale (?:di|del|della)"
    )


def asks_club_identity(q):
    """Identify the club described by the supporter, including clues about its history."""
    return mentions(q, r"(?:di |per |a )?(?:quale|che) (?:club|squadra|societa|formazione)|"
                       r"qual e (?:il|la) (?:club|squadra|societa)|di (?:chi|quale squadra) (?:si tratta|parl\w*)|"
                       r"(?:a |per |di )?chi (?:fai il tifo|tifi|siamo|siete|rappresenti|sostieni)|chi (?:e|era) (?:questa|quella|la) (?:squadra|societa)|"
                       r"(?:nome|identita) (?:di (?:questa|quella)|della|del) (?:squadra|societa|club)|(?:che|quale) nome (?:porta|ha) (?:il|la) (?:club|squadra)|"
                       r"(?:identifica|identificare|indovina) (?:il|la) (?:club|squadra|societa)")


def first_top_flight_win(q):
    return (mentions(q, r"first|debut|inaugural|maiden|prima|esordio") and
            mentions(q, r"serie a|top flight|top division|massima serie") and
            mentions(q, r"wins?|won|beat|victor\w*|success|vittori\w*|successo|batt\w*"))


def identify_from_clue(q):
    which_club = mentions(
        q,
        r"which (?:football )?(?:club|team|side)|identify (?:the|this|that) (?:club|team)|"
        r"quale (?:societa|squadra|club)|di quale (?:societa|squadra|club)|"
        r"que (?:equipo|club|entidad)|de que (?:equipo|club)|identifica (?:al |el )?club|"
        r"welke (?:club|ploeg|vereniging)|welk team|om welke club",
    )
    outcome = mentions(
        q,
        r"opponent|against|won|beat|defeat\w*|scored|eliminat\w*|avversari\w*|contro|segn\w*|"
        r"vittori\w*|vinto|vinse|rival|contra|gan\w*|venc\w*|perdio|tegen\w*|won|verloor|versloeg",
    )
    return which_club and not outcome
