"""Read the pinned local dataset extracts used by research and staging."""

import gzip
import json
import re
import unicodedata
from collections import defaultdict


def load_rows(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def words(value):
    folded = unicodedata.normalize("NFKD", value.casefold())
    letters = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(re.findall("[a-z0-9]+", letters))


def local_sources(data, code):
    players = load_rows(data / f"local-players-{code}.json.gz")
    ledger = load_rows(data / f"local-matches-{code}.json.gz")
    matches = defaultdict(list)
    for match in ledger["matches"]:
        home, away = match["home"], match["away"]
        score = f"{match['home_goals']}–{match['away_goals']}"
        match_id = match["match_api_id"]
        revision = ledger["database_sha256"]
        passage = dict(
            id=f"local-match-{match_id}",
            title=f"{home} v {away}",
            section=f"{ledger['league']} • {match['season']}",
            language="en",
            publisher="Local football-datasets SQLite archive",
            text=f"{match['date']} | {ledger['league']} | {match['season']} | {home} {score} {away} | Match.match_api_id={match_id}",
            revision=revision,
            url=f"urn:sha256:{revision}#match_api_id={match_id}",
            date=match["date"],
            season=match["season"],
            checked=ledger["captured_utc"],
        )
        for side, cid in enumerate(match["provider_ids"]):
            if cid:
                matches[str(cid)].append(dict(passage, opponent=(home, away)[1 - side]))
    return players, matches


def matching_results(rows, passages, limit=24):
    """Supply scores only where an existing passage names the opponent and era."""
    contexts = [
        (words(p["text"]), set(re.findall(r"\b(?:19|20)\d{2}\b", p["text"])))
        for p in passages
    ]
    ranked = []
    for row in rows:
        opponent = words(row["opponent"])
        years = {row["date"][:4], *row["season"].split("/")}
        matches = sum(
            bool(years & dates) and f" {opponent} " in f" {body} "
            for body, dates in contexts
        )
        if matches:
            ranked.append((matches, row))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["date"], pair[1]["id"]))
    return [p for _, p in ranked[:limit]]
