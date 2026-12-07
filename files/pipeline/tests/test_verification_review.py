from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

import pytest

pytest.importorskip("fastapi")

from kg_rag_pipeline.pack_server import create_app
from kg_rag_pipeline.pack_store import install
from test_league_import import ASGIClient


def seal(payload):
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {**payload, "digest": sha256(encoded.encode("utf-8")).hexdigest()}


def request_app(app, peer="127.0.0.1", host="127.0.0.1"):
    async def serve(scope, receive, send):
        scope["client"] = (peer, 12345)
        scope["headers"].append((b"host", host.encode()))
        await app(scope, receive, send)
    return ASGIClient(serve)


def test_verification_is_opt_in_and_bound_to_workspace_project(tmp_path, monkeypatch):
    pack = install("football", tmp_path)
    route = "/api/projects/reviewer/verification"
    monkeypatch.delenv("FOOTBALL_PACK_VERIFY", raising=False)
    assert request_app(create_app(tmp_path)).get(route).status_code == 404

    monkeypatch.setenv("FOOTBALL_PACK_VERIFY", "1")
    directory = tmp_path / "verification"
    directory.mkdir()
    path = directory / "reviewer.json"
    now = datetime.now(timezone.utc)
    payload = {
        "schema_version": "pack-verification-receipt/v1",
        "project": "reviewer",
        "domain": "football",
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "edition_sha256": sha256((pack / "manifest.json").read_bytes()).hexdigest(),
        "source_revisions": [{"id": "supporting-passagé", "revision": "five"}],
        "before": {"passed": 0, "total": 1},
        "after": {"passed": 1, "total": 1},
        "checks": [{"id": "one", "before": "fail", "after": "pass"}],
        "missing_evidence": [],
        "latency": {"cold": None, "warm": {"before_ms": 2.5, "after_ms": 1, "limit_ms": 1000}},
    }
    app = create_app(tmp_path)
    client = request_app(app)
    assert client.get(route).json() == {"state": "absent"}
    sealed = seal(payload)
    path.write_text(json.dumps(sealed), encoding="utf-8")
    assert client.get(route).json() == {"state": "ready", "receipt": sealed}
    assert client.get("/api/projects/another/verification").json() == {"state": "absent"}
    assert not (tmp_path / "projects").exists()
    assert client.get("/api/projects/invalid name/verification").status_code == 404
    assert request_app(app, host="untrusted.example").get(route).status_code == 404
    assert request_app(app, peer="192.0.2.1").get(route).status_code == 404

    for change in (
        {"generated_at": (now - timedelta(days=8)).strftime("%Y-%m-%dT%H:%M:%SZ")},
        {"edition_sha256": "0" * 64},
    ):
        stale = seal({**payload, **change})
        path.write_text(json.dumps(stale), encoding="utf-8")
        assert client.get(route).json() == {"state": "stale", "receipt": stale}

    for bad in (
        {**sealed, "domain": "tampered"},
        seal({**payload, "project": "another"}),
        seal({**payload, "private": "not a public field"}),
        seal({**payload, "after": {"passed": 0, "total": 1}}),
    ):
        path.write_text(json.dumps(bad), encoding="utf-8")
        assert client.get(route).json() == {"state": "invalid"}
