"""Three streaming transports. Receipts only retain visible answer deltas."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

MODELS = ("nvidia/nemotron-3.5-lightning-30b-a3b", "z-ai/glm-5.3-flash", "moonshotai/kimi-k3.1-pro")
CLIENTS = ("node", "curl", "python")
BASE = "https://integrate.api.nvidia.com/v1"
IMAGE = "https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1b.jpg"
CROSSOVER = "Only evidence: P1: Alba FC won 2-1. No scorer was reported. State the score and whether the scorer is known. Cite the passage ID."


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def user(content):
    return {"role": "user", "content": content}


def smoke_payloads():
    return [
        dict(
            model=MODELS[0],
            messages=[user("Write a limerick about the wonders of GPU computing.")],
            temperature=1,
            top_p=0.95,
            max_tokens=16384,
            reasoning_budget=16384,
            chat_template_kwargs={"enable_thinking": True},
            stream=True,
        ),
        dict(
            model=MODELS[1],
            max_tokens=1024,
            stream=True,
            temperature=0.5,
            top_p=1,
            stop=None,
            frequency_penalty=0,
            presence_penalty=0,
            seed=0,
            messages=[
                {"role": "system", "content": "You are a helpful assistant."},
                user("Which number is larger, 9.11 or 9.8?"),
            ],
        ),
        dict(
            messages=[
                user(
                    [
                        {"type": "text", "text": "What is in this image?"},
                        {"type": "image_url", "image_url": {"url": IMAGE}},
                    ]
                )
            ],
            model=MODELS[2],
            max_tokens=16384,
            seed=0,
            stream=True,
            reasoning_effort="low",
        ),
    ]


def protocol_calls():
    for model, client, payload in zip(MODELS, CLIENTS, smoke_payloads()):
        yield "smoke", model, client, 1, payload
    for rep in range(3):
        for block in range(3):
            for i in range(3):
                model = MODELS[(i + rep) % 3]
                client = CLIENTS[(i + block + 2 * rep) % 3]
                yield "crossover", model, client, rep + 1, dict(
                    model=model,
                    messages=[user(CROSSOVER)],
                    max_tokens=1024,
                    stream=True,
                )


def load_key(env_file):
    if value := os.environ.get("NVIDIA_API_KEY"):
        return value
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip().removeprefix("export ").strip() == "NVIDIA_API_KEY":
            return value.strip().strip("'").strip('"')
    raise ValueError("Workspace NVIDIA_API_KEY is unavailable")


def consume(lines, result, start):
    data = []

    def event():
        if not data:
            return
        value = "\n".join(data)
        data.clear()
        if value == "[DONE]":
            return
        chunk = json.loads(value)
        if "error" in chunk:
            result["error"] = "provider_stream_error"
            return
        choices = chunk.get("choices", [])
        if choices:
            choice = choices[0]
            content = choice.get("delta", {}).get("content")
            if isinstance(content, str) and content:
                if result["first_answer_s"] is None:
                    result["first_answer_s"] = round(time.monotonic() - start, 3)
                result["answer"] += content
            if choice.get("finish_reason"):
                result["finish_reason"] = choice["finish_reason"]
        if chunk.get("usage"):
            result["usage"] = chunk["usage"]

    for raw in lines:
        line = raw.decode("utf-8").rstrip("\r\n")
        if not line:
            event()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    event()


def stream_request(client, payload, key, base=BASE, timeout=90):
    # Production callers have one fixed destination. A loopback base is for transport tests only.
    if base != BASE and not re.fullmatch(r"http://127\.0\.0\.1:\d+/v1", base):
        raise ValueError("Unexpected endpoint")
    if not re.fullmatch(r"[A-Za-z0-9._=-]+", key):
        raise ValueError("Invalid token format")
    result = dict(status=None, answer="", finish_reason=None, usage=None, first_answer_s=None, error=None)
    start = time.monotonic()
    url = base + "/chat/completions"
    body = dump(payload).encode()
    if client != "node":
        result.update(serialized_sha256=digest(body), sent_payload=json.loads(body))
    try:
        if client == "python":
            import requests

            with requests.post(
                url,
                data=body,
                headers={
                    "Authorization": "Bearer " + key,
                    "Accept": "text/event-stream",
                    "Content-Type": "application/json",
                },
                stream=True,
                timeout=(min(timeout, 15), timeout),
                allow_redirects=False,
            ) as response:
                result["status"] = response.status_code
                if response.ok:
                    consume(response.iter_lines(chunk_size=1), result, start)
                else:
                    result["error"] = "http_" + str(response.status_code)
        elif client == "curl":
            with tempfile.TemporaryDirectory() as folder:
                packet = Path(folder) / "request.json"
                headers = Path(folder) / "headers"
                packet.write_bytes(body)
                cmd = [
                    shutil.which("curl.exe") or "curl",
                    "-q",
                    "--silent",
                    "--no-buffer",
                    "--max-time",
                    str(timeout),
                    "--dump-header",
                    str(headers),
                    "--header",
                    "Accept: text/event-stream",
                    "--header",
                    "Content-Type: application/json",
                    "--config",
                    "-",
                    "--data-binary",
                    "@" + str(packet),
                    url,
                ]
                with subprocess.Popen(
                    cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
                ) as proc:
                    proc.stdin.write(('header = "Authorization: Bearer ' + key + '"\n').encode())
                    proc.stdin.close()
                    consume(proc.stdout, result, start)
                    code = proc.wait()
                if headers.exists():
                    statuses = re.findall(rb"(?m)^HTTP/[\d.]+ (\d{3})", headers.read_bytes())
                    result["status"] = int(statuses[-1]) if statuses else None
                if code:
                    result["error"] = "curl_exit_" + str(code)
        elif client == "node":
            child = subprocess.run(
                ["node", str(Path(__file__).with_name("node-client.mjs"))],
                input=dump(dict(payload=payload, base=base, timeout=timeout)).encode(),
                capture_output=True,
                timeout=timeout + 10,
                env={**os.environ, "NVIDIA_API_KEY": key, "OPENAI_LOG": "off", "NODE_DEBUG": ""},
            )
            result.update(
                json.loads(child.stdout)
                if child.returncode == 0
                else {"error": "node_exit_" + str(child.returncode)}
            )
        else:
            raise ValueError("Unknown client")
    except (OSError, subprocess.SubprocessError, ValueError, ImportError) as exc:
        result["error"] = type(exc).__name__
    result.setdefault("elapsed_s", round(time.monotonic() - start, 3))
    result["payload_matches"] = result.get("sent_payload") == payload
    if result["status"] != 200 and not result["error"]:
        result["error"] = "http_" + str(result["status"])
    result["completed"] = bool(
        result["status"] == 200
        and result["finish_reason"] == "stop"
        and result["answer"].strip()
        and not result["error"]
        and result["payload_matches"]
    )
    return result
