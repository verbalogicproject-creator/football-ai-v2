import json
import gzip
from types import SimpleNamespace

import pytest

from kg_rag_pipeline import bilingual_archive, bilingual_evidence, bilingual_hybrid as hybrid, bilingual_intents


def test_local_model_hashes_weights_when_they_are_bound_to_a_receipt(tmp_path, monkeypatch):
    path = tmp_path / "reranker.gguf"
    path.write_bytes(b"pinned local weights")
    monkeypatch.setattr(
        hybrid.LocalModel, "call", lambda self, route: {"data": [{"id": str(path)}]}
    )
    measured = []

    def fingerprint(model_path):
        measured.append(model_path)
        return "a" * 64

    monkeypatch.setattr(hybrid, "file_digest", fingerprint)
    model = hybrid.LocalModel(18049)
    assert model.model == str(path)
    assert not measured
    assert model.sha == model.sha == "a" * 64
    assert measured == [path]

    changed = hybrid.LocalModel(18049)
    path.write_bytes(b"changed local weights with a different length")
    with pytest.raises(ValueError, match="changed before fingerprinting"):
        _ = changed.sha
    assert measured == [path]


def test_pinned_build_and_scoped_duplicate_sources(tmp_path):
    source = dict(
        title="Cup",
        url="https://example.test/cup",
        language="en",
        revision="1",
        checked="2026-10-01",
        passage="A 3-0 win.",
    )
    story = dict(
        refs=["cup"],
        answer={"en": "Cup win", "it": "Vittoria"},
        followup={"en": "Three goals", "it": "Tre gol"},
    )
    edition = dict(
        code="SA",
        passages={"cup": source},
        clubs=[
            dict(id=1, name="One", stories=[story]),
            dict(id=2, name="Two", stories=[]),
        ],
    )
    archive = tmp_path / "history.gz"
    archive.write_bytes(gzip.compress(b"{}"))
    pack = tmp_path / "pack.json"
    pack.write_text(json.dumps(edition), encoding="utf8")
    model = SimpleNamespace(
        sha="a" * 64, embed=lambda inputs: [[1.0, 0.0, 0.0] for _ in inputs]
    )
    dest = hybrid.build(pack, archive, tmp_path, model)
    index = hybrid.Index(dest, model)
    ref = "history-eu-" + hybrid.signature(hybrid.encoded(source))
    for route in ("dense", "fusion"):
        assert index.rank(1, "Who won the cup?", route) == [ref]
        assert index.rank(2, "Who won the cup?", route) == []
    assert index.pins["edition"] == hybrid.file_digest(pack)
    with pytest.raises(ValueError, match="mismatch"):
        hybrid.Index(dest, SimpleNamespace(sha="other"))


def test_missing_sidecar_records_fallback_without_changing_club(monkeypatch, tmp_path):
    monkeypatch.setenv("FOOTBALL_SA_RETRIEVAL", "hybrid")
    monkeypatch.setenv("FOOTBALL_SA_INDEX", str(tmp_path / "missing.npz"))
    trace = []
    token = bilingual_archive.RETRIEVAL_TRACE.set(trace)
    try:
        pilot = {"member": ("SA", {}, {"id": 1}), "archive": (tmp_path, 0, "SA-1")}
        assert hybrid.reviewed_choice(pilot, "Who won?", "en", None) is None
        assert trace[-1]["reason"] == "FileNotFoundError"
        pilot["member"] = ("PD", {}, {"id": 1})
        assert hybrid.reviewed_choice(pilot, "Who won?", "en", None) is None
        assert len(trace) == 1
    finally:
        bilingual_archive.RETRIEVAL_TRACE.reset(token)


def test_stale_edition_skips_model_query(monkeypatch, tmp_path):
    archive = tmp_path / "archive"
    archive.write_bytes(b"one edition")
    index = tmp_path / "index.zip"
    index.touch()
    monkeypatch.setenv("FOOTBALL_SA_RETRIEVAL", "dense")
    monkeypatch.setenv("FOOTBALL_SA_INDEX", str(index))
    monkeypatch.setattr(
        hybrid,
        "open_index",
        lambda *args: SimpleNamespace(
            pins={
                "league": "SA",
                "edition": "old",
                "archive": hybrid.file_digest(archive),
            }
        ),
    )
    trace = []
    token = bilingual_archive.RETRIEVAL_TRACE.set(trace)
    try:
        pilot = dict(
            member=("SA", {}, {"id": 1}),
            archive=(archive, 1, "SA-1"),
            edition_sha="new",
        )
        assert hybrid.reviewed_choice(pilot, "Who won?", "en", None) is None
        assert trace[-1]["reason"] == "Corpus pins differ"
    finally:
        bilingual_archive.RETRIEVAL_TRACE.reset(token)
def test_italian_fan_community_is_distinct_from_league_position():
    assert bilingual_intents.fixture_and_table("qual e la sfida piu sentita dalla piazza") is None
    assert bilingual_intents.fixture_and_table("qual e il nostro piazzamento in campionato") == "table"


def test_passage_reranker_rejects_duplicate_document_positions(monkeypatch):
    def malformed(route, request):
        return {"results": [{"index": 0, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.8}]}

    monkeypatch.setattr(hybrid, "local_reranker", lambda port: SimpleNamespace(call=malformed))
    with pytest.raises(ValueError, match="Incomplete"):
        bilingual_evidence.rank_documents(65530, "who scored?", ("first option", "second option"))
