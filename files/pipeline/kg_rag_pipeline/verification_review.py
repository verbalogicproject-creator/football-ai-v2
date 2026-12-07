"""Read a local, project-scoped pack verification receipt."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
from ipaddress import ip_address
import json
from pathlib import Path
import re
from typing import Annotated, Literal

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError

SCHEMA = "pack-verification-receipt/v1"
MAX_RECEIPT_BYTES = 256 * 1024
MAX_RECEIPT_AGE = timedelta(days=7)
PROJECT_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Label = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f\x7f]+$")]
Grade = Literal["pass", "fail", "skip"]
Count = Annotated[int, Field(ge=0)]
Milliseconds = Annotated[FiniteFloat, Field(ge=0)]


class ReceiptModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Revision(ReceiptModel):
    id: Label
    revision: Label


class Totals(ReceiptModel):
    passed: Count
    total: Count


class Check(ReceiptModel):
    id: Label
    before: Grade
    after: Grade


class MissingEvidence(ReceiptModel):
    check_id: Label
    source_id: Label


class Timing(ReceiptModel):
    before_ms: Milliseconds
    after_ms: Milliseconds


class WarmTiming(Timing):
    limit_ms: Annotated[FiniteFloat, Field(gt=0)]


class Latency(ReceiptModel):
    cold: Timing | None
    warm: WarmTiming | None


class Receipt(ReceiptModel):
    schema_version: Literal[SCHEMA]
    project: Annotated[str, Field(pattern=PROJECT_PATTERN)]
    domain: Label
    generated_at: Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")]
    edition_sha256: Digest
    source_revisions: list[Revision]
    before: Totals
    after: Totals
    checks: list[Check]
    missing_evidence: list[MissingEvidence]
    latency: Latency
    digest: Digest


def is_loopback(host):
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def register_verification_review(app, workspace):
    root = Path(workspace).resolve()

    @app.get("/api/projects/{project}/verification")
    def verification(project: str, request: Request):
        host = request.url.hostname
        if (
            request.client is None or not is_loopback(request.client.host)
            or not (host == "localhost" or is_loopback(host))
            or not re.fullmatch(PROJECT_PATTERN, project)
        ):
            raise HTTPException(404, "Verification unavailable")

        path = root / "verification" / (project + ".json")
        try:
            if path.resolve() != path:
                raise ValueError("Receipt redirects to another path")
            with path.open("rb") as stream:
                data = stream.read(MAX_RECEIPT_BYTES + 1)
        except FileNotFoundError:
            return JSONResponse({"state": "absent"}, headers={"Cache-Control": "no-store"})
        except (OSError, RuntimeError, ValueError):
            data = b""

        result = {"state": "invalid"}
        try:
            if len(data) > MAX_RECEIPT_BYTES:
                raise ValueError("Receipt exceeds the size limit")
            document = json.loads(data)
            receipt = Receipt.model_validate(document)
            payload = {key: value for key, value in document.items() if key != "digest"}
            canonical = json.dumps(
                payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
            if receipt.project != project or receipt.digest != sha256(canonical).hexdigest():
                raise ValueError("Receipt binding failed")
            for phase in ("before", "after"):
                summary = getattr(receipt, phase)
                if summary.total != len(receipt.checks) or summary.passed != sum(
                    getattr(check, phase) == "pass" for check in receipt.checks
                ):
                    raise ValueError("Receipt totals do not match checks")
            issued = datetime.strptime(receipt.generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            if issued > now + timedelta(minutes=5):
                raise ValueError("Receipt timestamp is in the future")
            installed = sha256((root / "football" / "manifest.json").read_bytes()).hexdigest()
            stale = now - issued > MAX_RECEIPT_AGE or receipt.edition_sha256 != installed
            result = {"state": "stale" if stale else "ready", "receipt": document}
        except (OSError, ValueError, ValidationError, RecursionError):
            pass
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
