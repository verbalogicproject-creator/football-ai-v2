"""Run a single streamed Gemini assignment and retain resumable diagnostic evidence."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid


def gemini(prompt, model, folder, idle_seconds=180, timeout=480):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    attempt = folder / ("attempt-" + uuid.uuid4().hex)
    attempt.mkdir()
    events = attempt / "events.jsonl"
    errors = attempt / "stderr.txt"
    command = [shutil.which("agy") or "agy", "--model", model, "--sandbox",
               "--input-format", "stream-json", "--output-format", "stream-json",
               "--print-timeout", str(timeout) + "s"]
    data = {"event": "user", "message": {"content": prompt}}
    started = time.monotonic()
    last_activity = started
    before = 0
    failure = None
    with tempfile.TemporaryDirectory() as empty, events.open("wb") as out, errors.open("wb") as err:
        with subprocess.Popen(command, cwd=empty, stdin=subprocess.PIPE, stdout=out, stderr=err) as proc:
            try:
                proc.stdin.write(json.dumps(data, ensure_ascii=False).encode() + b"\n")
                proc.stdin.close()
                while proc.poll() is None:
                    now = time.monotonic()
                    size = events.stat().st_size + errors.stat().st_size
                    if size != before:
                        last_activity, before = now, size
                    if now - last_activity > idle_seconds or now - started > timeout + 10:
                        failure = "inactivity" if now - last_activity > idle_seconds else "turn_timeout"
                        proc.kill()
                        break
                    time.sleep(0.25)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
    final, configured = {}, None
    for line in events.read_bytes().splitlines():
        try:
            item = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            failure = failure or "incomplete_stream"
            continue
        if item.get("event") == "init":
            configured = item["init"].get("model")
        if item.get("step_update", {}).get("step_type") == "tool":
            failure = failure or "tool_used_in_packet_only_assignment"
        if item.get("event") == "result":
            final = item["result"]
    if proc.returncode or configured != model or final.get("status") != "SUCCESS":
        failure = failure or final.get("error") or f"exit={proc.returncode}, status={final.get('status')}, model={configured}"
    response = final.get("response", "")
    if not isinstance(response, str) or not response.strip():
        failure = failure or "empty_answer"
    result = dict(completed=not failure, answer=response, usage=final.get("usage"),
                  elapsed_s=round(time.monotonic()-started, 3), error=failure,
                  model=configured, idle_s=round(time.monotonic()-last_activity, 3),
                  event_bytes=events.stat().st_size, stderr_bytes=errors.stat().st_size)
    (attempt / "progress.json").write_text(json.dumps({k:v for k,v in result.items() if k != "answer"},
                                                       indent=2), encoding="utf8")
    return result
