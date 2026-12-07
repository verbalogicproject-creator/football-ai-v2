"""Apply one league-specific draw-odds multiplier learned strictly on the prior season."""
from collections import defaultdict
import argparse
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import random
import runpy

ev=runpy.run_path(str(Path(__file__).with_name("evaluate-forecasts.py")))
MODELS=ev["MODELS"]
PACK=ev["PACK"]


def adjust(p, offset):
    weights=[p[0], p[1]*math.exp(offset), p[2]]
    return [v/sum(weights) for v in weights]


def estimate(records):
    # Intercept-only logistic calibration with preserved conditional home/away odds.
    observed=sum(y==1 for _,p,y in records)
    lo,hi=-2.,2.
    for _ in range(40):
        mid=(lo+hi)/2
        if sum(adjust(p,mid)[1] for _,p,y in records)<observed:lo=mid
        else:hi=mid
    return (lo+hi)/2


def records(rows,season,params):
    fixtures=[r for r in rows if r[-1]==season]
    values=defaultdict(list)
    for month in sorted({r[0].replace(day=1) for r in fixtures}):
        state=ev["fit"](rows,month,params["k"],params["decay"])
        for d,h,a,x,y,_ in fixtures:
            if d.replace(day=1)!=month:continue
            for model in MODELS:
                values[model].append((d,ev["predict"](model,state,h,a),ev["outcome"](x,y)))
    return values


def interval(differences):
    weeks=defaultdict(list)
    for d,delta in differences:weeks[d.isocalendar()[:2]].append(delta)
    blocks=[(sum(v),len(v)) for v in weeks.values()]
    rng=random.Random(20261206)
    samples=[]
    for _ in range(2000):
        chosen=rng.choices(blocks,k=len(blocks))
        samples.append(sum(s for s,n in chosen)/sum(n for s,n in chosen))
    samples.sort()
    return [samples[50],samples[1949]]


def main():
    models=json.loads((PACK/"forecast-models.json").read_bytes())
    out={}
    for code,params in models["leagues"].items():
        rows,_=ev["load"](code)
        train=records(rows,2024,params)
        test=records(rows,2025,params)
        league={}
        for name in MODELS:
            offset=estimate(train[name])
            base=test[name]
            adjusted=[(adjust(p,offset),y) for _,p,y in base]
            league[name]=dict(validation_draw_odds_multiplier=math.exp(offset),
                metrics=ev["metrics"](adjusted),
                paired_log_loss_delta_ci95=interval([(d,math.log(p[y]/a[y])) for (d,p,y),(a,_) in zip(base,adjusted)]),
                log_loss_vs_frequency_ci95=interval([(d,math.log(f[y]/p[y])) for (d,p,y),(_,f,_) in zip(base,test["frequency"])]))
        out[code]=league
    shadow={code:dict(model=spec["recorded_model"],multiplier=out[code][spec["recorded_model"]]["validation_draw_odds_multiplier"]) for code,spec in models["leagues"].items()}
    (PACK/"forecast-draw-trial.json").write_text(json.dumps(shadow,sort_keys=True),encoding="utf8")
    (ev["ROOT"]/"release/draw-calibration.json").write_text(json.dumps(out,indent=2),encoding="utf8")


if __name__=="__main__":main()
