import argparse
import gzip
import importlib.util
import json
from pathlib import Path

import pytest

pytest.importorskip("wiki_source_research.captures")
script = Path(__file__).resolve().parents[3] / "scripts/research-league.py"
spec = importlib.util.spec_from_file_location("league_compiler", script)
compiler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compiler)


def test_two_languages_share_a_destination_and_failed_refresh_preserves_edition(
    tmp_path, monkeypatch
):
    def save(name, contents):
        path = tmp_path / name
        path.write_text(json.dumps(contents), encoding="utf8")
        return path

    roster = save(
        "roster.json",
        {
            "url": "https://api.football-data.org/v4/competitions/PD/teams?season=2026",
            "observed": "2026-12-05T12:00:00Z",
            "body": {
                "competition": {"code": "PD"},
                "season": {"startDate": "2026-08-01"},
                "teams": [{"id": 15, "name": "Real Racing"}],
            },
        },
    )
    identity = {
        "entity": "Q15",
        "titles": {"en": "Racing", "es": "Real Racing"},
        "aliases": ["Racing Santander"],
    }
    mapping = save(
        "mapping.json", {"competition": "PD", "season": 2026, "clubs": {"15": identity}}
    )
    args = argparse.Namespace(
        roster=roster,
        competition="PD",
        season=2026,
        languages="en,es",
        crosswalk=mapping,
        sources=None,
        state=tmp_path,
        edition="frozen",
        max_pages=1,
        club=None,
        pilot_club=None,
        titles=None,
        output=tmp_path / "edition.gz",
        archive_output=None,
    )
    monkeypatch.setattr(compiler, "identity", lambda *args, **kwargs: identity)

    def extract(root, title, kind, language, **kwargs):
        return dict(
            schema_version=2,
            subject=dict(id="Q15", label=title),
            topics=[],
            entities=[dict(id="Q15", label=title)],
            claims=[],
            gaps=[],
            job_id=language,
        )

    monkeypatch.setattr(compiler, "research", extract)
    compiler.compile_edition(args)
    original = args.output.read_bytes()
    edition = json.loads(gzip.decompress(original))
    assert list(edition) == ["15"]
    assert edition["15"]["languages"] == ["en", "es"]
    assert edition["15"]["destination"] == dict(
        club_id=15,
        club_name="Real Racing",
        season=2026,
        competition="PD",
        project="default",
    )
    assert edition["15"]["entities"][0]["aliases"] == [
        "Racing Santander",
        "Real Racing",
    ]
    compiler.compile_edition(args)
    assert original == args.output.read_bytes()
    monkeypatch.setattr(
        compiler, "identity", lambda *args, **kwargs: {**identity, "entity": "Q999"}
    )
    with pytest.raises(ValueError, match="different Wikidata identity"):
        compiler.compile_edition(args)
    assert args.output.read_bytes() == original
    with pytest.raises(ValueError, match="season mismatch"):
        compiler.roster(roster, "PD", 2025)
