"""Conditional Poisson challenger with Gamma-Poisson shrinkage of venue-specific goal rates."""
from collections import defaultdict
from datetime import timedelta
import json
from math import exp, log
from pathlib import Path
import runpy

from scipy.stats import skellam

BASE = runpy.run_path(str(Path(__file__).with_name("evaluate-forecasts.py")))
BOOT = runpy.run_path(str(Path(__file__).with_name("test-draw-calibration.py")))["interval"]


def trial(rows, season, prior, control):
    fixtures = [row for row in rows if row[-1] == season]
    records = []
    for month in sorted({r[0].replace(day=1) for r in fixtures}):
        history = [r for r in rows if month - timedelta(days=730) <= r[0] < month]
        elo = BASE["fit"](rows, month, control["k"], control["decay"], ["elo"])
        totals = [sum(r[i] for r in history) / len(history) for i in (3, 4)]
        stats = defaultdict(lambda: [0, 0, 0])
        for _, home, away, x, y, _ in history:
            for side, team in (("home",home), ("away",away)):
                entry = stats[side, team]
                entry[0] += 1
                entry[1] += x
                entry[2] += y
        for day, home, away, x, y, _ in fixtures:
            if day.replace(day=1) != month:
                continue
            rates = []
            for i, avg in enumerate(totals, 1):
                rate = avg
                for key in (("home", home), ("away", away)):
                    count, *goals = stats[key]
                    rate *= (goals[i-1] + prior * avg) / ((count + prior) * avg)
                rates.append(rate)
            draw = float(skellam.pmf(0, *rates))
            away_win = float(skellam.cdf(-1, *rates))
            pred = [1 - draw - away_win, draw, away_win]
            ref = BASE["predict"]("elo", elo, home, away)
            records.append((day, pred, BASE["outcome"](x,y), ref))
    return records


def main():
    model = json.loads((BASE["PACK"] / "forecast-models.json").read_bytes())
    receipt = {"method":"Venue-specific attack and defence rates shrunk to league goal rates. Independent Poisson goal difference.",
               "research":"https://discovery.ucl.ac.uk/id/eprint/16040/", "implementation":"Original empirical shrinkage approximation; separate from the paper's hierarchical posterior.",
               "window_days":730, "tune_season":"2024/25","evaluation_season":"2025/26 (exploratory reuse)","leagues":{}}
    for code, spec in model["leagues"].items():
        rows, pins = BASE["load"](code)
        if pins != spec["pins"]:
            raise ValueError("Inputs differ from the control")
        validation = {}
        for prior in (4, 12, 24):
            results = trial(rows, 2024, prior, spec)
            validation[prior] = BASE["metrics"]([(p,y) for _,p,y,_ in results])["log_loss"]
        prior = min(validation, key=validation.get)
        results = trial(rows, 2025, prior, spec)
        baseline = BASE["metrics"]([(ref,y) for _,_,y,ref in results])
        if abs(baseline["log_loss"] - spec["scores"]["elo"]["log_loss"]) > 1e-10:
            raise ValueError("Paired control differs from the sealed benchmark")
        metrics = BASE["metrics"]([(p,y) for _,p,y,_ in results])
        receipt["leagues"][code] = dict(prior_games=prior, validation_loss=validation, metrics=metrics,
            control=baseline, pins=pins, paired_log_loss_delta_ci95=BOOT([(d,log(ref[y]/p[y])) for d,p,y,ref in results]))
    (BASE["ROOT"]/"release/pooled-forecast-trial.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
