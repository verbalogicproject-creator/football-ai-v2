"""A challenger can start after the control without losing its paired fixture."""
import json
from pathlib import Path
import runpy
import sqlite3

import pytest


def test_paired_receipts_ignore_warmup_and_late_prices():
    evaluate = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/score-forecast-receipts.py"))["evaluate"]
    with sqlite3.connect(":memory:") as db:
        db.execute("create table match_forecasts(id integer primary key,fixture,club,issued,kickoff,snapshot,result)")
        for fixture,day,home in [(1,"09",1),(2,"21",2)]:
            base = dict(probabilities=[.55,.25,.2],news_trial=[.55,.25,.2],version="test",news_trial_version="one")
            actual = json.dumps(dict(state="finished",score=dict(home=home,away=1)))
            for hour in (9,10):
                snap = dict(base)
                if hour==10:
                    snap.update(dixon_coles_trial=[.45,.35,.2],draw_trial=[.47,.33,.2])
                db.execute("insert into match_forecasts values(null,?,?,?,?,?,?)",(fixture,"PL-2026-64",
                    f"2026-12-{day}T{hour:02}:00:00Z",f"2026-12-{day}T14:00:00Z",json.dumps(snap),actual))
        odds = [dict(fixture=1,source="test",observed_at="2026-12-09T09:30:00Z",home=2,draw=3,away=4),
                dict(fixture=2,source="test",observed_at="2026-12-21T15:00:00Z",home=2,draw=3,away=4)]
        result = evaluate(db,odds)["PL/test/one"]
    assert result["results"]["n"]==result["draw_calibrated"]["n"]==result["dixon_coles"]["n"]==2
    assert result["results_on_market"]["n"]==result["market"]["n"]==1
    assert result["market"]["paired_log_loss_delta_ci95"] is None
    assert result["dixon_coles"]["match_weeks"]==2
    assert result["dixon_coles"]["draw_brier"]==pytest.approx((.65**2+.35**2)/2)
    assert result["results"]["draw_precision"] is None
