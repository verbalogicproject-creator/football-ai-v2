"""Capture locally supplied match rows and senior first-team performance facts.

Run with --datasets PATH. The input directory is read-only. Historical results
carry the original database match ID. CSV performance joins require the external
team ID from a captured Wikidata entity and a matching country in team_details.
"""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlencode
from wiki_source_research.captures import capture

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "files/research/europe"
COMP = {
    "SA": ("Italy Serie A", "Italy", {"IT1", "IT2"}),
    "PD": ("Spain LIGA BBVA", "Spain", {"ES1", "ES2"}),
    "DED": ("Netherlands Eredivisie", "Netherlands", {"NL1", "NL2"}),
}


def read(p):
    return json.loads(p.read_bytes())


def write(p, obj):
    data = (
        json.dumps(
            obj,
            ensure_ascii=False,
            sort_keys=True,
            indent=None if p.suffix == ".gz" else 2,
        )
        + "\n"
    ).encode()
    if p.suffix == ".gz":
        data = gzip.compress(data, mtime=0)
    p.write_bytes(data)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def local_digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(directory, state):
    sqlite = directory / "database.sqlite"
    files = {
        name: directory / "2" / name / (name + ".csv")
        for name in ("team_details", "player_profiles", "player_performances")
    }
    hashes = {
        name: local_digest(path) for name, path in dict(files, database=sqlite).items()
    }
    manifest = DATA / "local-dataset-pins.json"
    old = read(manifest) if manifest.exists() else {}
    checked_local = old.get("captured_utc") if old.get("sha256") == hashes else None
    if not checked_local:
        checked_local = datetime.now(timezone.utc).isoformat(timespec="seconds")
    dataset_pin = hashes["database"]
    names = read(DATA / "local-team-names.json")
    clubs = {}
    ext = {}
    for code, (league, country, comps) in COMP.items():
        identities = read(DATA / f"{code}-identities.json")["clubs"]
        clubs[code] = {
            k: dict(entity=r["entity"], titles=r["titles"])
            for k, r in identities.items()
        }
        api = "https://www.wikidata.org/w/api.php?" + urlencode(
            dict(
                action="wbgetentities",
                format="json",
                ids="|".join(sorted(r["entity"] for r in identities.values())),
                props="info|claims",
            )
        )
        checked, blob = capture(state, "local-datasets-2026-27", api)
        entities = json.loads(blob)["entities"]
        for cid, club in clubs[code].items():
            e = entities[club["entity"]]
            external = {
                s["mainsnak"]["datavalue"]["value"]
                for s in e.get("claims", {}).get("P7223", [])
                if s["rank"] != "deprecated" and s["mainsnak"]["snaktype"] == "value"
            }
            if len(external) == 1:
                tm = external.pop()
                if tm in ext:
                    raise ValueError("Ambiguous external team ID")
                ext[tm] = (code, cid)
                club.update(
                    transfermarkt=tm,
                    wikidata_revision=e["lastrevid"],
                    identity_checked=checked,
                )
    details = {r["club_id"]: r for r in rows(files["team_details"])}
    valid = {
        tm: (c, i)
        for tm, (c, i) in ext.items()
        if tm in details and details[tm]["country_name"] == COMP[c][1]
    }
    profiles = {
        r["player_id"]: (re.sub(r" \(\d+\)$", "", r["player_name"]), r["date_of_birth"])
        for r in rows(files["player_profiles"])
    }
    candidates = defaultdict(list)
    for row in rows(files["player_performances"]):
        key = valid.get(row["team_id"])
        if (
            not key
            or row["competition_id"] not in COMP[key[0]][2]
            or row["player_id"] not in profiles
        ):
            continue
        try:
            played = int(float(row["nb_on_pitch"]))
            goals = int(float(row["goals"]))
        except ValueError:
            continue
        if played > 0:
            candidates[key].append(
                (
                    goals,
                    played,
                    row["season_name"],
                    row["player_id"],
                    row["competition_id"],
                    row["competition_name"],
                )
            )
    archive = {c: defaultdict(list) for c in COMP}
    with sqlite3.connect(sqlite.resolve().as_uri() + "?mode=ro", uri=True) as db:
        for code, (league, country, comps) in COMP.items():
            lookup = {n: cid for cid, n in names[code].items()}
            matches = db.execute(
                """select m.match_api_id,m.date,m.season,h.team_long_name,a.team_long_name,
                m.home_team_goal,m.away_team_goal,h.team_api_id,a.team_api_id from Match m
                join League l on l.id=m.league_id join Team h on h.team_api_id=m.home_team_api_id
                join Team a on a.team_api_id=m.away_team_api_id where l.name=? order by m.date,m.match_api_id""",
                (league,),
            )
            ledger = []
            for mid, date, season, home, away, h, a, hid, aid in matches:
                sides = [lookup.get(home), lookup.get(away)]
                if not any(sides):
                    continue
                ledger.append(
                    dict(
                        match_api_id=mid,
                        date=date[:10],
                        season=season,
                        home=home,
                        away=away,
                        home_goals=h,
                        away_goals=a,
                        home_local_id=hid,
                        away_local_id=aid,
                        provider_ids=sides,
                    )
                )
            write(
                DATA / f"local-matches-{code}.json.gz",
                dict(
                    database_sha256=dataset_pin,
                    captured_utc=checked_local,
                    league=league,
                    matches=ledger,
                ),
            )
            for cid, n in names[code].items():
                ids = {
                    r["home_local_id"] if r["home"] == n else r["away_local_id"]
                    for r in ledger
                    if n in (r["home"], r["away"])
                }
                if len(ids) != 1:
                    raise ValueError(
                        f"Unverified local match identity {code} {cid}: {ids}"
                    )
                clubs[code][cid]["sqlite_team_api_id"] = ids.pop()
    for (code, cid), records in candidates.items():
        # Keep a bounded set of season-level corroboration for distinct named players.
        # The rankings select research leads and do not establish club legend status.
        chosen = set()
        tm = clubs[code][cid]["transfermarkt"]
        name = clubs[code][cid]["titles"]["en"]
        for goals, played, season, pid, competition, league in sorted(
            records, reverse=True
        ):
            if pid in chosen:
                continue
            chosen.add(pid)
            player, born = profiles[pid]
            text = f"{player} (player ID {pid}, born {born}) | {name} (team ID {tm}) | {season}, {league} ({competition}) | appearances: {played} | goals: {goals}"
            rev = hashlib.sha256(
                json.dumps([hashes[k] for k in files]).encode()
            ).hexdigest()
            archive[code][cid].append(
                dict(
                    id=f"perf-{tm}-{pid}-{competition}-{season.replace('/','-')}",
                    publisher="Local football-datasets CSV extract",
                    language="en",
                    title=f"{name} · {season} senior competition performance",
                    section="Season appearances and goals",
                    text=text,
                    revision=rev,
                    url=f"urn:sha256:{hashes['player_performances']}#player={pid}&team={tm}&competition={competition}&season={season}",
                    checked=checked_local,
                    attribution="User-supplied local capture; player_performances joined to player_profiles and team_details",
                    team_source=details[tm]["source_url"],
                )
            )
            if len(chosen) == 12:
                break
    for code in COMP:
        write(DATA / f"local-players-{code}.json.gz", archive[code])
    write(manifest, dict(sha256=hashes, clubs=clubs, captured_utc=checked_local))
    print("External team IDs with local country match:", len(valid))
    print(
        "Verified historical SQLite team identities:",
        sum(len(v) for v in names.values()),
    )
    print(
        "Selected player-season records:",
        sum(len(v) for a in archive.values() for v in a.values()),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--datasets", type=Path, required=True)
    ap.add_argument("--state", type=Path, default=ROOT / ".runtime/europe-wiki")
    a = ap.parse_args()
    build(a.datasets, a.state)
