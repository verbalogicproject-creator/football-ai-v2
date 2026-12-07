import json
from copy import deepcopy
from datetime import datetime, timezone

from kg_rag_pipeline import football_data as fd, matchday
from kg_rag_pipeline.fan import LIBRARY, canonical
from kg_rag_pipeline.fan_voice import voice_profile
from kg_rag_pipeline.pack_store import journal


def test_season_rosters_and_scoped_match_context(tmp_path, monkeypatch):
    calls = []

    def unavailable(path, env):
        calls.append(path)
        raise ValueError("Provider unavailable")

    monkeypatch.setattr(fd, "utc", lambda: "2026-12-07T22:00:00Z")
    snapshots = matchday.Snapshots(tmp_path, tmp_path / "no-key", unavailable)
    for league in matchday.roster():
        assert len(league["clubs"]) == 20
        for c in league["clubs"]:
            code, group, team = member = matchday.membership(c["id"])
            snapshots.prepare("first", code)
            with journal(tmp_path, "first") as db:
                ctx = matchday.match_context(db, member, [], "Europe/Rome")
                assert ctx["club"] == c["name"] and ctx["season"] == 2026
                assert (
                    ctx["observations"]["matches"]["error"]
                    and ctx["observations"]["matches"]["stale"]
                )
                for m in (ctx["last"], ctx["featured"]):
                    source = fd.evidence(db, m["ref"])
                    assert team["id"] in {
                        source["original"][s]["id"] for s in ("homeTeam", "awayTeam")
                    }
                assert (
                    fd.evidence(db, ctx["standing"]["refs"][0])["original"]["team"][
                        "id"
                    ]
                    == team["id"]
                )
        snapshots.prepare("second", code)
    assert len(calls) == 4
    with journal(tmp_path, "first") as db:
        assert not fd.current(db)  # Matchday snapshots do not alter the archive.
    for club in ("Liverpool", "Everton"):
        assert (
            voice_profile(canonical(club), LIBRARY["profiles"][club])["region"]
            == "Scouse"
        )


def test_derby_midnight_status_and_immutable_source(tmp_path, monkeypatch):
    now = ["2026-12-05T00:15:00Z"]
    monkeypatch.setattr(fd, "utc", lambda: now[0])
    code, group, _ = member = matchday.membership("SA-2026-98")
    derby = deepcopy(
        next(
            m for m in group["feeds"]["matches"]["data"]["matches"] if m["id"] == 558548
        )
    )
    derby.update(utcDate="2026-12-05T00:30:00Z", status="TIMED", venue="Test venue")
    data = dict(competition={"code": code}, matches=[derby])

    def provider(path, env):
        return data if "/matches?" in path else group["feeds"]["standings"]["data"]

    snapshots = matchday.Snapshots(tmp_path, tmp_path / "no-key", provider)
    snapshots.prepare("milan", code)
    with journal(tmp_path, "milan") as db:

        def context(zone="UTC"):
            return matchday.match_context(db, member, [], zone)

        ctx = context()
        assert (
            ctx["featured"]["venue"] == "Test venue"
            and ctx["featured"]["score"] is None
        )
        assert context("America/New_York")["featured"]["local_date"] == "2026-12-04"
        assert context("Asia/Jerusalem")["featured"]["local_date"] == "2026-12-05"
        original = ctx["featured"]["ref"]
        now[0] = "2026-12-04T23:55:00Z"
        assert not context()["today"] and context("America/New_York")["today"]
        assert "no game" in matchday.response(context(), "Playing tonight?")["response"]
        now[0] = "2026-12-05T00:35:00Z"
        assert context()["featured"]["state"] == "Result pending"
    for status in ("POSTPONED", "FINISHED"):
        derby["status"] = status
        with journal(tmp_path, "milan", True) as db:
            fd.store(db, "matchday-SA-2026-matches", data, fd.utc())
            ctx = matchday.match_context(db, member, [], "UTC")
            m = ctx["featured"]
            assert m["state"] == ("Postponed" if status == "POSTPONED" else "Full time")
            assert (m["score"] is not None) == (status == "FINISHED")
            assert fd.evidence(db, original)["original"]["status"] == "TIMED"
            assert fd.evidence(db, m["ref"])["original"]["status"] == status
            if status == "FINISHED":
                for club_id in ("SA-2026-98", "SA-2026-108"):
                    side = matchday.match_context(
                        db, matchday.membership(club_id), [], "UTC"
                    )
                    reply = matchday.response(
                        side, "Would you take a draw?", side["featured"]["opponent"]
                    )
                    assert side["featured"]["opponent"] in reply["response"]
                    assert "3–1" in reply["response"]


def test_old_bundled_turn_opens_saved_passage_after_an_edition_change(tmp_path, monkeypatch):
    import sqlite3
    from kg_rag_pipeline import supporter_history as history
    with sqlite3.connect(tmp_path / "journal.sqlite") as db:
        claim = history.EDITION[1044][0]
        history.preserve_sources(db, [claim["ref"]])
        monkeypatch.setattr(history, "EVIDENCE", {})
        assert history.evidence(db, claim["ref"]) == claim
