"""Package football-data observations captured once for the bilingual editions."""

import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import gzip
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline"))
from kg_rag_pipeline.football_data import unpack
from kg_rag_pipeline.league_import import roster_from


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        parsed = parsedate_to_datetime(value)
    if parsed.tzinfo is None:
        raise ValueError("Observation timestamps require a timezone.")
    return (
        parsed.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def build(directory):
    groups = {}
    for code in ("SA", "PD", "DED"):

        def capture(resource):
            return json.loads(
                (directory / f"{code}-{resource}.json").read_text(encoding="utf-8-sig")
            )

        teams = capture("teams")
        body = teams["body"]
        year = int(body["season"]["startDate"][:4])
        roster_from(body, code, year, f"competitions/{code}/teams?season={year}")
        clubs = []
        for row in body["teams"]:
            fields = {
                k: row.get(k)
                for k in (
                    "id",
                    "name",
                    "shortName",
                    "clubColors",
                    "tla",
                    "venue",
                    "crest",
                )
            }
            clubs.append(
                dict(
                    id=row["id"],
                    name=row["name"],
                    short=row.get("shortName") or row["name"],
                    initials=row.get("tla") or row["name"][:3],
                    colors=row.get("clubColors") or "",
                    crest=row.get("crest") or "",
                    venue=row.get("venue"),
                    claims=[],
                    provider_fields=fields,
                )
            )
        feeds = {}
        for resource in ("matches", "standings"):
            observation = capture(resource)
            data = observation["body"]
            season, _ = unpack(f"matchday-{code}-{year}-{resource}", data)
            if season["id"] != body["season"]["id"]:
                raise ValueError(f"{code} roster and {resource} disagree on season ID")
            feeds[resource] = dict(
                checked=timestamp(observation["observed"]), data=data
            )
        groups[code] = dict(
            year=year,
            season=body["season"]["id"],
            competition=body["competition"]["name"],
            roster_checked=timestamp(teams["observed"]),
            clubs=clubs,
            feeds=feeds,
        )
    return gzip.compress(
        json.dumps(
            groups, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8"),
        mtime=0,
    )


def news_origins(directory):
    leagues = {
        "SA": ["legaseriea.it", "figc.it"],
        "PD": ["laliga.com", "rfef.es"],
        "DED": ["eredivisie.nl", "knvb.nl"],
    }
    origins = {}
    for code, league_hosts in leagues.items():
        teams = json.loads((directory / f"{code}-teams.json").read_bytes())["body"][
            "teams"
        ]
        clubs = {}
        for row in teams:
            host = urlsplit(row.get("website") or "").hostname
            names = {host.removeprefix("www.")} if host else set()
            if code == "PD" and row["id"] == 5335:
                names.add(
                    "realracingclub.es"
                )  # Current publisher of Racing's official medical bulletins.
            clubs[str(row["id"])] = sorted(
                h for name in names for h in (name, "www." + name)
            )
        origins[code] = dict(
            clubs=clubs,
            competitions=sorted(
                h for name in [*league_hosts, "uefa.com"] for h in (name, "www." + name)
            ),
        )
    return json.dumps(origins, sort_keys=True, indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--observations", type=Path, default=ROOT / "files/research/europe/observations"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "files/pipeline/kg_rag_pipeline/packs/football/matchday-europe.json.gz",
    )
    args = parser.parse_args()
    identity_rows = {}
    for code in ("SA", "PD", "DED"):
        crosswalk = json.loads(
            (args.observations.parent / f"{code}-identities.json").read_bytes()
        )
        if crosswalk["competition"] != code:
            raise ValueError(f"Crosswalk competition mismatch: {code}")
        for cid, row in crosswalk["clubs"].items():
            identity_rows[f"{code}-{crosswalk['season']}-{cid}"] = row
    args.output.with_name("identities-europe.json").write_bytes(
        (
            json.dumps(identity_rows, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n"
        ).encode("utf8")
    )
    args.output.write_bytes(build(args.observations))
    args.output.with_name("news-origins.json").write_bytes(
        news_origins(args.observations).encode("utf8")
    )
