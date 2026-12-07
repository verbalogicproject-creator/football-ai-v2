"""Compile the frozen six-club pilot using only the captured passages and reviewed renderings."""

from pathlib import Path
import gzip
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "files/research/europe"
PACKS = ROOT / "files/pipeline/kg_rag_pipeline/packs/football"


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def build():
    for name, digest in load(DATA / "freeze.json").items():
        if hashlib.sha256((DATA / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen research input changed: {name}")
    scripts = load(DATA / "pilot-stories.json")
    reviewed_claims = load(DATA / "pilot-claims.json")
    packs = {}
    for packet in load(DATA / "pilot.json"):
        code, sid = packet["id"].split("-")
        lang = packet["language"]
        roster = load(DATA / "observations" / f"{code}-teams.json")["body"]
        team = next(t for t in roster["teams"] if t["id"] == int(sid))
        identity = load(DATA / f"{code}-identities.json")["clubs"][sid]
        pack = packs.setdefault(
            code,
            dict(
                code=code,
                name=roster["competition"]["name"],
                season=2026,
                language=lang,
                clubs=[],
                passages={},
            ),
        )
        club = dict(
            id=team["id"],
            name=team["name"],
            entity=identity["entity"],
            aliases=identity["aliases"],
            stories=[],
        )
        pack["clubs"].append(club)
        for row in packet["passages"]:
            pid = row["id"]
            passage = {k: v for k, v in row.items() if k not in ("id", "text")}
            pack["passages"][pid] = dict(passage, passage=row["text"])
        for (
            topic,
            refs,
            question,
            local_q,
            answer,
            local_a,
            detail,
            local_detail,
        ) in scripts[packet["id"]]:
            story = dict(
                id=topic,
                topic=topic,
                refs=refs.split(),
                questions={"en": [question], lang: [local_q]},
                answer={"en": answer, lang: local_a},
                followup={"en": detail, lang: local_detail},
            )
            if not set(story["refs"]) <= {p["id"] for p in packet["passages"]}:
                raise ValueError(f"Missing evidence for {sid} {topic}")
            if topic == "rivalry":
                story["rivalIds"] = {"107": [584], "559": [90]}[sid]
            claims = []
            available = {p["id"] for p in packet["passages"]}
            for label, en, local, citations in reviewed_claims[packet["id"]][topic]:
                if not citations or not set(citations) <= available:
                    raise ValueError(f"Missing claim evidence for {label}")
                claims.append(
                    dict(id=label, text={"en": en, lang: local}, refs=citations)
                )
            story["claims"] = claims
            club["stories"].append(story)
        if sid == "678":
            story = next(s for s in club["stories"] if s["topic"] == "news_history")
            club["news"] = [
                dict(
                    id="godts-2024-11-18",
                    subject="Mika Godts",
                    kind="availability",
                    published="2024-11-18T00:00:00Z",
                    refs=story["refs"],
                    text=story["answer"],
                    effect=-1,
                )
            ]
    for code, pack in packs.items():
        supplement = DATA / f"pilot-archive-{code}.json.gz"
        if supplement.exists():
            accepted = json.loads(gzip.decompress(supplement.read_bytes()))
            pack["passages"].update(accepted["passages"])
            for club in pack["clubs"]:
                club["stories"].extend(accepted["stories"][str(club["id"])])
        (PACKS / f"bilingual-{code}.json").write_bytes(
            (json.dumps(pack, ensure_ascii=False, indent=2) + "\n").encode("utf8")
        )


if __name__ == "__main__":
    build()
