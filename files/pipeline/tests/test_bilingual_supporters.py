import copy
from hashlib import sha256
import json
import shutil

import pytest

from kg_rag_pipeline import (
    bilingual_supporters as fans,
    football_data as fd,
    supporter_history,
)
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install, journal
from test_league_import import ASGIClient

NOW = "2026-12-06T18:00:00Z"
API = "/api/projects/europe"


def client_for(path):
    def offline(*_):
        raise OSError("Offline replay")

    install("football", path)
    return ASGIClient(create_app(path, fetch_resource=offline))


def ask(client, club_id, text, thread=None):
    response = client.post(
        API + "/fans/chat",
        json={
            "club_id": club_id,
            "message": text,
            "conversation_id": thread,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_dutch_club_nickname_question_selects_the_alias_path():
    question = fans.normal("Welke bijnamen gebruiken supporters voor FC Twente?")
    assert fans.club_name_question(question)
    assert fans.inferred_intent(question) == "aliases"
    assert fans.narrative_topic(question) == "identity"


def test_historical_standings_do_not_fall_back_to_the_live_table():
    answer = fans.table_fact(
        {"season": 2026, "table_row": {"position": 2, "points": 30}},
        fans.normal("What position did Twente have in the 2001/02 league table?"),
        "en",
    )
    assert answer["refs"] == []
    assert "verified league observation" in answer["text"].lower()


def test_pilot_rosters_switch_languages_and_reopen_receipts(tmp_path, monkeypatch):
    monkeypatch.setattr(fd, "utc", lambda: NOW)
    editions = fans.Editions()
    client = client_for(tmp_path)
    rosters = client.get(API + "/fans/rosters").json()
    offered = [c["id"] for league in rosters for c in league["clubs"]]
    assert len(set(offered)) == len(offered)
    pilot_ids = {
        "SA-2026-98",
        "SA-2026-107",
        "PD-2026-559",
        "PD-2026-5335",
        "DED-2026-678",
        "DED-2026-1912",
    }
    assert pilot_ids <= editions.clubs.keys() <= set(offered)
    for key in sorted(pilot_ids):
        pilot = editions.clubs[key]
        code, group, c = pilot["member"]
        assert (
            group["season"]
            and isinstance(c["id"], int)
            and key.startswith(code + "-2026-")
        )
        questions = client.get(API + "/fans/" + key + "/research-questions").json()
        local = pilot["language"]
        for story in pilot["stories"].values():
            opening = story["questions"][local][0]
            assert opening in questions
            first = ask(client, key, opening)
            assert first["response"] == story["answer"][local]
            continuation = ask(client, key, "Tell me more", first["conversation_id"])
            assert continuation["response"] == story["followup"]["en"]
            switched = ask(
                client, key, fans.COPY[local]["repeat"][0], first["conversation_id"]
            )
            assert switched["response"] == story["followup"][local]
            assert (
                story["refs"]
                == [r["ref"] for r in switched["sources"]]
                == [r["ref"] for r in first["sources"]]
            )
            for ref in switched["sources"]:
                citation = client.get(ref["url"]).json()["citation"]
                assert citation["passage"] and citation["language"] and citation["url"]
        identity = ask(client, key, fans.COPY[local]["identity"][0])
        assert c["name"] in identity["response"] and pilot["identity_ref"] in [
            r["ref"] for r in identity["sources"]
        ]
        aliases = ask(client, key, "What other names do we use?")
        assert c["name"] in aliases["response"]
        crosswalk = client.get(aliases["sources"][-1]["url"]).json()["citation"]
        assert (
            crosswalk["revision"]
            and crosswalk["publisher"] == "Reviewed Wikidata identity crosswalk"
        )
        ground = ask(client, key, fans.COPY[local]["ground"][0])
        assert (
            c["venue"] in ground["response"]
            and ground["sources"][0]["ref"] == pilot["roster_ref"]
        )
        mood = ask(client, key, fans.COPY[local]["mood"][0])
        assert set(mood["persona"]["sources"]) == {
            r for i in mood["persona"]["inputs"] for r in i["refs"]
        }
        for ref in mood["persona"]["sources"]:
            assert client.get(API + "/source/" + ref).status_code == 200
        replay = client.get(API + "/fans/" + key + "/latest-conversation").json()
        assert replay["turns"][-1]["persona"] == mood["persona"]


def test_promoted_club_correction_and_cancellation_agree_with_clean_rebuild(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(fd, "utc", lambda: NOW)
    key = "PD-2026-5335"
    group = fans.Editions().clubs[key]["member"][1]
    row = next(
        r
        for r in group["feeds"]["matches"]["data"]["matches"]
        if 5335 in (r["homeTeam"]["id"], r["awayTeam"]["id"])
    )

    def match(identity, date, goals, status):
        m = copy.deepcopy(row)
        m.update(id=identity, utcDate=date, status=status)
        m["score"]["fullTime"] = dict(home=goals, away=0)
        return m

    last = match(1000, "2026-12-02T12:00:00Z", 2, "FINISHED")
    later = match(1001, "2026-12-04T15:00:00Z", 9, "FINISHED")
    versions = [
        [last, later],
        [
            match(1000, last["utcDate"], 1, "FINISHED"),
            match(1001, later["utcDate"], None, "CANCELLED"),
        ],
    ]

    def update(path, games):
        with journal(path, "europe", True) as db:
            fd.initialize(db)
            fd.store(
                db,
                "matchday-PD-2026-matches",
                dict(competition={"code": "PD"}, matches=games),
                NOW,
            )

    increment = tmp_path / "increment"
    client = client_for(increment)
    update(increment, versions[0])
    old = ask(client, key, "What was our last result?")
    original = client.get(old["sources"][0]["url"]).json()["original"]
    assert original["id"] == 1001
    update(increment, versions[1])
    clean = tmp_path / "clean"
    rebuilt = client_for(clean)
    update(clean, versions[1])
    for text in ("What was our last result?", "How are you feeling?"):
        current, expected = [ask(c, key, text) for c in (client, rebuilt)]
        assert (
            current["response"] == expected["response"]
            and current["persona"]["mood"] == expected["persona"]["mood"]
        )
        for c, answer in ((client, current), (rebuilt, expected)):
            last_input = next(
                i for i in answer["persona"]["inputs"] if i["kind"] == "result"
            )
            row = c.get(API + "/source/" + last_input["refs"][0]).json()["original"]
            assert row["id"] == 1000 and row["score"]["fullTime"]["home"] == 1
    assert client.get(old["sources"][0]["url"]).json()["original"] == original


def test_injury_supersession_late_article_and_transfer_window():
    def make(ident, kind, published, subject="player"):
        return dict(id=ident, kind=kind, published=published, subject=subject)

    old = make("old", "availability", "2026-12-01T18:00:00Z")
    newer = make("new", "availability", "2026-12-03T18:00:00Z")
    transfer = make("sale", "transfer", "2026-11-29T18:00:00Z")
    appointment = make("coach", "manager", "2026-11-30T18:00:00Z")
    ctx = dict(as_of=NOW, played_since=["2026-12-02T12:00:00Z"])
    events = [newer, appointment, transfer, old]
    assert (
        fans.active_news(events, ctx)
        == fans.active_news(list(reversed(events)), ctx)
        == [newer, appointment]
    )
    ctx["played_since"].append("2026-12-06T12:00:00Z")
    assert fans.active_news(events, ctx) == [appointment]
    ctx["as_of"] = "2026-12-07T18:00:00Z"
    assert fans.active_news(events, ctx) == []


def test_retained_history_after_edition_activation_and_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(fd, "utc", lambda: NOW)
    directory = tmp_path / "editions"
    directory.mkdir()
    for filename in ("matchday-europe.json.gz", "bilingual-SA.json"):
        shutil.copyfile(fans.PACKS / filename, directory / filename)
    read = fans.Editions
    monkeypatch.setattr(fans, "Editions", lambda: read(directory))
    evidence = dict(supporter_history.EVIDENCE)
    monkeypatch.setattr(supporter_history, "EVIDENCE", evidence)
    workspace = tmp_path / "workspace"

    def open_first(client):
        return ask(
            client, "SA-2026-98", "Which Maldini lifted our first European Cup?"
        )["sources"][0]["url"]

    first = client_for(workspace)
    url = open_first(first)
    original = first.get(url).json()["citation"]
    archive = directory / "bilingual-editions"
    archive.mkdir()
    pack = json.loads((directory / "bilingual-SA.json").read_text(encoding="utf-8-sig"))
    source_id = pack["clubs"][0]["stories"][0]["refs"][0]
    pack["passages"][source_id]["revision"] = "test revision"
    data = json.dumps(pack).encode("utf8")
    fingerprint = sha256(data).hexdigest()
    (archive / (fingerprint + ".json")).write_bytes(data)
    pointer = archive / "active.json"
    pointer.write_text(json.dumps({"SA": fingerprint}), encoding="utf8")
    evidence.pop(url.rsplit("/", 1)[-1])
    after = client_for(workspace)
    assert after.get(url).json()["citation"] == original
    changed_url = open_first(after)
    assert (
        changed_url != url
        and after.get(changed_url).json()["citation"]["revision"] == "test revision"
    )
    pointer.write_text("{}", encoding="utf8")
    assert open_first(client_for(workspace)) == url
    pointer.write_text(json.dumps({"SA": fingerprint}), encoding="utf8")
    (archive / (fingerprint + ".json")).write_bytes(data + b" ")
    with pytest.raises(ValueError, match="digest mismatch"):
        read(directory)


def test_official_bulletin_and_all_clear_reach_existing_thread(tmp_path, monkeypatch):
    from kg_rag_pipeline.club_bulletins import import_bulletins
    from kg_rag_pipeline import supporter_guard

    monkeypatch.setattr(fd, "utc", lambda: NOW)
    workspace = tmp_path / "workspace"
    client = client_for(workspace)
    key = "SA-2026-98"
    first_news = ask(client, key, "Quali sono le ultime notizie?")
    assert (
        "CEO of Football" in first_news["response"]
        and "15 dicembre" in first_news["response"]
    )
    real = client.get(first_news["sources"][0]["url"]).json()["citation"]
    assert (
        real["publisher"] == "AC Milan" and real["document_sha256"] == real["revision"]
    )
    assert supporter_guard.directive(real["passage"]) is False
    thread = first_news["conversation_id"]
    # Two synthetic articles exercise recovery against a superseding report.
    source = dict(
        publisher="AC Milan",
        language="it",
        title="Test bulletin",
        url="https://www.acmilan.com/it/test-articolo",
        passage="Test Player non disponibile.",
    )
    event = dict(
        id="bulletin-1",
        club=key,
        subject="Test Player",
        kind="availability",
        published="2026-12-06T10:00:00Z",
        effect=-1,
        source=source,
        text={
            "en": "Test Player is unavailable.",
            "it": "Test Player non disponibile.",
        },
    )

    def offline(cache, edition, record, hosts):
        assert "www.acmilan.com" in hosts
        return dict(
            record, revision=sha256(record["passage"].encode()).hexdigest(), checked=NOW
        )

    def ingest(*records):
        path = tmp_path / "bulletins.json"
        path.write_text(json.dumps(records), encoding="utf8")
        return import_bulletins(
            workspace, "europe", path, tmp_path / "cache", "replay", capture=offline
        )

    ingest(event)
    old = ask(client, key, "Is Test Player available?", thread)
    assert old["response"] == event["text"]["en"]
    pinned = client.get(old["sources"][0]["url"]).json()["citation"]
    new = dict(
        event,
        id="all-clear",
        effect=1,
        published="2026-12-06T12:00:00Z",
        text={
            "en": "Test Player has been cleared to play.",
            "it": "Test Player torna a disposizione.",
        },
        source=dict(
            source,
            passage="Test Player torna a disposizione.",
            url=source["url"] + "-2",
        ),
    )
    ingest(new)
    ingest(new, event)  # Retry and late delivery of the original report.
    after = ask(client, key, "Test Player è disponibile?", thread)
    assert after["response"] == new["text"]["it"] and after["sources"] != old["sources"]
    assert client.get(old["sources"][0]["url"]).json()["citation"] == pinned
    with pytest.raises(ValueError, match="approved official source"):
        ingest(dict(event, source=dict(source, url="https://example.com/test")))
    current_racing = ask(client, "PD-2026-5335", "¿Qué bajas tenemos?")
    assert "Pablo" not in current_racing["response"]
    racing = ask(client, "PD-2026-5335", "¿Qué decía el comunicado de 2026-12-03?")
    assert "Pablo García" in racing["response"] and racing["sources"]


@pytest.mark.parametrize(
    ("key", "question", "language", "expected"),
    [
        (
            "SA-2026-98",
            "Pick a player from our history and tell me what he did for us.",
            "en",
            "legend",
        ),
        (
            "SA-2026-98",
            "Quale calciatore viene ancora ricordato dai tifosi?",
            "it",
            "legend",
        ),
        ("PD-2026-559", "¿Qué futbolista admira todavía la afición?", "es", "legend"),
        ("PD-2026-559", "¿Qué jugador era el favorito de la grada?", "es", "legend"),
        (
            "DED-2026-678",
            "Noem een beroemde voetballer en vertel wat hij voor ons betekende.",
            "nl",
            "legend",
        ),
        (
            "SA-2026-98",
            "Would you share a memorable win with the supporters?",
            "en",
            "defining_victory",
        ),
        ("PD-2026-559", "¿En qué campo juega de local nuestro equipo?", "es", "ground"),
        ("SA-2026-98", "Che aria tira tra i tifosi dopo il weekend?", "it", "mood"),
        ("DED-2026-678", "Hoe ziet onze ziekenboeg eruit?", "nl", "availability"),
        (
            "PD-2026-559",
            "¿Cómo terminó el encuentro liguero más reciente?",
            "es",
            "last",
        ),
    ],
)
def test_natural_intents_preserve_language_and_select_requested_claim(
    key, question, language, expected, monkeypatch
):
    monkeypatch.setattr(fd, "utc", lambda: NOW)
    pilot = fans.Editions().clubs[key]
    q = fans.normal(question)
    assert fans.language(q, pilot["language"], {}) == language
    selected = fans.inferred_intent(q)
    if selected is None:
        story = fans.find_story(pilot, q, language)
        assert story
        selected = story["topic"]
    assert selected == expected
