"""Choose a localized passage or reviewed answer for a specific historical question."""
from functools import lru_cache
from http.client import HTTPException
import logging
import math
import os
from pathlib import Path
import re
from zipfile import BadZipFile

from . import bilingual_archive as archive
from . import bilingual_hybrid as hybrid
from . import matchday, supporter_history


@lru_cache(maxsize=64)
def archive_keys(path, stamp, club):
    db = archive.index(path, stamp, club)
    return {db.citation(key)[0]: key for key in db.rows}


@lru_cache(maxsize=256)
def rank_documents(port, question, documents):
    model = hybrid.local_reranker(port)
    result = model.call("rerank", {"query": question, "documents": list(documents)})["results"]
    if sorted(item["index"] for item in result) != list(range(len(documents))):
        raise ValueError("Incomplete sentence ranking")
    ranked = sorted(((item["relevance_score"], item["index"]) for item in result), reverse=True)
    if not all(math.isfinite(score) for score, _ in ranked):
        raise ValueError("Invalid sentence ranking score")
    return ranked


def contrasting_match(pilot, question, lang, facts):
    """Locate the asked-about result when a cited paragraph describes both matches."""
    clauses = re.split(r",\s*(?:rather than|as opposed to|unlike|a differenza (?:di|del\w*)|dopo che)\b",
                       question, maxsplit=1, flags=re.I)
    if len(clauses) != 2 or not re.search(r"\b(?:which|who|quale|chi)\b", clauses[0], re.I):
        return None
    scores = archive.SCORELINE.findall(clauses[0])
    if len(scores) != 1:
        return None
    target = re.findall(r"\d+", scores[0])
    group = pilot["member"][1]
    opponents = matchday.mentioned_serie_a_ids(group, clauses[0]) - {pilot["member"][2]["id"]}
    choices = {}
    for fact in facts:
        for ref in fact["refs"]:
            source = supporter_history.EVIDENCE.get(ref, {}).get("source", {})
            if source.get("language") != lang:
                continue
            for sentence in archive.SPLIT.split(source.get("passage", "")):
                if not any(re.findall(r"\d+", score) == target for score in archive.SCORELINE.findall(sentence)):
                    continue
                if opponents <= matchday.mentioned_serie_a_ids(group, sentence):
                    choices[sentence] = ref
    if len(choices) == 1:
        quote, ref = next(iter(choices.items()))
        return dict(text=quote, refs=[ref]), dict(language=lang)
    return None


def historical_evidence(pilot, question, lang, facts, intent):
    code, _, team = pilot["member"]
    port = os.environ.get(f"FOOTBALL_{code}_EVIDENCE_PORT")
    if not port or not pilot.get("archive") or os.getenv(f"FOOTBALL_{code}_RETRIEVAL") != "dense":
        return None
    if intent not in {None, "gap", "story", "archive", "identity", "identified_club", "aliases", "ground"}:
        return None
    try:
        path = Path(os.environ[f"FOOTBALL_{code}_INDEX"])
        model_port = int(os.getenv("FOOTBALL_EMBED_PORT", "18051"))
        index = hybrid.open_index(path, path.stat().st_mtime_ns, model_port)
        location, stamp, _ = pilot["archive"]
        if (index.pins["edition"] != pilot["edition_sha"]
                or index.pins["archive"] != hybrid.cached_digest(location, stamp)):
            return None
        ranked = index.rank(team["id"], question, "fusion")
        refs = list(dict.fromkeys([*ranked, *(r for fact in facts for r in fact["refs"])]))
        db = archive.index(*pilot["archive"])
        keys = archive_keys(*pilot["archive"])

        def source(ref):
            if ref in keys:
                return db.citation(keys[ref])[1]
            return supporter_history.EVIDENCE.get(ref, {}).get("source")

        requested_teams = (matchday.mentioned_serie_a_ids(pilot["member"][1], question) - {team["id"]}
                           if code == "SA" else set())
        options = {}
        for story in pilot["stories"].values():
            if not set(story["refs"]).intersection(refs):
                continue
            text = story["answer"][lang]
            more = story["followup"][lang]
            if more != text:
                text += " " + more
            if requested_teams and not requested_teams.issubset(matchday.mentioned_serie_a_ids(
                pilot["member"][1], " ".join([*story["answer"].values(), *story["followup"].values()])
            )):
                continue
            options.setdefault(text, (story["refs"], "", {"research_focus": story["id"], "field": "both"}))

        for ref in refs:
            record = source(ref)
            if not record or record.get("language") != lang:
                continue
            body = record.get("passage", "")
            if not body or body.startswith("{"):
                continue
            if requested_teams and not requested_teams.issubset(matchday.mentioned_serie_a_ids(
                pilot["member"][1], record.get("section", "") + " " + body
            )):
                continue
            sentences = archive.SPLIT.split(body)
            for i, sentence in enumerate(sentences):
                quote = sentence.strip()
                if i + 1 < len(sentences) and (len(quote) < 65 or len(sentences) == 2):
                    quote += " " + sentences[i + 1].strip()
                if 9 <= len(quote) <= 1400:
                    focus = {"archive_hit": {"id": keys[ref], "quote": quote}} if ref in keys else {}
                    options.setdefault(quote, ([ref], record.get("section", ""), focus))
        if not options:
            return None
        items = list(options.items())
        documents = tuple((section + " " + text).strip() for text, (_, section, _) in items)
        ranking = rank_documents(int(port), question, documents)
        confidence, winner = ranking[0]
        if confidence < 0.48:
            return None
        archive.record_stage("historical-evidence", (
            dict(ref=r, source=source(r), extraction=items[i][0], score=score)
            for score, i in ranking for r in items[i][1][0]
        ))
        text, (selected, _, focus) = items[winner]
        citations = [db.source(keys[r]) if r in keys else r for r in selected]
        return dict(text=text, refs=citations), dict(focus, language=lang)
    except (KeyError, ValueError, IndexError, OSError, HTTPException, BadZipFile, RuntimeError) as exc:
        logging.getLogger(__name__).warning("Historical evidence unavailable (%s)", type(exc).__name__)
        return None
