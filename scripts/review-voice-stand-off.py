"""Create anonymous held-out threads and a separate answer key. Score before opening the key."""

import argparse
import json
from pathlib import Path
import random
import statistics
import math

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("results", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
models = {}
for path in sorted(args.results.glob("*.json")):
    run = json.loads(path.read_text(encoding="utf8"))
    if len(run["threads"]) != 12 or len(run.get("plants", [])) != 3:
        raise SystemExit(f"Incomplete run: {path}")
    models[run["model"]] = run
if len(models) != 5:
    raise SystemExit("Expected five completed candidates")
order = list(models)
random.Random(104).shuffle(order)
key = dict(zip("ABCDE", order))
review = []
metrics = []
for t in range(6, 12):
    for alias, model in key.items():
        thread = models[model]["threads"][t]
        review.append(
            dict(
                alias=alias,
                thread=t,
                turns=[
                    dict(
                        question=r["question"],
                        answer=r["response"],
                        expected=r["expected"],
                        fallback=r["mode"] == "offline",
                    )
                    for r in thread["rows"]
                ],
            )
        )
for model, b in models.items():
    held = [r for th in b["threads"] if th["split"] == "held-out" for r in th["rows"]]
    times = sorted(r["persona"]["voice_seconds"] for r in held)
    metrics.append(
        dict(
            model=model,
            accepted=sum(r["mode"] != "offline" for r in held),
            plants_rejected=sum(p["rejected"] for p in b["plants"]),
            cold=b["cold"],
            median=statistics.median(times),
            p95=times[math.ceil(0.95 * len(times)) - 1],
        )
    )
for name, value in [("blind", review), ("key", key), ("metrics", metrics)]:
    (args.output / (name + ".json")).write_text(
        json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8"
    )
