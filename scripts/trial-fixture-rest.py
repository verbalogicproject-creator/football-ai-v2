"""Test one observable schedule proxy beside the frozen monthly Elo control."""
import json
import math
from pathlib import Path
import runpy

BASE = runpy.run_path(str(Path(__file__).with_name("evaluate-forecasts.py")))


def records(rows, season, spec):
    previous = {}
    state = None
    month = None
    result = []
    for day, home, away, hg, ag, year in rows:
        if year == season:
            cutoff = day.replace(day=1)
            if cutoff != month:
                state = BASE["fit"](rows,cutoff,spec["k"],spec["decay"],["elo"])
                month = cutoff
            prob = BASE["predict"]("elo",state,home,away)
            gaps = [(day-previous[t]).days if t in previous else None for t in (home,away)]
            observed = all(v is not None and 0 < v <= 21 for v in gaps)
            delta = max(-4,min(4,gaps[0]-gaps[1])) if observed else 0
            result.append((prob,delta,observed,BASE["outcome"](hg,ag)))
        previous[home] = day
        previous[away] = day
    return result


def metrics(rows,weight):
    evaluated = []
    for p,days,_,y in rows:
        shift = math.exp(weight*days)
        tilted = [p[0]*shift,p[1],p[2]/shift]
        evaluated.append(([v/sum(tilted) for v in tilted],y))
    return BASE["metrics"](evaluated)


def main():
    spec = json.loads((BASE["PACK"]/"forecast-models.json").read_bytes())
    report = {"proxy":"Days since previous observed domestic league match. Cup, international duty, travel and lineup information are unobserved.",
              "horizon":"Matchday, previous league games only; historic arrival timestamps unavailable.",
              "weights":[0,.01,.025],"leagues":{}}
    for code,league in spec["leagues"].items():
        rows,pins=BASE["load"](code)
        if pins != league["pins"]:
            raise ValueError("Input pin mismatch")
        val=records(rows,2024,league)
        validation={w:metrics(val,w)["log_loss"] for w in report["weights"]}
        weight=min(validation,key=validation.get)
        test=records(rows,2025,league)
        report["leagues"][code]=dict(selected_weight=weight,validation_loss=validation,
            usable_gaps=sum(r[2] for r in test),baseline=metrics(test,0),challenger=metrics(test,weight))
    (BASE["ROOT"]/"release/fixture-rest-trial.json").write_text(json.dumps(report,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
