"""Serve an isolated English voice pilot with the qualified WSL worker or hosted reference."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

if sys.platform != "win32" and "--worker" in sys.argv:
    from worker_router.workers import ModelServer

    root = Path(sys.argv[-2]).resolve()
    server = ModelServer(
        root / "state", binary=root / "runtime/llama/llama-server", context_size=4096
    )
    try:
        server.start(sys.argv[-1])
        print(json.dumps([server.url, server.token]), flush=True)
        sys.stdin.read()
    finally:
        server.close()
    raise SystemExit

import uvicorn
from kg_rag_pipeline.pack_store import install
from kg_rag_pipeline.pack_server import create_app

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--model",
    required=True,
    choices=["gpt-6-luna", "gemma", "llama32-3b", "qwen-q4", "liquid"],
)
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8030)
parser.add_argument(
    "--workspace", type=Path, default=Path(".runtime/english-voice-pilot")
)
options = parser.parse_args()
os.environ.update(
    FOOTBALL_VOICE_MODEL=options.model, FOOTBALL_VOICE_PROJECT="english-voice"
)
worker = None
try:
    if options.model != "gpt-6-luna":
        cwd = Path(__file__).resolve().parents[1]
        worker = subprocess.Popen(
            [
                "wsl",
                "-d",
                "Ubuntu-24.04",
                "--",
                "/home/eyaln/venvs/retrieval-training/bin/python",
                "scripts/serve-voice-pilot.py",
                "--worker",
                "../../worker-router",
                options.model,
            ],
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        url, token = json.loads(worker.stdout.readline())
        os.environ.update(FOOTBALL_VOICE_URL=url, FOOTBALL_VOICE_TOKEN=token)
    install("football", options.workspace)
    uvicorn.run(create_app(options.workspace), host=options.host, port=options.port)
finally:
    if worker:
        worker.stdin.close()
        worker.wait()
