"""Refit the sealed models into a new release directory using prior results and frozen parameters."""
import argparse
from datetime import date, datetime
import gzip
import hashlib
import json
from pathlib import Path
import runpy
import tempfile


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def stage(cutoff, data, destination):
    if cutoff.day != 1 or destination.exists():
        raise ValueError("Use a first-of-month cutoff and a new release directory")
    ev = runpy.run_path(str(Path(__file__).with_name("evaluate-forecasts.py")))
    pack = ev["PACK"]
    control = json.loads((pack/"forecast-models.json").read_bytes())
    roster = {}
    for filename in ("matchday", "matchday-europe"):
        roster.update(json.loads(gzip.decompress((pack/(filename+".json.gz")).read_bytes())))
    shadow = {"version":"dc-paired-v1","leagues":{}}
    for code, spec in control["leagues"].items():
        rows, pins = ev["load"](code, data)
        current = f"{code}-2026.json"
        if set(pins) != set(spec["pins"]) or any(digest != spec["pins"][name] for name,digest in pins.items() if name != current):
            raise ValueError(f"{code} historical captures changed; rerun qualification")
        observed = datetime.fromisoformat(json.loads((data/current).read_bytes())["checked"].replace("Z","+00:00"))
        if not date(2026,8,1) <= cutoff <= min(observed.date(), date(2027,6,1)):
            raise ValueError(f"{code} cutoff outside available capture or roster season")
        state = ev["fit"](rows,cutoff,spec["k"],spec["decay"],[spec["recorded_model"],"dixon_coles"])
        def matrix(model):
            return {str(h["id"]):{str(a["id"]):ev["predict"](model,state,h["name"],a["name"])
                    for a in roster[code]["clubs"] if a != h} for h in roster[code]["clubs"]}
        spec.update(pins=pins, cutoff=cutoff.isoformat(), trained_through=max(r[0] for r in rows if r[0]<cutoff).isoformat(),
                    probabilities=matrix(spec["recorded_model"]))
        shadow["leagues"][code] = matrix("dixon_coles")
    control_bytes = encoded(control)
    shadow["control_sha256"] = hashlib.sha256(control_bytes).hexdigest()
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        bundle = Path(tmp)/"bundle"
        bundle.mkdir()
        (bundle/"forecast-models.json").write_bytes(control_bytes)
        (bundle/"forecast-challenger.json").write_bytes(encoded(shadow))
        (bundle/"forecast-draw-trial.json").write_bytes((pack/"forecast-draw-trial.json").read_bytes())
        bundle.rename(destination)
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(destination.iterdir())}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cutoff",required=True,type=date.fromisoformat)
    p.add_argument("--data",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    print(json.dumps(stage(args.cutoff,args.data,args.output),indent=2))
