"""Build an isolated IFA supporter pack from reviewed, pinned evidence."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile

from kg_rag_pipeline.supporter_guard import directive

BASE = Path(__file__).resolve().parents[1] / "files/pipeline/kg_rag_pipeline/packs/football/season-ifa.json"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as candidate:
        candidate.write(json.dumps(data, ensure_ascii=False, sort_keys=True).encode())
    Path(candidate.name).replace(path)


class Staging:
    def __init__(self, root):
        self.root = root
        self.pack = load(BASE)
        self.pilot = {club["id"]: club for club in self.pack["clubs"]}
        self.pack["clubs"] = []
        self.roster = load(root / "sources/roster.json")
        if (self.roster["league_id"], self.roster["season_id"], self.roster["season"]) != (40, 28, "2026-27"):
            raise ValueError("Expected the 2026–27 IFA Premier League membership capture")
        self.teams = {row["team_id"]: row for row in self.roster["roster"]}
        if len(self.teams) != 14 or len(self.roster["roster"]) != 14:
            raise ValueError("Expected 14 distinct IFA team IDs")
        self.pack["membership"] = {
            f"ifa-28-{team}": [row["name"], *row.get("aliases", [])]
            for team, row in self.teams.items()
        }
        match = self.pack["match"]
        match["date_ref"] = self.primary(
            path="ifa-pilot-web.txt", passage="2/12/2026 | 8:31 PM",
            url=match["url"], language="en", field=f"Match {match['game']} · date and kickoff",
        )
        self.round_ref = self.primary(
            path="ifa-pilot-web.txt", passage="Round 13[Select]",
            url=self.roster["table_url"], language="en", field="Premier League table · round selector",
        )

    def cite(self, source):
        if not source.get("passage", "").strip() or directive(source):
            raise ValueError("Source requires passage review")
        ref = "history-" + sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()[:32]
        self.pack["sources"][ref] = {"source": source}
        return ref

    def primary(self, *, path, passage, url, language, field, checked=None):
        capture = (self.root / "sources" / path).read_bytes()
        if passage not in capture.decode("utf8"):
            raise ValueError(f"Passage missing from {path}: {field}")
        if not url.startswith("https://www.football.org.il/"):
            raise ValueError("Expected an official IFA URL")
        return self.cite(dict(
            type="primary", publisher="Israel Football Association", title=field,
            url=url, language=language, checked=checked or self.roster["captured_at"],
            season="2026-27", passage=passage, sha256=sha256(passage.encode()).hexdigest(),
            capture_sha256=sha256(capture).hexdigest(), location={"answer_field": field},
        ))

    def wikipedia(self, page, block):
        return self.cite(dict(
            type="wikipedia", **{k: page[k] for k in (
                "title", "language", "revision", "url", "pageid", "attribution", "checked"
            )}, section=block["section"], passage=block["text"],
        ))

    def fixture(self, game):
        sources = game["sources"]
        venue = {}
        for source in sources:
            lang = source["language"]
            delimiter = {"en": r" Stadium (.*?) Time ", "he": r" אצטדיון (.*?) שעה "}[lang]
            if value := re.search(delimiter, source["passage"]):
                venue[lang] = value[1]
        venue.update(game.get("venue_display", {}))
        return dict(
            date=game["date"], opponent=game["opponent"], names=game["names"],
            score=game.get("score"), venue=venue,
            conflicts=game.get("conflicts", {}), refs=[self.primary(**source) for source in sources],
        )

    def history(self, reviewed, club):
        pinned = {}
        for lang in ("en", "he"):
            revision = reviewed["pages"][lang]
            page, blocks = load(self.root / "sources/wiki" / f"{lang}-{revision}.json")
            if (page["entity"], page["revision"], page["language"]) != (club["entity"], revision, lang):
                raise ValueError(f"Mismatched history for {club['id']} ({lang})")
            pinned[lang] = page, blocks
        for lang in ("en", "he"):
            for topic, selected in reviewed.get("history", {}).get(lang, {}).items():
                page, blocks = pinned[selected.get("source_language", lang)]
                block = next((b for b in blocks if selected["anchor"] in b["text"]), None)
                if not block:
                    raise ValueError(f"Missing history for {club['id']} ({lang}/{topic})")
                ref = selected.get("retain_ref")
                if ref:
                    original = self.pack["sources"][ref]["source"]
                    if (original["revision"], original["passage"]) != (page["revision"], block["text"]):
                        raise ValueError(f"Prior citation differs from the capture: {ref}")
                else:
                    ref = self.wikipedia(page, block)
                extras = []
                for supporting in selected.get("supporting", []):
                    other_page, other_blocks = pinned[supporting["language"]]
                    other = next((b for b in other_blocks if supporting["anchor"] in b["text"]), None)
                    if not other:
                        raise ValueError(f"Missing supporting history for {club['id']} ({lang}/{topic})")
                    extras.append(self.wikipedia(other_page, other))
                values = club["answers"].setdefault(topic, {})
                previous = values.get(lang, [None, []])[1] if selected.get("retain_previous") else []
                values[lang] = [selected["value"], list(dict.fromkeys([ref, *extras, *previous]))]

    def add_club(self, reviewed):
        team = reviewed["team_id"]
        row = self.teams[team]
        key = f"ifa-28-{team}"
        url = f"https://www.football.org.il/en/team-details/?season_id=28&team_id={team}"
        if any(c["id"] == key or c["entity"] == reviewed["entity"] for c in self.pack["clubs"]):
            raise ValueError(f"Duplicate club or Wikipedia entity: {key}")
        if not re.fullmatch(r"Q[1-9][0-9]*", reviewed["entity"]):
            raise ValueError(f"Missing Wikidata identity for {key}")
        club = self.pilot.get(key) or dict(
            id=key, provider_url=url, name=reviewed["en"], short=reviewed["en"], he=reviewed["he"], crest="",
            initials=reviewed["initials"], colors=reviewed["colors"], entity=reviewed["entity"], answers={},
        )
        if club["entity"] != reviewed["entity"]:
            raise ValueError(f"Pilot binding changed for {key}")
        if not isinstance(club["colors"], str) or len(club["colors"].split(" / ")) != 2:
            raise ValueError(f"Club colours must use the supporter roster format: {key}")
        self.history(reviewed, club)
        self.pack["membership"][key].extend([club["name"], club["he"], *reviewed.get("aliases", [])])
        roster_ref = self.primary(path="ifa-pilot-web.txt", passage=row["passage"],
                                  url=self.roster["table_url"], language="en", field="Premier League table · Round 13")
        club["answers"]["identity"] = {"en": [club["name"], [roster_ref]], "he": [club["he"], [roster_ref]]}
        if reviewed.get("fixtures"):
            team_page = reviewed["fixtures"][0]["sources"][0]["path"]
            club["identity_ref"] = self.primary(
                path=team_page, passage=f"{row['name']} ({url})", url=url, language="en",
                field=f"{row['name']} · IFA team {team}",
            )
        club["standing"] = dict(
            position=row["position"], points=row["points"], played=row["played"],
            round=13, checked=self.roster["captured_at"][:10], ref=roster_ref, round_ref=self.round_ref,
        )
        standing = re.search(r"Wins (\d+) Tie (\d+) Losses (\d+) Goal (\d+)-(\d+)", row["passage"])
        club["standing"].update(zip(("won", "drawn", "lost", "goals_for", "goals_against"), map(int, standing.groups())))
        club["fixtures"] = [self.fixture(game) for game in reviewed.get("fixtures", [])]
        if upcoming := reviewed.get("next_fixture"):
            club["next_fixture"] = dict(self.fixture(upcoming), kickoff=upcoming["kickoff"])
        club["history_years"] = reviewed.get("history_years", {})
        club["gaps"] = reviewed.get("gaps", [])
        self.pack["clubs"].append(club)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--reviewed", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() == BASE.resolve():
        parser.error("the preview cannot overwrite the packaged edition")
    stage = Staging(args.root)
    for reviewed in load(args.reviewed)["clubs"]:
        stage.add_club(reviewed)
    if stage.pilot.keys() - {c["id"] for c in stage.pack["clubs"]}:
        raise ValueError("A staged edition must retain both archived-fixture clubs")
    save(args.output, stage.pack)
    print(f"Staged {len(stage.pack['clubs'])} clubs, SHA-256 {sha256(args.output.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
