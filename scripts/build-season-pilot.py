"""Compile a reviewed bilingual season manifest into a reproducible, offline supporter pack."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from wiki_source_research import reader
from kg_rag_pipeline.supporter_guard import directive

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("manifest", type=Path)
parser.add_argument("--cache", type=Path, required=True)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
manifest = json.loads(args.manifest.read_text(encoding="utf8"))
args.cache.mkdir(parents=True, exist_ok=True)
sources = {}


def cite(source):
    if directive(source):
        raise ValueError("Source requires review")
    ref = (
        "history-"
        + hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()[:32]
    )
    sources[ref] = {"source": source}
    return ref


def revision(club, lang):
    title, rev = club["pages"][lang]
    cache = args.cache / f"{lang}-{rev}.json"
    if cache.exists():
        page, blocks = json.loads(cache.read_text(encoding="utf8"))
    else:
        page = reader.resolve(title, lang)
        parsed = reader.fetch(lang, action="parse", oldid=rev, prop="text|revid")[
            "parse"
        ]
        if parsed["pageid"] != page["pageid"] or parsed["revid"] != rev:
            raise ValueError("Revision mismatch")
        page.update(
            revision=rev,
            url=f"https://{lang}.wikipedia.org/wiki/Special:PermanentLink/{rev}",
        )
        blocks = reader.passages(parsed["text"])
        cache.write_text(json.dumps([page, blocks]), encoding="utf8")
    if (page["entity"], page["revision"], page["language"]) != (
        club["entity"],
        rev,
        lang,
    ):
        raise ValueError("Club identity or revision mismatch")
    return page, blocks


def historical(club):
    result = {}
    for lang in ("en", "he"):
        page, blocks = revision(club, lang)

        def add(topic, block, value):
            source = {
                k: page[k]
                for k in (
                    "title",
                    "language",
                    "revision",
                    "url",
                    "pageid",
                    "attribution",
                )
            }
            source.update(
                type="wikipedia", section=block["section"], passage=block["text"]
            )
            result.setdefault(topic, {})[lang] = [value, [cite(source)]]

        for topic, labels in {
            "ground": ("Ground", "אצטדיון"),
            "founded": ("Founded", "תאריך ייסוד"),
            "nickname": ("Nicknames", "כינוי"),
        }.items():
            label = labels[lang == "he"]
            row = next(
                b
                for b in blocks
                if b.get("table", {}).get("infobox")
                and b["text"].startswith(label + " | ")
            )
            add(topic, row, row["text"].split(" | ", 1)[1].split(";")[0])
        data = club["championship"]
        anchor = data["anchor" if lang == "en" else "heanchor"]
        row = next(b for b in blocks if anchor in b["text"])
        add("championship", row, data["season"])
        coach = data["coach" if lang == "en" else "hcoach"]
        if coach in row["text"] and (
            lang == "he"
            or re.search(r"(coach|manager)\s+" + re.escape(coach), row["text"], re.I)
        ):
            add("coach", row, coach)
        for b in blocks:
            if (
                b["tag"] == "p"
                and 60 <= len(b["text"]) <= 850
                and b["section"] != "Lead"
            ):
                topic = "section/" + b["section"]
                if lang not in result.get(topic, {}):
                    add(topic, b, b["text"])
    if "en" not in result["coach"]:
        result["coach"]["en"] = [
            club["championship"]["coach"],
            result["coach"]["he"][1],
        ]
    return result


clubs = []
for c in manifest["clubs"]:
    clubs.append(
        dict(
            id=f"{manifest['provider']}-{manifest['season_id']}-{c['team']}",
            name=c["name"],
            short=c["name"],
            initials=c["initials"],
            colors=c["colors"],
            crest="",
            he=c["he"],
            entity=c["entity"],
            provider_url=f"https://www.football.org.il/en/team-details/?season_id={manifest['season_id']}&team_id={c['team']}",
            answers=historical(c),
        )
    )
fixture = manifest["fixture"]
lines = (
    (args.manifest.parent / f"{fixture['game']}.txt")
    .read_text(encoding="utf8")
    .splitlines()
)


def field(label, passage):
    return cite(
        dict(
            type="primary",
            publisher="Israel Football Association",
            title=f"Match {fixture['game']}",
            url=fixture["url"],
            checked=fixture["checked"],
            passage=passage,
            location={"answer_field": label},
            sha256=hashlib.sha256(passage.encode()).hexdigest(),
        )
    )


scoreline = next(
    line
    for line in lines
    if re.search(r"\d : .+\d$", line) and not line.startswith("Half:")
)
halfline = next(line for line in lines if line.startswith("Half:"))
score = [int(x) for x in re.findall(r"\d+", scoreline)]
match = dict(
    fixture,
    score=score,
    venue=lines[lines.index(halfline) + 2],
    score_ref=field("Final score", scoreline),
    half_ref=field("Half-time score", halfline),
)
timeline = " ".join(
    x
    for x in lines[lines.index(next(s for s in lines if "## Timeline" in s)) :]
    if x and x != "Image"
)
events = []
for minute, side, name, he in fixture["events"]:
    event = re.search(
        rf"Goal {minute} Minute {re.escape(name)} \(\d+\) [^#]+?(?= (?:Card|Goal|Substitution|Minute) |$)",
        timeline,
    )
    if not event:
        raise ValueError(f"Missing goal event for {name}")
    entry = dict(
        minute=minute, side=side, en=name, he=he, ref=field("Goal event", event[0])
    )
    replacement = next(
        (
            s
            for s in lines
            if name in s
            and f"Replacer Minute" in s
            and re.search(re.escape(name) + r" Replacer Minute", s)
        ),
        None,
    )
    if replacement:
        entry["sub_ref"] = field("Substitutions", replacement)
    events.append(entry)
match["events"] = events
half_score = [int(x) for x in re.findall(r"\d+", halfline)]
half_events = [e for e in events if e["minute"] <= 45]
timeline_score = [
    sum(e["side"] == side for e in half_events) for side in ("home", "away")
]
match.update(
    half_score=half_score,
    half_conflict=half_score != timeline_score,
    first_half_refs=[e["ref"] for e in half_events],
)
if score != [sum(e["side"] == s for e in events) for s in ("home", "away")]:
    raise ValueError("Official final score and captured goals disagree")
for heading in (
    "Home Starting Lineup",
    "Guest Starting Lineup",
    "Home Replacements",
    "Guest Replacements",
):
    pos = lines.index("## " + heading)
    match.setdefault("lineups", {})[heading] = field(heading, lines[pos + 1])
pack = dict(
    code=manifest["provider"],
    name=manifest["competition"],
    season=manifest["season"],
    clubs=clubs,
    match=match,
    sources=sources,
)
with tempfile.NamedTemporaryFile(
    mode="w", encoding="utf8", dir=args.output.parent, delete=False
) as output:
    json.dump(pack, output, ensure_ascii=False, sort_keys=True)
os.replace(output.name, args.output)
