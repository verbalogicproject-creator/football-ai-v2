import importlib.util
import json
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("club_development", ROOT / "scripts/research-gemini-club-development.py")
queue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(queue)


def packet():
    return {"club": "Ajax", "club_id": 678, "local_language": "nl", "weak_topics": ["identity"],
            "evidence": [{"ref": "P1", "language": "en", "text": "Ajax was founded in 1900."}]}


def response(_prompt, _model, _folder):
    return {"completed": True, "answer": json.dumps([{"question": "When was Ajax founded?", "language": "en",
        "topic": "identity", "expected": "1900", "ref": "P1", "answer": "Ajax was founded in 1900.",
        "answer_en": "Ajax was founded in 1900.", "answer_local": "Ajax is opgericht in 1900."}]),
        "usage": {"input_tokens": 12, "output_tokens": 8}, "elapsed_s": 0.2}


def test_validated_result_is_cached_and_tampered_packet_invalidates(tmp_path):
    calls = []
    invoke = lambda *args: (calls.append(args) or response(*args))
    p = packet()
    assert queue.run_job(tmp_path / "job", p, invoke)[0] == "1 proposals"
    original_checkpoint = json.loads((tmp_path / "job" / "checkpoint.json").read_text(encoding="utf8"))
    assert queue.run_job(tmp_path / "job", p, lambda *_: (_ for _ in ()).throw(AssertionError("cache missed")))[0] == "cached"
    assert len(calls) == 1
    assert json.loads((tmp_path / "job" / "checkpoint.json").read_text(encoding="utf8")) == original_checkpoint
    p["evidence"][0]["text"] = "Tampered source text"
    assert queue.run_job(tmp_path / "job", p, invoke)[0] == "1 proposals"
    assert len(calls) == 2


def test_interrupted_stream_leaves_no_valid_checkpoint_and_can_resume(tmp_path):
    job = tmp_path / "job"
    with __import__("pytest").raises(RuntimeError):
        queue.run_job(job, packet(), lambda *_: {"completed": False, "error": "inactivity"})
    assert not (job / "checkpoint.json").exists()
    assert queue.run_job(job, packet(), response)[0] == "1 proposals"


def test_malformed_model_output_is_retried_and_never_checkpointed(tmp_path):
    calls = []
    def invoke(*args):
        calls.append(1)
        return {"completed": True, "answer": "not an array", "elapsed_s": 0.1}
    with __import__("pytest").raises(RuntimeError):
        queue.run_job(tmp_path / "bad", packet(), invoke)
    assert len(calls) == 3
    assert not (tmp_path / "bad" / "checkpoint.json").exists()


def test_local_language_validation_accepts_dutch_and_rejects_wrong_locale():
    item = json.loads(response("", "", "")["answer"])[0]
    queue.validate_worker([item], {"P1"}, "nl")
    item["language"] = "it"
    with __import__("pytest").raises(ValueError):
        queue.validate_worker([item], {"P1"}, "nl")


def test_signed_full_league_inputs_reject_tampered_frozen_holdout(tmp_path):
    edition = ROOT / "release/europe/staging/SA/gemini-qualification/round-10/edition.json"
    receipt = ROOT / "release/europe/staging/SA/gemini-qualification/SA/holdout.json"
    frozen = ROOT / "files/research/europe/holdout-SA.json"
    assert queue.verify(edition, receipt, "SA", frozen)[0]["code"] == "SA"
    tampered = tmp_path / "holdout.json"
    tampered.write_bytes(frozen.read_bytes() + b" ")
    with __import__("pytest").raises(ValueError, match="holdout"):
        queue.verify(edition, receipt, "SA", tampered)


def test_clean_six_club_manifest_rehearsal_and_stale_pin_rejection():
    base = ROOT / "release/europe/staging/worker-wave/queue"
    with tempfile.TemporaryDirectory() as stage:
        all_assignments = []
        for code, filename in (("SA", "sa-preview.json"), ("DED", "ded-preview.json")):
            manifest = json.loads((base / filename).read_text(encoding="utf8"))
            target = Path(stage) / filename
            target.write_text(json.dumps(manifest), encoding="utf8")
            loaded = json.loads(target.read_text(encoding="utf8"))
            pins = {k: loaded[k] for k in ("edition_sha256", "holdout_sha256", "archive_sha256", "receipt_sha256")}
            ids = queue.resolve_manifest(loaded, code, pins, [r["club_id"] for r in loaded["assignments"]])
            assert len(ids) == 3
            all_assignments.extend(loaded["assignments"])
            stale = dict(pins, archive_sha256="0" * 64)
            with __import__("pytest").raises(ValueError, match="stale"):
                queue.resolve_manifest(loaded, code, stale, ids)
        assert len(all_assignments) == 6
        assert {tuple(a["languages"]) for a in all_assignments} == {("en", "it"), ("en", "nl")}


def test_incomplete_resume_works_for_both_language_pairs(tmp_path):
    for code, local in (("SA", "it"), ("DED", "nl")):
        job = packet()
        job["club"] = code
        job["local_language"] = local
        with __import__("pytest").raises(RuntimeError):
            queue.run_job(tmp_path / code, job, lambda *_: {"completed": False, "error": "inactivity"})
        assert queue.run_job(tmp_path / code, job, response)[0] == "1 proposals"
        assert queue.run_job(tmp_path / code, job, lambda *_: (_ for _ in ()).throw(AssertionError("resume re-called model")))[0] == "cached"
