"""Fit the private Dixon-Coles comparison for the same cutoff and inputs as served Elo."""
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import runpy


def main():
    evaluator = runpy.run_path(str(Path(__file__).with_name("evaluate-forecasts.py")))
    pack = evaluator["PACK"]
    control = (pack / "forecast-models.json").read_bytes()
    roster = {}
    for name in ("matchday", "matchday-europe"):
        roster.update(json.loads(gzip.decompress((pack / (name + ".json.gz")).read_bytes())))
    trial = {"version": "dc-paired-v1", "control_sha256": hashlib.sha256(control).hexdigest(), "leagues": {}}
    for code, league in json.loads(control)["leagues"].items():
        if league["recorded_model"] != "elo":
            continue
        rows, pins = evaluator["load"](code)
        if pins != league["pins"]:
            raise ValueError(f"{code} control inputs changed")
        state = evaluator["fit"](rows, date.fromisoformat(league["cutoff"]), league["k"], league["decay"], ["dixon_coles"])
        teams = roster[code]["clubs"]
        trial["leagues"][code] = {
            str(home["id"]): {str(away["id"]): evaluator["predict"]("dixon_coles", state, home["name"], away["name"])
                              for away in teams if home != away} for home in teams
        }
    target = pack / "forecast-challenger.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(trial, sort_keys=True, separators=(",", ":")), encoding="utf8")
    tmp.replace(target)


if __name__ == "__main__":
    main()
