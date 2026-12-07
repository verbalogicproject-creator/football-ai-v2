"""Question-to-source lookup for released and freshly researched club knowledge."""

import gzip
import json
import os
from pathlib import Path
import re

from . import fan_voice, supporter_guard
from .wiki_bundles import bundle_claim
try:
    from nlke import evidence
except ImportError:
    evidence = None

PACKS = {}
CLAIMS = {}
EVIDENCE = {}
STORIES = {}
pack_dir = Path(__file__).parent / "packs/football"
for path in [
    *sorted(pack_dir.glob("research-*.json.gz")),
    *sorted(pack_dir.glob("stories-*.json.gz")),
]:
    stories = path.name.startswith("stories-")
    for key, bundle in json.loads(gzip.decompress(path.read_bytes())).items():
        club_id = int(key)
        if not stories:
            PACKS[club_id] = bundle
        catalogue = STORIES if stories else CLAIMS
        for i, raw in enumerate(bundle["claims"]):
            if raw["status"] == "accepted":
                item = bundle_claim(bundle, i)
                item["ref"] = f"history-{bundle['job_id']}-{i}"
                catalogue.setdefault(club_id, []).append(item)
                EVIDENCE[item["ref"]] = item


def words(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def retrieval_mode():
    return os.environ.get("NLKE_EVIDENCE_FALLBACK", "fields") if evidence else "off"


def fallback(question, club, claims, focus, variant):
    scorer = bool(re.fullmatch(r"(?:and )?(?:who (?:scored|got the (?:goal|winner))|who was the scorer)", words(question)))
    candidates = [c for c in claims if not c.get("required_focus") or c["required_focus"] == focus]
    if scorer:
        if not focus:
            return [], "clarify"
        candidates = [c for c in candidates if c["focus"] == focus
                      and re.search(r"who .*scor|who scored|goal.?scorer", c["question"], re.I)]
        if not candidates:
            return [], "missing_scorer"
    rows = []
    for i, c in enumerate(candidates):
        src = c["source"]
        reviewed = " ".join([c["question"], *c.get("aliases", [])])
        labels = [src["title"], src.get("section", ""), c["focus"], c["topic"],
                  *src.get("location", {}).get("path", []), *c.get("subject_entity", {}).get("aliases", [])]
        rows.append((i, c["value"], reviewed, " ".join(str(v) for v in labels), src["passage"]))
    key, outcome = evidence.select(question, rows, variant,
                                   ignore=evidence.terms(club.get("short") or club.get("name", "")))
    return ([candidates[key]] if key is not None else []), outcome


def answer(question, club, entries, previous, *, english_league=True):
    imported = [
        c
        for e in entries
        if e["club"]["id"] == club["id"]
        for c in e["claims"]
        if c.get("question")
    ]
    released = CLAIMS.get(club["id"], [])
    stories = STORIES.get(club["id"], [])
    q = words(question)
    focus = previous.get("research_focus")

    def matching(claims):
        return [
            c
            for c in claims
            if q in {words(c["question"]), *map(words, c.get("aliases", []))}
            and (not c.get("required_focus") or c["required_focus"] == focus)
        ]

    rows = [*imported, *released]
    matches = matching(imported) or matching(released) or matching(stories)
    if not matches and focus:
        matches = [
            c
            for c in rows
            if c["focus"] == focus and q in map(words, c.get("followups", []))
        ]
    if not matches:
        aliases = {
            "when were we founded": "when was the club founded",
            "what is our ground": "where do we play",
        }
        matches = [c for c in rows if words(c["question"]) == aliases.get(q)]
    route = "exact"
    variant = retrieval_mode()
    if not matches and english_league and variant in {"raw", "fields"}:
        matches, outcome = fallback(question, club, [*rows, *stories], focus, variant)
        route = "lexical"
        if not matches and outcome == "clarify":
            prompt = "Which person, ground or match do you mean?"
            return dict(response=prompt, facts=[dict(text=prompt, refs=[])], mood="neutral",
                        opponent=None, discussion=previous, evidence=dict(outcome="clarify", unresolved=question, passages=[]))
        if outcome == "missing_scorer":
            text = "The saved account doesn't name the scorer."
            return dict(response=text, facts=[dict(text=text, refs=[])], mood="neutral",
                        opponent=None, discussion=previous, evidence=dict(outcome="missing", unresolved=question, passages=[]))
    if not matches:
        return None
    if len({(c["subject"], c["value"]) for c in matches}) > 1:
        options = sorted(
            {c["question"] + " (" + c["source"]["title"] + ")" for c in matches}
        )
        prompt = "Which record do you mean? " + " / ".join(options)
        return dict(
            response=prompt,
            facts=[dict(text=prompt, refs=[])],
            mood="neutral",
            opponent=None,
            discussion=previous,
        )
    item = matches[0]
    return dict(
        response=item["value"],
        facts=[dict(text=item["value"], refs=[item["ref"]])],
        opponent=None,
        mood="neutral",
        discussion=dict(research_focus=item["focus"]),
        evidence=dict(outcome="answered", route=route, passages=[item["ref"]],
                      revision=item["source"].get("revision") or item["source"].get("sha256")),
    )


def live(workspace, project, member, question, focus, envfile, publish):
    try:
        from wiki_source_research.research import research, google_titles
        from wiki_source_research.selection import model_selector
    except ImportError:
        raise ValueError(
            "Install the wiki-source research package on the Football-AI server."
        )
    code, group, club = member
    base = PACKS.get(club["id"])
    title = (
        base["subject"]["label"]
        if base
        else club["name"].replace("AFC", "A.F.C.").replace(" FC", " F.C.")
    )
    key = fan_voice.credential(envfile)
    bundle = research(
        workspace / "research" / project,
        title,
        "club",
        question=question,
        focus=focus,
        edition=base["job_id"] if base else f"{code}-{group['year']}",
        max_pages=3,
        select=model_selector(key) if key else None,
        search=google_titles,
        exclude_block=supporter_guard.directive,
        policy_version="supporter-1",
    )
    if base and bundle["subject"]["id"] != base["subject"]["id"]:
        raise ValueError("Wikipedia identity changed. Review the club mapping.")
    if not base and words(bundle["subject"]["label"].replace(".", "")) != words(
        club["name"].replace(".", "")
    ):
        raise ValueError(
            "Review the Wikipedia title against the provider's season roster."
        )
    if bundle["claims"]:
        destination = dict(
            project=project,
            competition=code,
            season=group["year"],
            club_id=club["id"],
            club_name=club["name"],
        )
        publish(project, {**bundle, "destination": destination})
    return bundle
