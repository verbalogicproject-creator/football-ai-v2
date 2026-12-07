"""Score one pre-match receipt per settled fixture, with paired prospective comparisons."""
import argparse
from collections import defaultdict
import json
import math
import random
from pathlib import Path
import sqlite3
from datetime import datetime


def time(value):
    stamp=datetime.fromisoformat(value.replace("Z","+00:00"))
    if stamp.utcoffset() is None:raise ValueError("Odds require a zoned capture timestamp")
    return stamp


def market(quotes,fixture,issued):
    eligible=[q for q in quotes if q["fixture"]==fixture and q.get("source") and time(q["observed_at"])<=time(issued)]
    if not eligible:return None
    q=max(eligible,key=lambda q:time(q["observed_at"]))
    odds=[q[k] for k in ("home","draw","away")]
    if not all(isinstance(v,(float,int)) and math.isfinite(v) and v>1 for v in odds):
        raise ValueError("Invalid decimal odds")
    return [(1/v)/sum(1/x for x in odds) for v in odds]


def scores(rows):
    size = len(rows)
    if not size:
        return {"n":0}
    actual = sum(y == 1 for p, y in rows)
    picked = [(p, y) for p, y in rows if p[1] > max(p[0], p[2])]
    hits = sum(y == 1 for _, y in picked)
    bins = []
    for low, high in zip((0,.15,.2,.25,.3,.35,.4,.5), (.15,.2,.25,.3,.35,.4,.5,1.01)):
        values = [(p[1], y == 1) for p, y in rows if low <= p[1] < high]
        if values:
            bins.append(dict(low=low, high=min(1.,high), n=len(values),
                             predicted=sum(v for v,_ in values)/len(values),
                             observed=sum(y for _,y in values)/len(values)))
    return dict(n=size, log_loss=sum(-math.log(p[y]) for p,y in rows)/size,
                brier=sum(sum((v-(i==y))**2 for i,v in enumerate(p)) for p,y in rows)/size,
                mean_draw=sum(p[1] for p,_ in rows)/size, actual_draw=actual/size,
                draw_brier=sum((p[1]-(y==1))**2 for p,y in rows)/size, draw_bins=bins,
                draw_recall=hits/actual if actual else None, draw_precision=hits/len(picked) if picked else None)


def comparison(weeks):
    blocks = [(sum(values),len(values)) for values in weeks.values()]
    result = {"match_weeks":len(blocks), "paired_log_loss_delta_ci95":None}
    if len(blocks) >= 2:
        rng = random.Random(20261206)
        samples = []
        for _ in range(2000):
            sample = rng.choices(blocks, k=len(blocks))
            samples.append(sum(v for v,_ in sample)/sum(n for _,n in sample))
        samples.sort()
        result["paired_log_loss_delta_ci95"] = [samples[49],samples[1949]]
    return result


def evaluate(db,quotes=()):
    buckets = defaultdict(lambda: defaultdict(list))
    differences = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    seen = set()
    if not db.execute("select 1 from sqlite_master where name='match_forecasts'").fetchone():
        return {}
    query = """select fixture,club,issued,kickoff,snapshot,result from match_forecasts
               where result is not null order by issued,id"""
    for fixture,club,issued,kickoff,raw,actual in db.execute(query):
        event = json.loads(actual)
        if event["state"] != "finished" or time(issued) >= time(kickoff):
            continue
        score = event["score"]
        y = 0 if score["home"]>score["away"] else 1 if score["home"]==score["away"] else 2
        snap = json.loads(raw)
        control = snap["probabilities"]
        group = (club.split("-")[0],snap["version"],snap["news_trial_version"])
        week = time(kickoff).isocalendar()[:2]
        variants = [("results",control,None), ("news",snap["news_trial"],"results_on_news"),
                    ("draw_calibrated",snap.get("draw_trial"),"results_on_draw_trial"),
                    ("dixon_coles",snap.get("dixon_coles_trial"),"results_on_dixon_coles"),
                    ("market",market(quotes,fixture,issued),"results_on_market")]
        for name, probs, paired in variants:
            key = (fixture,kickoff,name)
            if probs is None or key in seen:
                continue
            seen.add(key)
            buckets[group][name].append((probs,y))
            if paired:
                buckets[group][paired].append((control,y))
                differences[group][name][week].append(math.log(control[y]/probs[y]))
    report = {}
    for group, models in buckets.items():
        metrics = {name:scores(rows) for name,rows in models.items()}
        for name, weeks in differences[group].items():
            metrics[name].update(comparison(weeks))
        report["/".join(group)] = metrics
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("project_db",type=Path);p.add_argument("--odds",type=Path)
    a=p.parse_args()
    with sqlite3.connect(a.project_db.resolve().as_uri()+"?mode=ro",uri=True) as db:
        print(json.dumps(evaluate(db,json.loads(a.odds.read_bytes()) if a.odds else []),indent=2))
