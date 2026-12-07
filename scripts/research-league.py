"""Build an offline supporter research edition from a season-scoped provider roster."""

import argparse
from datetime import date
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
import tempfile
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from wiki_source_research.captures import (
    archive_source,
    identity,
    identity_batch,
    read_indexed,
    revision_index,
)
from wiki_source_research.research import digest, norm, read_revision, research

PACKS = (
    Path(__file__).resolve().parents[1]
    / "files/pipeline/kg_rag_pipeline/packs/football"
)


def read_json(path):
    data = path.read_bytes()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return json.loads(data)


def roster(path, competition, season):
    data = read_json(path)
    body = data.get("body", data)
    if "teams" in body:
        if body["competition"]["code"] != competition:
            raise ValueError("Provider competition mismatch")
        year = date.fromisoformat(body["season"]["startDate"]).year
        clubs = body["teams"]
        if "url" in data:
            parsed = urlsplit(data["url"])
            if (parsed.scheme, parsed.netloc, parsed.path, parse_qs(parsed.query)) != (
                "https",
                "api.football-data.org",
                f"/v4/competitions/{competition}/teams",
                {"season": [str(year)]},
            ):
                raise ValueError("Roster source must match its competition and season")
        origin = dict(
            url=data.get(
                "url",
                f"https://api.football-data.org/v4/competitions/{competition}/teams?season={year}",
            ),
            checked=data.get("observed"),
            sha256=digest(body),
        )
    else:
        # Matchday snapshots are keyed by provider code.
        group = body[competition]
        year, clubs = group["year"], group["clubs"]
        origin = dict(
            url=f"https://api.football-data.org/v4/competitions/{competition}/teams?season={year}",
            checked=group.get("roster_checked"),
            sha256=digest(clubs),
        )
    if season is not None and year != season:
        raise ValueError("Roster season mismatch")
    if not clubs or any(
        type(c["id"]) is not int or c["id"] <= 0 or not c["name"] for c in clubs
    ):
        raise ValueError("Roster must contain named provider clubs")
    if len(clubs) != len({c["id"] for c in clubs}):
        raise ValueError("Duplicate provider club ID")
    return year, clubs, origin


def scoped(path, competition, season):
    data = read_json(path)
    if (data["competition"], data["season"]) != (competition, season):
        raise ValueError("Reviewed input belongs to a different competition or season")
    return data


def merge_bundles(bundles, verified):
    bundle = dict(bundles[0])
    labels = {}
    claims, gaps, topics = [], [], set()
    for b in bundles:
        if b["subject"]["id"] != verified["entity"]:
            raise ValueError("Wikipedia resolved to a different Wikidata identity")
        for e in b["entities"]:
            labels.setdefault(e["id"], []).append(e["label"])
        topics.update(b["topics"])
        claims.extend(b["claims"])
        gaps.extend(b["gaps"])
    entities = []
    for identifier, names in labels.items():
        entity = dict(id=identifier, label=names[0])
        aliases = set(names[1:])
        if identifier == verified["entity"]:
            aliases.update(verified["aliases"])
        aliases.discard(names[0])
        if aliases:
            entity["aliases"] = sorted(aliases)
        entities.append(entity)
    return {
        **bundle,
        "entities": entities,
        "claims": claims,
        "gaps": gaps,
        "topics": sorted(topics),
        "identity": verified,
    }


def add_archives(bundle, archive, key, state, edition):
    for row in archive.get("clubs", {}).get(key, []):
        source = archive_source(state, edition, row, archive["approved_hosts"])
        value = row.get("value", source["passage"])
        if value not in source["passage"] or not value:
            raise ValueError("Archive claim must be present in its captured passage")
        bundle["claims"].append(
            dict(
                subject=bundle["subject"]["id"],
                object=None,
                predicate="research_fact",
                topic=row["topic"],
                value=value,
                question=row["question"],
                focus=bundle["subject"]["label"],
                status="accepted",
                source=source,
                valid_at=row.get("valid_at"),
            )
        )
        bundle["topics"] = sorted(set(bundle["topics"]) | {row["topic"]})


def archive_passages(state, edition, lang, title, revision):
    dbfile = state / (digest(["pages", edition, lang]) + ".sqlite")
    with closing(sqlite3.connect(dbfile)) as db:
        row = db.execute(
            "select data from pages where title=?", (f"{title}#oldid={revision}",)
        ).fetchone()
    page, blocks = json.loads(row[0])
    if page["revision"] != revision or page["language"] != lang:
        raise ValueError("Archive pin mismatch")
    ignored = re.compile(
        r"external links|references|bibliograf|enlaces externos|referencias|note e riferimenti|externe links|voetnoten|literatuur",
        re.I,
    )
    sections = defaultdict(list)
    seen = set()
    for block in blocks:
        section = " / ".join(block["path"]) or block["section"]
        table = block.get("table", {})
        field = table.get("row_label", "").casefold()
        identity_field = table.get("infobox") and field in {
            "full name",
            "nickname(s)",
            "nicknames",
            "founded",
            "ground",
            "stadium",
            "stadio",
            "fondazione",
            "soprannomi",
            "nombre",
            "nombre completo",
            "apodo(s)",
            "fundación",
            "estadio",
            "volledige naam",
            "bijnaam",
            "opgericht",
            "stadion",
        }
        if ignored.search(section) or (
            not identity_field and (block["tag"] != "p" or len(block["text"]) < 45)
        ):
            continue
        # Keep verbatim spans, with sentence boundaries where possible.
        for span in re.findall(r".{1,1399}(?:[.!?](?=\s|$)|\s|$)", block["text"]):
            span = span.strip()
            if span in seen or (not identity_field and len(span) < 30):
                continue
            seen.add(span)
            if identity_field:
                section = "Infobox / " + table["row_label"]
            sections[section].append(
                dict(
                    id=f"wp-{lang}-{revision}-" + digest([section, span])[:16],
                    publisher="Wikipedia",
                    title=title,
                    section=section,
                    text=span,
                    language=lang,
                    url=page["url"],
                    revision=revision,
                    checked=page["checked"],
                    attribution=page["attribution"],
                )
            )
    # Round-robin across sections so long early histories do not crowd out rivalries and supporter culture.
    passages = []
    for i in range(max(map(len, sections.values()), default=0)):
        for parts in sections.values():
            if i < len(parts):
                passages.append(parts[i])
                if len(passages) == 140:
                    return passages
    return passages


def compile_edition(args):
    season, clubs, origin = roster(args.roster, args.competition, args.season)
    keys = {str(c["id"]) for c in clubs}
    languages = args.languages.split(",")
    if languages != ["en"] and (
        len(languages) != 2
        or languages[0] != "en"
        or languages[1] not in {"es", "it", "nl"}
    ):
        raise ValueError("Use en, en,it, en,es or en,nl")
    crosswalk = (
        scoped(args.crosswalk, args.competition, season)["clubs"]
        if args.crosswalk
        else {}
    )
    if len(languages) > 1 and not crosswalk:
        raise ValueError("Bilingual research requires a reviewed Wikidata crosswalk")
    if args.pilot_club:
        selected = {str(n) for n in args.pilot_club}
        if not selected <= keys:
            raise ValueError("Pilot includes a nonmember")
    else:
        selected = keys
    if args.crosswalk and (
        not selected <= crosswalk.keys()
        or not crosswalk.keys() <= keys
        or len({r["entity"] for r in crosswalk.values()}) != len(crosswalk)
    ):
        raise ValueError("Crosswalk must uniquely map all selected roster members")
    if args.sources and not crosswalk:
        raise ValueError("Archive assignments require a reviewed identity crosswalk")
    archive = scoped(args.sources, args.competition, season) if args.sources else {}
    if not set(archive.get("clubs", {})) <= keys:
        raise ValueError("Archive assignments include an unknown provider club")
    overrides = read_json(args.titles) if args.titles else {}
    edition = {}
    if args.club:
        edition = read_json(args.output)
        if (
            str(args.club) not in keys
            or set(edition) != keys
            or any(
                (
                    b["destination"]["competition"],
                    b["destination"]["season"],
                    str(b["destination"]["club_id"]),
                )
                != (args.competition, season, key)
                or b.get("languages", ["en"]) != languages
                for key, b in edition.items()
            )
        ):
            raise ValueError(
                "Refresh requires a complete existing edition in the same scope and languages"
            )
        selected = {str(args.club)}
    archive_rows = {}
    selected_rows = [crosswalk[k] for k in sorted(selected)] if crosswalk else []
    pinned = bool(selected_rows) and all(
        type(r.get("revisions", {}).get(lang)) is int
        for r in selected_rows
        for lang in languages
    )
    if args.archive_output:
        if not pinned or args.output.resolve() == args.archive_output.resolve():
            raise ValueError(
                "Archive export requires pinned revisions and a separate output path"
            )
        if args.club:
            archive_rows = read_json(args.archive_output)
            if set(archive_rows) != keys:
                raise ValueError("Refresh requires a complete existing archive")
            archive_rows[str(args.club)] = []
    bulk = len(selected_rows) > 2
    batch = (
        identity_batch(args.state, args.edition, selected_rows, languages)
        if bulk
        else None
    )
    pins = (
        revision_index(args.state, args.edition, selected_rows, languages)
        if bulk and pinned
        else {}
    )
    for club in clubs:
        key = str(club["id"])
        if key not in selected:
            continue
        if crosswalk:
            verified = identity(
                args.state, args.edition, crosswalk[key], languages, batch=batch
            )
            bundles = []
            for lang in languages:
                title = verified["titles"][lang]
                rev = crosswalk[key].get("revisions", {}).get(lang)

                def read(name):
                    if name == title and (lang, rev) in pins:
                        return read_indexed(args.state, args.edition, pins[lang, rev])
                    return read_revision(name, lang, rev if name == title else None)

                bundles.append(
                    research(
                        args.state,
                        title,
                        "club",
                        edition=args.edition,
                        language=lang,
                        read=read,
                        revision=rev,
                        max_pages=args.max_pages,
                        seconds=180,
                    )
                )
                if args.archive_output:
                    archive_rows.setdefault(key, []).extend(
                        archive_passages(args.state, args.edition, lang, title, rev)
                    )
            bundle = merge_bundles(bundles, verified)
            bundle.update(languages=languages, roster_source=origin)
            add_archives(bundle, archive, key, args.state, args.edition)
            if args.archive_output:
                for claim in bundle["claims"]:
                    source = claim["source"]
                    if source.get("type") != "primary":
                        continue
                    archive_rows[key].append(
                        {
                            **{
                                name: source[name]
                                for name in (
                                    "title",
                                    "language",
                                    "url",
                                    "revision",
                                    "checked",
                                    "publisher",
                                )
                            },
                            "id": "archive-"
                            + digest(
                                [source["url"], source["revision"], source["passage"]]
                            )[:24],
                            "text": source["passage"],
                            "section": claim["topic"],
                            "attribution": source["publisher"],
                            "published": source.get("published"),
                            "origin_group": source["origin_group"],
                        }
                    )
        else:
            title = overrides.get(
                key, club["name"].replace("AFC", "A.F.C.").replace(" FC", " F.C.")
            )
            bundle = research(
                args.state,
                title,
                "club",
                edition=args.edition,
                max_pages=args.max_pages,
            )

            def normalize(name):
                return norm(name.replace(".", "").replace("&", "and"))

            if key not in overrides and normalize(
                bundle["subject"]["label"]
            ) != normalize(club["name"]):
                raise ValueError(
                    f"Review the Wikipedia identity of {club['name']} and supply a title override"
                )
        bundle["destination"] = dict(
            club_id=club["id"],
            club_name=club["name"],
            season=season,
            competition=args.competition,
            project="default",
        )
        if crosswalk:
            # Two seasons can bind the same historical passages to different rosters.
            bundle["job_id"] = digest(
                {k: v for k, v in bundle.items() if k != "job_id"}
            )[:32]
        edition[key] = bundle
        print(
            key,
            club["name"],
            len(bundle["claims"]),
            "claims,",
            len(bundle["gaps"]),
            "gaps",
            flush=True,
        )
    expected = keys if args.club else selected
    if set(edition) != expected:
        raise ValueError("Incomplete edition")
    if args.archive_output:
        if set(archive_rows) != expected or any(
            not rows for rows in archive_rows.values()
        ):
            raise ValueError("Incomplete archive")
        write_gzip(args.archive_output, archive_rows)
    write_gzip(args.output, edition)


def write_gzip(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(
                gzip.compress(json.dumps(data, ensure_ascii=False).encode(), mtime=0)
            )
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("competition")
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--edition", default="1")
    p.add_argument("--season", type=int, help="Season start year")
    p.add_argument("--roster", type=Path, default=PACKS / "matchday.json.gz")
    p.add_argument(
        "--languages",
        default="en",
        help="English or English and local language, e.g. en,it",
    )
    p.add_argument(
        "--crosswalk",
        type=Path,
        help="Reviewed provider IDs, Wikidata entities and Wikipedia sitelink titles",
    )
    p.add_argument(
        "--sources",
        type=Path,
        help="Reviewed archive excerpts and pinned OpenFootball result selectors",
    )
    p.add_argument(
        "--archive-output",
        type=Path,
        help="Export the original revision-bound paragraphs for researchers",
    )
    group = p.add_mutually_exclusive_group()
    group.add_argument(
        "--club", type=int, help="Refresh one club in an existing complete edition"
    )
    group.add_argument(
        "--pilot-club",
        type=int,
        action="append",
        help="Build a separate pilot edition for selected roster members",
    )
    p.add_argument("--max-pages", type=int, default=3)
    p.add_argument(
        "--titles",
        type=Path,
        help="Reviewed provider ID to Wikipedia title overrides for the English edition",
    )
    args = p.parse_args()
    try:
        compile_edition(args)
    except HTTPError as exc:
        if exc.code in (429, 503):
            p.exit(
                1,
                f"Provider paused the batch. Retry after {exc.headers.get('Retry-After', 'a cooldown')} seconds.\n",
            )
        p.exit(1, f"Provider HTTP {exc.code}; resume with the same state directory.\n")
    except (KeyError, ValueError, OSError) as exc:
        p.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
