"""Connect a reviewed title-clinching account to an independently identified match row."""
from datetime import date
import re
from . import bilingual_archive, bilingual_intents, bilingual_results, supporter_history


LAST_ROUND = (
    r"final matchday|(?:final|last) (?:day|round) of the season|last match of the season|"
    r"laatste (?:speeldag|speelronde|wedstrijddag)|slotronde|laatste wedstrijd van het seizoen|"
    r"ultima giornata(?: di campionato)?|ultima jornada(?: de liga)?"
)
TITLE_LOSS = (
    r"(?:landstitel|(?:lands)?kampioenschap|titel) (?:\w+ ){0,4}(?:misliep\w*|verspeelde\w*|niet (?:won\w*|behoud\w*|prolongeer\w*))|"
    r"gre(?:ep|pen) (?:\w+ ){0,4}naast (?:de |het )?(?:titel|landstitel|(?:lands)?kampioenschap)"
)
TITLE_REQUEST = (
    r"title decid\w*|title clinch\w*|kampioenswedstrijd|titelbesliss\w*|beslisser om (?:de|het) (?:titel|landstitel|kampioenschap)|"
    r"decisive (?:league )?(?:match|game|fixture)|beslissend\w* (?:wedstrijd|duel|competitiewedstrijd)|"
    r"(?:landstitel|eredivisietitel|kampioenschap) (?:pakte|veiligstelde|besliste)|"
    r"(?:wedstrijd|duel) waarin (?:\w+ ){0,6}(?:kampioen werd|de (?:land)?titel pakte)|"
    r"gara decisiva per lo scudetto|partido decisivo por el titulo|" + TITLE_LOSS
)
TITLE_EVIDENCE = (
    r"(?:won|clinched|secured|claimed) (?:\w+ ){0,6}(?:title|eredivisie|scudetto|championship)|"
    r"(?:title|championship) (?:was )?(?:confirmed|decided|secured)|"
    r"(?:pakte|veroverde|won) (?:\w+ ){0,5}(?:landstitel|eredivisietitel|kampioenschap)|"
    r"(?:lands)?kampioen (?:werd|van nederland)|(?:werd|werden) (?:lands)?kampioen|"
    r"(?:landstitel|kampioenschap) (?:\w+ ){0,4}(?:veiliggesteld|beslist)|"
    r"(?:strijd|titelstrijd) werd (?:\w+ ){0,12}beslist|"
    r"(?:prolongatie|behoud) van (?:de |het )?(?:titel|landstitel|kampioenschap)|"
    r"(?:vinse|conquisto) (?:\w+ ){0,4}(?:scudetto|campionato)|" + TITLE_LOSS
)
OPPONENT_CUE = (
    r"against|over|beat|defeated|away at|home to|lost (?:\w+ ){0,8}(?:to|against)|at|bij|tegen|versloeg|"
    r"(?:verloor|verloren|verlies) (?:\w+ ){0,8}van|met \d+ \d+ van|"
    r"op (?:directe|naaste) (?:concurrent|rivaal)|contro|contra"
)
OTHER_MATCH = (
    r"a week later|next (?:match|week|round)|in the rematch|"
    r"een week later|(?:volgende|daaropvolgende) (?:wedstrijd|speelronde)|in de return"
)
MISSING_SENTENCE_SPACE = re.compile(r"(?<=[a-z]{2}[.!?])(?=[A-ZÀ-Þ])")
MATCH_TRANSITION = re.compile(
    r";\s*|,\s+(?=(?:but|whereas|maar|terwijl)\b)|"
    r"\s*,?\s+(?=(?:(?:but|and|maar|en) )?(?:a week later|een week later|"
    r"the following (?:week|match)|de daaropvolgende (?:week|wedstrijd))\b)",
    re.I,
)
UNSUITABLE_SCORE = (
    r"knvb beker|beker(?:finale|wedstrijd)|cup (?:final|tie|match)|copa del rey|coppa italia|supercup|"
    r"champions league|europa league|half time|halftime|at the break|ruststand|bij rust|in de rust|"
    r"on aggregate|strafschoppen|on penalties|needed (?:a )?\d+ \d+|(?:had |hadden )?\d+ \d+ nodig"
)


def scorelines(text):
    return [tuple(map(int, re.findall(r"\d+", match[0]))) for match in bilingual_archive.SCORELINE.finditer(text)]


def fixture_clauses(passage):
    """Keep a transition between two separately scored events as a hard boundary."""
    sentences = bilingual_archive.SPLIT.split(MISSING_SENTENCE_SPACE.sub(" ", passage))
    for sentence in sentences:
        clauses = MATCH_TRANSITION.split(sentence)
        if sum(bool(scorelines(clause)) for clause in clauses) > 1:
            # Yield separate units, so the qualifier cannot borrow the other event's score.
            yield from clauses
        else:
            yield sentence


def qualified_passage_parts(passage, last_round, decisive):
    """Use a neighboring score only when the qualifying sentence has none."""
    sentences = list(fixture_clauses(passage))
    for idx, sentence in enumerate(sentences):
        text = " ".join(bilingual_archive.words(sentence))
        if last_round and not bilingual_intents.mentions(text, LAST_ROUND):
            continue
        if decisive and not bilingual_intents.mentions(text, TITLE_EVIDENCE):
            continue
        yield (sentence,)
        if scorelines(sentence) or bilingual_intents.mentions(text, OTHER_MATCH):
            continue
        for other in sentences[max(0, idx - 1):idx] + sentences[idx + 1:idx + 2]:
            adjacent = " ".join(bilingual_archive.words(other))
            if not bilingual_intents.mentions(adjacent, OTHER_MATCH):
                yield sentence, other


def passage_dates(parts, language):
    days = {str(day) for part in parts if (day := bilingual_intents.observation_day(part))}
    for part in parts:
        for match in bilingual_results.NUMERIC_DAY.finditer(part):
            first, second, year = (int(match[index]) for index in (1, 3, 4))
            if language == "en" and first <= 12 and second <= 12:
                return None
            month, day = (first, second) if language == "en" and second > 12 else (second, first)
            try:
                days.add(str(date(year, month, day)))
            except ValueError:
                return None
    return days


def decisive_fixture(pilot, query, rows):
    """Match the explicit qualifier to one scored league fixture in the reviewed citations."""
    last_round = bilingual_intents.mentions(query, LAST_ROUND)
    decisive = bilingual_intents.mentions(query, TITLE_REQUEST)
    if not (last_round or decisive):
        return None
    _, group, club = pilot["member"]
    club_id = str(club["id"])
    verified = {}
    for row in rows:
        is_home = row["provider_ids"][0] == club_id
        opponent = row["away"] if is_home else row["home"]
        opponent_id = row["provider_ids"][1 if is_home else 0]
        aliases = {opponent} | {t["short"] for t in group["clubs"] if str(t["id"]) == opponent_id}
        first_word = opponent.split()[0]
        if first_word.isupper() and len(first_word) >= 3:
            aliases.add(first_word)
        names = {" ".join(bilingual_archive.words(alias)) for alias in aliases}
        named = re.compile(rf"\b(?:{OPPONENT_CUE}) (?:the |de |il )?(?:{'|'.join(re.escape(a) for a in sorted(names))})\b")
        score = (row["home_goals"], row["away_goals"])
        year = row["date"][:4]
        start, end = row["season"].split("/")
        season = rf"\b{start}\s*[/–—-]\s*(?:{end}|{end[-2:]})\b"
        for story in pilot["stories"].values():
            renderings = (*story["answer"].values(), *story["followup"].values())
            for ref in story["refs"]:
                citation = supporter_history.EVIDENCE.get(ref, {}).get("source", {})
                for parts in qualified_passage_parts(citation.get("passage", ""), last_round, decisive):
                    sentence = " ".join(parts)
                    text = " ".join(bilingual_archive.words(sentence))
                    if not named.search(text) or bilingual_intents.mentions(text, UNSUITABLE_SCORE):
                        continue
                    scores = scorelines(sentence)
                    if len(scores) != 1 or scores[0] not in {score, score[::-1]}:
                        continue
                    days = passage_dates(parts, citation.get("language"))
                    if days is None or (days and days != {row["date"]}):
                        continue
                    if not days:
                        own_score = score if is_home else score[::-1]
                        outcome = (
                            r"won|beat|defeated|versloeg|won van|vinto|vinse|vencio" if own_score[0] > own_score[1]
                            else r"lost|verloor|perse|perdio" if own_score[0] < own_score[1]
                            else r"drew|draw|gelijkspel|pareggi\w*|empate"
                        )
                        if not any(
                            named.search(rendered)
                            and bilingual_intents.mentions(rendered, outcome)
                            and (re.search(rf"\b{year}\b", rendering) or re.search(season, rendering))
                            and scores[0] in scorelines(rendering)
                            for rendering in renderings
                            if (rendered := " ".join(bilingual_archive.words(rendering)))
                        ):
                            continue
                    _, refs = verified.setdefault(row["match_api_id"], (row, []))
                    if ref not in refs:
                        refs.append(ref)
    return next(iter(verified.values())) if len(verified) == 1 else None


def answer(pilot, question, previous, lang):
    state=previous.get("historical_match", {})
    code,group,club=pilot["member"]
    q=question.casefold().strip(" .?!")
    if state.get("club")==club["id"] and re.fullmatch(r"(?:and in the cup|e in coppa|en in de beker|en in het bekertoernooi)",q):
        story=pilot["stories"].get(state["story"])
        if not story:return None
        text=story["answer"][lang]
        if not re.search(r"cup|coppa|beker",text,re.I):return None
        return [dict(text=text, refs=story["refs"])], dict(previous,language=lang,historical_match=dict(state,competition="cup"))
    if state.get("club")==club["id"] and re.fullmatch(r"why did (?:that|it) matter|waarom was dat belangrijk|perché era importante|in (?:het )?(?:nederlands|english|italiano)|in inglese",q):
        story=pilot["stories"].get(state["story"])
        if not story:return None
        switch=q.startswith("in ")
        field="answer" if switch else "followup"
        facts=[dict(text=story[field][lang],refs=story["refs"])]
        if switch and state.get("row"):facts.insert(0,state["row"])
        return facts,dict(previous,language=lang)
    if not re.fullmatch(r"(?:who did (?:we|"+re.escape(club["short"].casefold())+
                        r") beat to (?:win|clinch|secure) (?:our |the |our first |the first )?(?:league )?title|"
                        r"tegen wie (?:pakte|veroverde) (?:twente|onze club) de (?:eerste )?landstitel|"
                        r"chi abbiamo battuto per vincere (?:il campionato|lo scudetto))(?: (?:in|nel) (?:19|20)\d\d(?:[/–-]\d{2,4})?)?",q):
        return None
    binding=pilot.get("results")
    if not binding:return None
    _,_,_,by_club=bilingual_results.league_index(*binding,code)
    candidates=[]
    requested_year=re.search(r"(?:19|20)\d\d",q)
    for story in pilot["stories"].values():
        if story["topic"]!="defining_victory":continue
        en=story["answer"]["en"]
        if not re.search(r"(?:league title|eredivisie title|scudetto|serie a title|italian championship)",en,re.I):continue
        if requested_year and requested_year[0] not in en:continue
        for r in by_club.get(str(club["id"]),[]):
            home=r["provider_ids"][0]==str(club["id"])
            gf,ga=(r["home_goals"],r["away_goals"]) if home else (r["away_goals"],r["home_goals"])
            if gf<=ga or not re.search(rf"\b{gf}[-–]{ga}\b",en):continue
            year=int(r["season"][:4])
            if not re.search(rf"\b{year}[-/–](?:{year+1}|{str(year+1)[2:]})\b",en):continue
            opponent=r["away" if home else "home"]
            # The account must name the defeated side. A runner-up can also occur in its text.
            aliases=[opponent]+[t["short"] for t in group["clubs"] if str(t["id"])==r["provider_ids"][1 if home else 0]]
            if not any(re.search(r"\b(?:away at|against|beat|over|at home to) "+re.escape(a)+r"\b",en,re.I) for a in aliases):
                if not any(re.search(r"\b(?:away at|against|beat) "+re.escape(a.split()[0])+r"\b",en,re.I) for a in aliases if len(a.split()[0])>=3 and a.split()[0].casefold() not in {"fc","sc","club"}):continue
            candidates.append((story,r,opponent))
    if len(candidates)!=1:return None
    story,r,opponent=candidates[0]
    ledger=bilingual_results.load(*binding)[code]
    text=f"{r['date']} · {r['home']} {r['home_goals']}–{r['away_goals']} {r['away']}"
    row=dict(text=text,refs=[bilingual_results.source(ledger,text,r,f"match_api_id={r['match_api_id']}")])
    facts=[row,dict(text=story["answer"][lang],refs=story["refs"])]
    return facts,dict(language=lang,research_focus=story["id"],historical_match=dict(club=club["id"],opponent=opponent,
                      competition=code,season=r["season"],story=story["id"],row=row))
