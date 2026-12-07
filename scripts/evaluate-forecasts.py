"""Walk forward by calendar month, tune on 2024/25, score the sealed 2025/26 season."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import gzip
import hashlib
import importlib.metadata
import json
from math import exp
from pathlib import Path

import numpy as np
from penaltyblog.models import DixonColesGoalModel, PoissonGoalsModel

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "files/research/forecast"
PACK = ROOT / "files/pipeline/kg_rag_pipeline/packs/football"
VERSION = "monthly-v1"
MODELS = ("frequency", "elo", "poisson", "dixon_coles")
ALIASES = {"FC Twente":"FC Twente '65", "AZ Alkmaar":"AZ", "PSV Eindhoven":"PSV",
           "NEC Nijmegen":"NEC", "Feyenoord":"Feyenoord Rotterdam", "sc Heerenveen":"SC Heerenveen",
           "SC Cambuur":"SC Cambuur-Leeuwarden"}


def load(code, data_dir=DATA):
    short = {"PL":"en.1", "SA":"it.1", "DED":"nl.1"}[code]
    result, pins = [], {}
    for season in range(2022,2027):
        name = f"{season}-{str(season+1)[2:]}-{short}.json" if season<2024 else f"{code}-{season}.json"
        data = (data_dir/name).read_bytes()
        pins[name] = hashlib.sha256(data).hexdigest()
        rows = json.loads(data)["matches"]
        pairs = set()
        for row in rows:
            h,a = [ALIASES.get(row[t],row[t]) for t in ("team1","team2")]
            score = row["score"]["ft"]
            if h==a or (h,a) in pairs or len(score)!=2 or any(type(v)!=int or v<0 for v in score):
                raise ValueError(f"Invalid result {name} {h} {a}")
            pairs.add((h,a))
            result.append((date.fromisoformat(row["date"]),h,a,*score,season))
        if season<2026 and len(pairs)!=(306 if code=="DED" else 380):
            raise ValueError(f"Incomplete season {name}")
    return sorted(result),pins


def outcome(h,a):
    return 0 if h>a else (1 if h==a else 2)


def fit(rows, cutoff, k, decay, needed=MODELS):
    train=[r for r in rows if 0<(cutoff-r[0]).days<=730]
    if not train:
        raise ValueError("No pre-cutoff results")
    counts=Counter(outcome(r[3],r[4]) for r in train)
    freq=[(counts[i]+1)/(len(train)+3) for i in range(3)]
    ratings=defaultdict(lambda:1500.)
    for _,h,a,x,y,_ in train:
        chance=1/(1+10**((ratings[a]-ratings[h]-65)/400))
        delta=k*((1 if x>y else .5 if x==y else 0)-chance)
        ratings[h]+=delta
        ratings[a]-=delta
    fitted={}
    for name,cls in (("poisson",PoissonGoalsModel),("dixon_coles",DixonColesGoalModel)):
        if name in needed:
            weights=np.array([exp(-decay*(cutoff-r[0]).days) if name=="dixon_coles" else 1. for r in train])
            model=cls(*[np.array([r[i] for r in train]) for i in (3,4,1,2)],weights=weights)
            model.fit()
            fitted[name]=model
    return freq,dict(ratings),fitted


def predict(model, state, home, away):
    freq,ratings,fitted=state
    if model=="frequency":return freq
    if model=="elo":
        odds=10**((ratings.get(home,1500)-ratings.get(away,1500)+65)/400)
        draw=freq[1]*4*odds/(1+odds)**2
        return [(1-draw)*odds/(1+odds),draw,(1-draw)/(1+odds)]
    if home not in ratings or away not in ratings:return freq
    try:
        return list(map(float,fitted[model].predict(home,away,normalize=True).home_draw_away))
    except ValueError as exc:
        if model!="dixon_coles" or "negative probabilities" not in str(exc):
            raise
        # Dixon-Coles tau factors can be negative for extreme intensities.
        fitted["invalid_grids"]=fitted.get("invalid_grids",0)+1
        return freq


def metrics(records):
    n=len(records)
    probs=np.array([p for p,y in records])
    actual=np.eye(3)[[y for p,y in records]]
    if not np.allclose(probs.sum(axis=1),1) or not (probs>0).all():
        raise ValueError("Invalid probability vector")
    bins=[]
    for lower in (0,.15,.2,.25,.3,.35,.4,.5):
        upper=next((v for v in (.15,.2,.25,.3,.35,.4,.5,1.01) if v>lower),1.01)
        mask=(probs[:,1]>=lower)&(probs[:,1]<upper)
        if mask.any():bins.append(dict(low=lower,high=upper,n=int(mask.sum()),forecast=float(probs[mask,1].mean()),observed=float(actual[mask,1].mean())))
    picks=probs.argmax(1)==1
    hits=int(actual[picks,1].sum())
    return dict(n=n,draw_bins=bins,draw_top_picks=int(picks.sum()),draw_hits=hits,actual_draws=int(actual[:,1].sum()),
                draw_brier=float(np.square(probs[:,1]-actual[:,1]).mean()),log_loss=float(-np.sum(actual*np.log(probs))/n),
                brier=float(np.square(probs-actual).sum()/n), draw_predicted=float(probs[:,1].mean()),
                draw_observed=float(actual[:,1].mean()),accuracy=float((probs.argmax(1)==actual.argmax(1)).mean()))


def evaluate(rows,season,k,decay,models):
    fixtures=[r for r in rows if r[-1]==season]
    results=defaultdict(list)
    invalid=0
    for month in sorted({r[0].replace(day=1) for r in fixtures}):
        state=fit(rows,month,k,decay,models)
        for d,h,a,x,y,_ in fixtures:
            if d.replace(day=1)==month:
                for model in models:results[model].append((predict(model,state,h,a),outcome(x,y)))
        invalid+=state[2].get("invalid_grids",0)
    scores={model:metrics(records) for model,records in results.items()}
    if "dixon_coles" in scores:scores["dixon_coles"]["invalid_grid_fallbacks"]=invalid
    return scores


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    args=p.parse_args()
    output={"version":VERSION,"penaltyblog":importlib.metadata.version("penaltyblog"),"leagues":{}}
    matchday={}
    for file in ("matchday","matchday-europe"):
        matchday.update(json.loads(gzip.decompress((PACK/(file+".json.gz")).read_bytes())))
    for code in ("PL","SA","DED"):
        rows,pins=load(code)
        trials={}
        for label,values in (("elo",[12,24]),("dixon_coles",[.001,.003])):
            trials[label]={v:evaluate(rows,2024,v if label=="elo" else 12,v if label=="dixon_coles" else .001,[label])[label] for v in values}
        k,decay=[min(trials[label],key=lambda v:trials[label][v]["log_loss"]) for label in ("elo","dixon_coles")]
        scores=evaluate(rows,2025,k,decay,MODELS)
        base=scores["frequency"]
        eligible=[m for m in MODELS[1:] if scores[m]["log_loss"]<base["log_loss"] and scores[m]["brier"]<=base["brier"]]
        selected=eligible[0] if eligible else None
        private=selected or "elo"
        # Run the serving model on the same monthly schedule as the holdout.
        cutoff=args.as_of.replace(day=1)
        state=fit(rows,cutoff,k,decay,[private])
        teams=matchday[code]["clubs"]
        predictions={str(home["id"]):{str(away["id"]):predict(private,state,home["name"],away["name"])
                                     for away in teams if away!=home} for home in teams}
        report=dict(validation=trials,k=k,decay=decay,holdout="2025/26",scores=scores,
                    selected=selected,recorded_model=private,odds_pairs=0,pins=pins,
                    cutoff=cutoff.isoformat(),trained_through=max(r[0] for r in rows if r[0]<cutoff).isoformat(),
                    probabilities=predictions)
        output["leagues"][code]=report
        print(code,selected,scores,flush=True)
    (PACK/"forecast-models.json").write_text(json.dumps(output,sort_keys=True,separators=(",",":")),encoding="utf8")


if __name__=="__main__":main()
