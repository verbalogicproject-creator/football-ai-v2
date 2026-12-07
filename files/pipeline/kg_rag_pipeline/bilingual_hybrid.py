"""Offline candidate retrieval over revision-pinned league evidence."""

from array import array
from operator import mul
from http.client import HTTPException
import sys
from collections import Counter, defaultdict
from functools import cached_property, lru_cache
import gzip
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import tempfile
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED
from urllib.request import build_opener, ProxyHandler, Request

from . import bilingual_archive, supporter_history


def signature(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest()


def file_stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def encoded(data):
    return json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode()


class LocalModel:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{int(port)}/v1"
        self.http = build_opener(ProxyHandler({}))
        self.model = self.call("models")["data"][0]["id"]
        self.model_path = Path(self.model)
        if not self.model_path.is_file():
            raise FileNotFoundError("The advertised local model file is unavailable")
        self.model_stamp = file_stamp(self.model_path)

    @cached_property
    def sha(self):
        """Bind model bytes when loading an index or freezing a qualification run."""
        if file_stamp(self.model_path) != self.model_stamp:
            raise ValueError("The advertised local model changed before fingerprinting")
        fingerprint = file_digest(self.model_path)
        if file_stamp(self.model_path) != self.model_stamp:
            raise ValueError("The advertised local model changed during fingerprinting")
        return fingerprint

    def call(self, route, payload=None):
        req = Request(
            self.base + "/" + route,
            data=(
                None if payload is None else encoded(dict(model=self.model, **payload))
            ),
            headers={"Content-Type": "application/json"},
        )
        with self.http.open(req, timeout=60) as response:
            result = json.load(response)
        if payload is not None and result.get("model", self.model) != self.model:
            raise ValueError("Unexpected local model identity")
        return result

    def embed(self, texts):
        rows = sorted(
            self.call("embeddings", {"input": texts})["data"], key=lambda r: r["index"]
        )
        if [r["index"] for r in rows] != list(range(len(texts))):
            raise ValueError("Invalid embedding batch")
        result = []
        for row in rows:
            values = array("f", row["embedding"])
            norm = math.sqrt(sum(v * v for v in values))
            if not norm or not math.isfinite(norm):
                raise ValueError("Invalid embedding norm")
            result.append(array("f", (v / norm for v in values)))
        return result


def records(edition, archive):
    for club in edition["clubs"]:
        cid = str(club["id"])
        sources = {}
        for page in archive.get(edition["code"] + "-" + cid, []):
            for key, section, passage in page["rows"]:
                source = dict(page["meta"], id=key, section=section, passage=passage)
                sources[signature(encoded(source))] = source
        for story in club["stories"]:
            for key in story["refs"]:
                source = edition["passages"][key]
                sources[signature(encoded(source))] = source
        for digest, source in sorted(sources.items()):
            yield record(
                cid,
                digest,
                source,
                source["title"]
                + " "
                + source.get("section", "")
                + " "
                + source["passage"],
            )
        for story in club["stories"]:
            text = " ".join(
                [club["name"], *story["answer"].values(), *story["followup"].values()]
            )
            for key in story["refs"]:
                source = edition["passages"][key]
                yield record(cid, signature(encoded(source)), source, text)


def record(cid, digest, source, text):
    return [
        cid,
        "history-eu-" + digest,
        text,
        {k: source.get(k) for k in ("id", "url", "revision", "language", "checked")},
    ]


def model_text(text):
    # Keep inputs inside the local model's per-sequence batch limit.
    return text[:900]


def build(edition_path, archive_path, directory, model):
    edition_bytes = edition_path.read_bytes()
    archive_bytes = archive_path.read_bytes()
    edition = json.loads(edition_bytes)
    pins = dict(
        version=3,
        league=edition["code"],
        edition=signature(edition_bytes),
        archive=signature(archive_bytes),
        model=model.sha,
    )
    directory.mkdir(parents=True, exist_ok=True)
    dest = index_path(directory, pins)
    if dest.is_file():
        return dest
    rows = list(records(edition, json.loads(gzip.decompress(archive_bytes))))
    inputs = list(dict.fromkeys(model_text(r[2]) for r in rows))
    cache = {}
    for start in range(0, len(inputs), 4):
        batch = inputs[start : start + 4]
        cache.update(zip(batch, model.embed(batch)))
    return write_index(directory, pins, rows, [cache[model_text(r[2])] for r in rows])


def index_path(directory, pins):
    return directory / (pins["league"] + "-" + signature(encoded(pins)) + ".zip")


def write_index(directory, pins, rows, vectors):
    dimension = len(vectors[0])
    if (
        not dimension
        or len(rows) != len(vectors)
        or any(len(v) != dimension for v in vectors)
    ):
        raise ValueError("Inconsistent embedding dimensions")
    values = array("f")
    for vector in vectors:
        values.extend(vector)
    if sys.byteorder != "little":
        values.byteswap()
    dest = index_path(directory, pins)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
        name = Path(tmp.name)
    try:
        with ZipFile(name, "w") as bundle:
            bundle.writestr(
                ZipInfo("metadata.json"),
                encoded([pins, rows, dimension]),
                compress_type=ZIP_DEFLATED,
            )
            bundle.writestr(
                ZipInfo("vectors.f32"), values.tobytes(), compress_type=ZIP_DEFLATED
            )
        try:
            os.link(name, dest)
        except FileExistsError:
            pass  # Another builder published the same pinned index first.
    finally:
        name.unlink(missing_ok=True)
    return dest


class Index:
    def __init__(self, path, model):
        with ZipFile(path) as bundle:
            self.pins, self.rows, self.dimension = json.loads(
                bundle.read("metadata.json")
            )
            self.values = array("f")
            self.values.frombytes(bundle.read("vectors.f32"))
        if sys.byteorder != "little":
            self.values.byteswap()
        if (
            self.pins["version"] != 3
            or self.pins["model"] != model.sha
            or self.dimension <= 0
            or len(self.rows) * self.dimension != len(self.values)
        ):
            raise ValueError("Index/model mismatch")
        self.model = model
        self.by_club = defaultdict(list)
        self.terms = []
        for i, (cid, ref, text, metadata) in enumerate(self.rows):
            self.by_club[cid].append(i)
            self.terms.append(bilingual_archive.features(text) - bilingual_archive.STOP)

    def rank(self, cid, question, route, reranker=None):
        ids = self.by_club[str(cid)]
        if not ids:
            return []
        query = bilingual_archive.features(question) - bilingual_archive.STOP
        freq = Counter(term for i in ids for term in query & self.terms[i])
        weights = {t: math.log1p(len(ids) / (1 + n)) for t, n in freq.items()}

        def unique(order):
            first = {}
            for i in order:
                first.setdefault(self.rows[i][1], i)
                if len(first) == 30:
                    break
            return list(first.values())

        lexical = unique(
            sorted(
                ids,
                key=lambda i: -sum(weights[t] for t in sorted(query & self.terms[i])),
            )
        )
        vector = self.model.embed([model_text(question)])[0]
        if len(vector) != self.dimension:
            raise ValueError("Query embedding dimension mismatch")
        values = memoryview(self.values)

        def similarity(i):
            start = i * self.dimension
            return sum(map(mul, values[start : start + self.dimension], vector))

        dense = unique(sorted(ids, key=similarity, reverse=True))
        order = dense
        if route in ("fusion", "rerank"):
            fusion = Counter()
            representatives = {}
            for branch in (lexical, dense):
                for rank, i in enumerate(branch, 1):
                    i = representatives.setdefault(self.rows[i][1], i)
                    fusion[i] += 1 / (60 + rank)
            order = sorted(fusion, key=lambda i: (-fusion[i], i))
        if route == "rerank":
            pool = order[:30]
            response = reranker.call(
                "rerank",
                {
                    "query": question,
                    "documents": [model_text(self.rows[i][2]) for i in pool],
                },
            )
            results = response["results"]
            if sorted(row["index"] for row in results) != list(
                range(len(pool))
            ) or not all(math.isfinite(row["relevance_score"]) for row in results):
                raise ValueError("Invalid reranker response")
            order = [
                pool[r["index"]]
                for r in sorted(results, key=lambda r: -r["relevance_score"])
            ]
        return [self.rows[i][1] for i in order[:10]]


@lru_cache(maxsize=6)
def cached_digest(path, stamp):
    return file_digest(path)


@lru_cache(maxsize=4)
def open_index(path, stamp, port):
    return Index(path, LocalModel(port))


@lru_cache(maxsize=2)
def local_reranker(port):
    return LocalModel(port)


@lru_cache(maxsize=32)
def log_fallback(code, reason):
    logging.getLogger(__name__).warning(
        "%s retrieval fell back to baseline (%s)", code, reason
    )


def fallback(code, reason):
    log_fallback(code, reason)
    bilingual_archive.record_stage("hybrid-fallback", (), reason)


def reviewed_choice(pilot, question, lang, topic):
    code = pilot["member"][0]
    route = os.environ.get(f"FOOTBALL_{code}_RETRIEVAL", "baseline")
    if route == "hybrid":
        route = "fusion"
    filename = os.environ.get(f"FOOTBALL_{code}_INDEX")
    if route != "baseline" and not filename:
        fallback(code, "Index is not configured")
    if (
        route not in ("dense", "fusion", "rerank")
        or not filename
        or not pilot.get("archive")
    ):
        return None
    try:
        path = Path(filename)
        index = open_index(
            path,
            path.stat().st_mtime_ns,
            int(os.environ.get("FOOTBALL_EMBED_PORT", "18051")),
        )
        archive, stamp, _ = pilot["archive"]
        code, _, club = pilot["member"]
        if (index.pins["league"], index.pins["edition"], index.pins["archive"]) != (
            code,
            pilot["edition_sha"],
            cached_digest(archive, stamp),
        ):
            fallback(code, "Corpus pins differ")
            return None
        reranker = (
            local_reranker(int(os.environ.get("FOOTBALL_RERANK_PORT", "18047")))
            if route == "rerank"
            else None
        )
        refs = index.rank(club["id"], question, route, reranker)
    except (
        OSError,
        ImportError,
        ValueError,
        LookupError,
        EOFError,
        BadZipFile,
        HTTPException,
        TypeError,
        RuntimeError,
    ) as exc:
        fallback(code, type(exc).__name__)
        return None
    if bilingual_archive.RETRIEVAL_TRACE.get() is not None:
        archive_index = bilingual_archive.index(*pilot["archive"])
        archive_refs = getattr(archive_index, "refs_by_key", None)
        if archive_refs is None:
            archive_refs = {archive_index.citation(k)[0]: k for k in archive_index.rows}
            archive_index.refs_by_key = archive_refs

        def candidates():
            for ref in refs:
                if ref in archive_refs:
                    source = archive_index.citation(archive_refs[ref])[1]
                else:
                    source = supporter_history.EVIDENCE[ref]["source"]
                yield dict(ref=ref, source=source, extraction=source["passage"])

        bilingual_archive.record_stage(route, candidates())
    tokens = bilingual_archive.features(question) - bilingual_archive.STOP
    years = {term for term in tokens if bilingual_archive.YEAR(term)}
    choices = []
    for story in pilot["stories"].values():
        if topic and not years and story["topic"] != topic:
            continue
        if not set(story["refs"]).issubset(
            refs
        ) or not bilingual_archive.supports_detail(pilot, story, question, lang):
            continue
        matched = tokens & bilingual_archive.features(story["answer"][lang])
        ranks = sorted(refs.index(ref) for ref in story["refs"])
        # A top-ranked complete reviewed account with the requested year can
        # resolve a paraphrase whose other nouns differ across languages.
        dated = bool(years) and years <= matched and ranks[-1] < 5
        if (len(matched) >= 2 or dated) and ranks[0] < 3:
            choices.append(((ranks[0], ranks[-1], -len(matched)), story))
    choices.sort(key=lambda entry: entry[0])
    if choices and (len(choices) == 1 or choices[0][0] != choices[1][0]):
        return choices[0][1]
    return None
