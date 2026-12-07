"""Publish verified editions without replacing another league or losing a predecessor."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[3] / "scripts/release-europe.py"
spec = importlib.util.spec_from_file_location("publish_europe", MODULE)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def test_order_activation_idempotence_and_predecessor(tmp_path, monkeypatch):
    stage = tmp_path / "staging"
    archive = tmp_path / "archive"
    stage.mkdir()

    def candidate(text):
        data = json.dumps({"name": text}).encode()
        (stage / "edition.json").write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        (stage / "replay.json").write_text(json.dumps({"edition_sha256": digest}))
        return digest

    monkeypatch.setattr(release, "audit", lambda *args: [])
    first = candidate("first")
    with pytest.raises(ValueError, match="Earlier league"):
        release.switch("PD", stage, archive, False)
    release.switch("SA", stage, archive, False)
    release.switch("SA", stage, archive, False)
    second = candidate("second")
    release.switch("SA", stage, archive, False)
    assert release.read(archive / "active.json") == {"SA": second}
    release.switch("SA", stage, archive, True)
    assert release.read(archive / "active.json") == {"SA": first}
    release.switch("SA", stage, archive, True)
    assert release.read(archive / "active.json") == {}
    assert (archive / f"{second}.json").is_file()


def test_partial_clubs_and_missing_supporters_block_publication(tmp_path):
    pack = release.read(release.PACKS / "bilingual-SA.json")
    # Explicitly exercise a missing category even when the playable pilot grows.
    pack["clubs"][0]["stories"] = [
        s for s in pack["clubs"][0]["stories"] if s["topic"] != "defining_victory"
    ]
    (tmp_path / "edition.json").write_text(json.dumps(pack), encoding="utf8")
    findings = release.audit("SA", tmp_path)
    assert any("roster" in item for item in findings)
    assert any("supporter interviews" in item for item in findings)
    assert any("conversation replay" in item for item in findings)
    assert any("lifecycle" in item for item in findings)
    assert any("defining_victory" in item for item in findings)
