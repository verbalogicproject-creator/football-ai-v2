"""Issue immutable before-kickoff receipts from the qualified monthly model."""
from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from . import daily_news, football_data as fd

ARTIFACT=Path(__file__).parent/"packs/football/forecast-models.json"
COMPETITIONS = {"PL", "SA", "DED"}
HISTORY_LIMIT = 20
PRIVATE_FIELDS = (
    "news_trial", "news_trial_version", "draw_trial", "draw_multiplier",
    "dixon_coles_trial", "dixon_coles_revision",
)


@lru_cache(maxsize=2)
def model_file(stamp):
    data=ARTIFACT.read_bytes()
    return json.loads(data),sha256(data).hexdigest()


@lru_cache(maxsize=2)
def trial_file(path, stamp):
    data = path.read_bytes()
    return json.loads(data), sha256(data).hexdigest()


def schema(db):
    db.execute("""create table if not exists match_forecasts(
        id text primary key,club text,fixture integer,kickoff text,issued text,visible integer,
        snapshot text,result text)""")
    db.execute("create index if not exists forecast_fixture on match_forecasts(club,fixture)")


def reconcile(db, club, now):
    code, year, _ = club.split("-")
    latest = db.execute(
        "select v.id,v.data,s.checked from feed_state s join feed_versions v on s.version=v.id where s.resource=?",
        (f"matchday-{code}-{year}-matches",),
    ).fetchone()
    if not latest:
        return
    version, data, checked = latest
    seen_at = daily_news.instant(checked)
    if seen_at > daily_news.instant(now):
        return
    games = {game["id"]: game for game in json.loads(data)["matches"]}
    rows = db.execute(
        "select id,fixture,kickoff,issued,snapshot,result from match_forecasts where club=?", (club,)
    ).fetchall()
    for key, fixture, kickoff, issued, snapshot, raw_result in rows:
        game = games.get(fixture)
        if not game or seen_at < daily_news.instant(issued):
            continue
        planned = json.loads(snapshot)["fixture"]
        if (game["homeTeam"]["id"], game["awayTeam"]["id"]) != (planned["home_id"], planned["away_id"]):
            continue
        previous = json.loads(raw_result) if raw_result else None
        if previous and (previous["state"] != "finished" or seen_at <= daily_news.instant(previous["checked"])):
            continue
        kickoff_at = daily_news.instant(kickoff)
        same_kickoff = daily_news.instant(game["utcDate"]) == kickoff_at
        status = game["status"]
        ref = fd.ref({"version": version}, fixture)
        if status == "FINISHED" and same_kickoff and seen_at >= kickoff_at:
            score = game["score"]["fullTime"]
            if not all(type(score.get(side)) is int and score[side] >= 0 for side in ("home", "away")):
                continue
            if previous and score == previous["score"]:
                continue
            result = dict(state="finished", score=score, ref=ref, checked=checked)
        elif not previous and status in {"CANCELLED", "CANCELED"}:
            result = dict(state="cancelled", ref=ref, checked=checked)
        elif not previous and (status == "POSTPONED" or not same_kickoff):
            result = dict(state="rescheduled", ref=ref, checked=checked)
        else:
            continue
        db.execute("update match_forecasts set result=? where id=?", (json.dumps(result), key))


def issue(db,club,context,now):
    code,year,_=club.split("-")
    if code not in COMPETITIONS:return None
    schema(db)
    reconcile(db,club,now)
    game=context.get("next")
    if not game or game["state"]!="Pre-match" or daily_news.instant(now)>=daily_news.instant(game["kickoff"]):return None
    existing = db.execute(
        "select id,issued,snapshot,result from match_forecasts where club=? and fixture=? and julianday(kickoff)=julianday(?) "
        "and visible=1 order by julianday(issued),id limit 1",
        (club, game["id"], game["kickoff"]),
    ).fetchone()
    if existing:
        forecast = public_receipt(existing)
        if forecast["result"] or any(forecast["fixture"][side] != game[side] for side in ("home_id", "away_id")):
            return None
        return forecast
    artifact,revision=model_file(ARTIFACT.stat().st_mtime_ns)
    league=artifact["leagues"][code]
    # A new monthly fit is required before serving the next release period.
    if now[:7]!=league["cutoff"][:7] or game["kickoff"][:4]<year:return None
    at=daily_news.instant(now)
    if any(daily_news.instant(o["checked"])>at for o in context["observations"].values()):return None
    teams=league["probabilities"]
    home,away=map(str,(game["home_id"],game["away_id"]))
    if home not in teams or away not in teams[home]:return None
    probabilities=teams[home][away]
    facts=[]
    missing=[]
    for side,team in (("home",home),("away",away)):
        recent=daily_news.verified(db,f"{code}-{year}-{team}",at)
        latest={}
        for e in recent:latest.setdefault((e["subject"].casefold(),e["kind"]),e)
        absences=0
        for e in latest.values():
            if e["kind"]!="availability" or at-daily_news.news_time(e)>timedelta(days=7):continue
            # Only editor-scoped fixture reports enter the prospective news trial.
            if e.get("fixture")!=game["id"]:continue
            facts.append(dict(side=side,event=e["id"],text=e["text"],refs=e["refs"],published=e["published"],verified=e["verified_at"]))
            absences+=e["status"] in ("ruled_out","suspended")
        missing.append(absences)
    tilt=.96**max(-3,min(3,missing[0]-missing[1]))
    weights=[probabilities[0]*tilt,probabilities[1],probabilities[2]/tilt]
    snap=dict(fixture=game,club=club,model=league["recorded_model"],version=artifact["version"],revision=revision,
              trained_through=league["trained_through"],inputs=dict(facts=facts,standing=context["standing"],observations=context["observations"]),
              performance=league["scores"][league["recorded_model"]],baseline_loss=league["scores"]["frequency"]["log_loss"],
              probabilities=probabilities,news_trial=[p/sum(weights) for p in weights],news_trial_version="fixture-absence-0.96-v1")
    challenger = ARTIFACT.parent / "forecast-challenger.json"
    if challenger.is_file():
        trial_data, trial_hash = trial_file(challenger, challenger.stat().st_mtime_ns)
        if trial_data["control_sha256"] == revision:
            triple = trial_data["leagues"].get(code, {}).get(home, {}).get(away)
            if triple is not None:
                snap["dixon_coles_trial"] = triple
                snap["dixon_coles_revision"] = trial_hash
    trial=json.loads((ARTIFACT.parent/"forecast-draw-trial.json").read_bytes()).get(code)
    if trial and trial["model"]==snap["model"]:
        values=[probabilities[0],probabilities[1]*trial["multiplier"],probabilities[2]]
        snap["draw_trial"]=[p/sum(values) for p in values]
        snap["draw_multiplier"]=trial["multiplier"]
    raw=json.dumps(snap,sort_keys=True,separators=(",",":"))
    key=sha256(raw.encode()).hexdigest()
    db.execute("insert or ignore into match_forecasts values(?,?,?,?,?,?,?,null)",
               (key,club,game["id"],game["kickoff"],now,bool(league["selected"]),raw))
    if not league["selected"]:return None
    return receipt(db,club,key)


def public_receipt(row):
    key, issued, raw, result = row
    snap = json.loads(raw)
    for field in PRIVATE_FIELDS:
        snap.pop(field, None)
    return dict(snap, id=key, issued=issued, result=json.loads(result) if result else None)


def receipt(db, club, key):
    schema(db)
    row = db.execute(
        "select id,issued,snapshot,result from match_forecasts where club=? and id=? and visible=1", (club, key)
    ).fetchone()
    return public_receipt(row) if row else None


def history(db, club):
    if club.split("-", 1)[0] not in COMPETITIONS:
        return []
    schema(db)
    return [public_receipt(row) for row in db.execute(
        """select id,issued,snapshot,result from (
               select id,issued,snapshot,result,kickoff,
                      row_number() over (partition by fixture,julianday(kickoff) order by julianday(issued),id) as issue_rank
               from match_forecasts where club=? and visible=1
           ) where issue_rank=1 order by julianday(kickoff) desc,julianday(issued) desc,id limit ?""",
        (club, HISTORY_LIMIT),
    )]


def for_fixture(db, club, game, now):
    """Return the first visible forecast for this exact kickoff and pairing."""
    if club.split("-", 1)[0] not in COMPETITIONS:
        return None
    schema(db)
    reconcile(db, club, now)
    for row in db.execute(
        """select id,issued,snapshot,result from match_forecasts
           where club=? and fixture=? and julianday(kickoff)=julianday(?)
           and julianday(issued)<julianday(kickoff) and julianday(issued)<=julianday(?)
           and visible=1 order by julianday(issued),id""",
        (club, game["id"], game["kickoff"], now),
    ):
        saved = public_receipt(row)
        if all(saved["fixture"][side] == game[side] for side in ("home_id", "away_id")):
            return saved
    return None


def label(f,lang="en"):
    names={"en":("Home win","draw","away win"),"it":("Vittoria in casa","pareggio","vittoria in trasferta"),
           "nl":("Thuiswinst","gelijkspel","uitwinst")}
    return " · ".join(f"{name} {p:.1%}" for name,p in zip(names.get(lang,names["en"]),f["probabilities"]))+" · "+f["issued"]
