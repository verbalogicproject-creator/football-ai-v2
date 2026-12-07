"""Pin provider-confirmed results from one season for offline forecast evaluation."""
import argparse
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "files/pipeline"))
from kg_rag_pipeline import football_data as fd

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("year", type=int)
    p.add_argument("--env-file", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    for league in ("PL", "SA", "DED"):
        endpoint = f"competitions/{league}/matches?season={args.year}"
        body = fd.fetch(endpoint, args.env_file)
        checked = fd.utc()
        rows = []
        for game in body["matches"]:
            if game["status"] != "FINISHED" or game["utcDate"] >= checked:
                continue
            score = game["score"]["fullTime"]
            rows.append(dict(date=game["utcDate"][:10], team1=game["homeTeam"]["name"],
                             team2=game["awayTeam"]["name"], id=game["id"],
                             score={"ft": [score["home"], score["away"]]}))
        target = args.output / f"{league}-{args.year}.json"
        with target.open("x", encoding="utf8") as f:
            json.dump(dict(url="https://api.football-data.org/v4/"+endpoint, checked=checked,
                           matches=rows), f, ensure_ascii=False, separators=(",", ":"))
        print(league, len(rows), target)
