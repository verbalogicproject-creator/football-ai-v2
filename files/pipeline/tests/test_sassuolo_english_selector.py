"""Fresh, model-free EN selector checks for Sassuolo's archived story routes."""
import shutil

from kg_rag_pipeline import bilingual_supporters, supporter_history
from kg_rag_pipeline import bilingual_open
from kg_rag_pipeline import fan_voice, football_data
from kg_rag_pipeline.bilingual_open import choose
from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install
from test_league_import import ASGIClient


def sassuolo_pilot(tmp_path):
    root = __import__("pathlib").Path(__file__).resolve().parents[3]
    pack = root / "files/pipeline/kg_rag_pipeline/packs/football"
    shutil.copyfile(root / "release/europe/staging/worker-wave/SA/edition.json", tmp_path / "bilingual-SA.json")
    for name in ("matchday-europe.json.gz", "club-bulletins.json", "identities-europe.json", "history-europe.json.gz", "results-europe.json.gz"):
        shutil.copyfile(pack / name, tmp_path / name)
    editions = bilingual_supporters.Editions(tmp_path)
    editions.register_sources()
    return editions.clubs["SA-2026-471"]


def assert_story_reopens(story):
    assert story["refs"]
    for ref in story["refs"]:
        source = supporter_history.EVIDENCE[ref]["source"]
        assert source["passage"] and source["language"] in {"en", "it"}


def test_english_promotion_setback_contrast_and_scope_controls(tmp_path, monkeypatch):
    pilot = sassuolo_pilot(tmp_path)
    question = "After finishing second one point behind Grosseto in 2006–07, which side eliminated Sassuolo in the promotion playoffs?"
    with monkeypatch.context() as context:
        context.setattr(bilingual_open, "english_open_story_hint", lambda _q: {"setback": False, "person": False, "culture": False, "position": {}})
        assert choose(pilot, question, "en") is None
    painful = choose(
        pilot,
        question,
        "en",
    )
    assert painful and painful["topic"] == "painful_defeat"
    assert "Monza" in painful["answer"]["en"] and "4–2" in painful["answer"]["en"]
    assert_story_reopens(painful)

    victory = choose(pilot, "What is one defining victory that earned Sassuolo a promotion?", "en")
    assert victory and victory["topic"] == "defining_victory"
    assert_story_reopens(victory)

    # A mention of a plausible but unsupported opponent must not reuse the story.
    wrong_opponent = choose(
        pilot,
        "After finishing second one point behind Grosseto in 2006–07, which side eliminated Sassuolo in the promotion playoffs against Atalanta?",
        "en",
    )
    assert wrong_opponent is None

    # Serie A is the wrong competition for this lower-division playoff account.
    wrong_competition = choose(
        pilot,
        "After finishing second behind Grosseto in 2006–07, which side eliminated Sassuolo in the Serie A promotion playoffs?",
        "en",
    )
    assert wrong_competition is None


def test_english_person_era_and_supporter_culture_prompts(tmp_path, monkeypatch):
    pilot = sassuolo_pilot(tmp_path)
    person_question = "Which captain led Sassuolo through three promotions after joining in Serie C2 in 2005, and what did he mean to that era?"
    culture_question = "What does Sassuolo's official anthem from 2013 mean for supporters' matchday culture?"
    with monkeypatch.context() as context:
        context.setattr(bilingual_open, "english_open_story_hint", lambda _q: {"setback": False, "person": False, "culture": False, "position": {}})
        assert choose(pilot, person_question, "en") is None
        assert choose(pilot, culture_question, "en") is None
    captain = choose(
        pilot,
        person_question,
        "en",
    )
    assert captain and captain["topic"] == "legend"
    assert "Magnanelli" in captain["answer"]["en"] and "three promotions" in captain["answer"]["en"]
    assert_story_reopens(captain)

    wrong_era = choose(
        pilot,
        "Which captain led Sassuolo through three promotions after joining in 1995, and what did he mean to that era?",
        "en",
    )
    assert wrong_era is None

    culture = choose(
        pilot,
        culture_question,
        "en",
    )
    assert culture and culture["topic"] == "tradition"
    assert "Nek" in culture["answer"]["en"] and "2013" in culture["answer"]["en"]
    assert_story_reopens(culture)

    milestone = choose(
        pilot,
        "What did our record scorer's 100-goal milestone mean for the top-flight era?",
        "en",
    )
    assert milestone and milestone["topic"] == "legend"
    assert "Berardi" in milestone["answer"]["en"] and "100 goals" in milestone["answer"]["en"]
    assert_story_reopens(milestone)

    wrong_milestone = choose(
        pilot,
        "What did our record scorer's 99-goal milestone mean for the top-flight era?",
        "en",
    )
    assert wrong_milestone is None

    wrong_club = choose(
        pilot,
        "What does Fiorentina's official anthem from 2013 mean for supporters' matchday culture?",
        "en",
    )
    assert wrong_club is None


def test_normal_chat_resolves_implicit_english_captain_prompt(tmp_path, monkeypatch):
    import kg_rag_pipeline.bilingual_supporters as bilingual

    (tmp_path / "candidate").mkdir()
    pilot = sassuolo_pilot(tmp_path / "candidate")
    editions = bilingual.Editions(tmp_path / "candidate")
    monkeypatch.setattr(bilingual, "Editions", lambda: editions)
    monkeypatch.setattr(football_data, "utc", lambda: "2026-12-06T18:00:00Z")
    monkeypatch.setattr(fan_voice, "credential", lambda: None)
    workspace = tmp_path / "workspace"
    install("football", workspace)

    def offline(*_args):
        raise OSError("offline replay")

    client = ASGIClient(create_app(workspace, fetch_resource=offline))
    response = client.post(
        "/api/projects/sassuolo-implicit/fans/chat",
        json={
            "club_id": "SA-2026-471",
            "message": "Which long-serving captain shaped our promotion era?",
            "timezone": "UTC",
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["discussion"]["language"] == "en"
    assert "Magnanelli" in result["response"] and result["sources"]
    citation = client.get(result["sources"][0]["url"])
    assert citation.status_code == 200
    assert "Magnanelli" in citation.json()["citation"]["passage"]
