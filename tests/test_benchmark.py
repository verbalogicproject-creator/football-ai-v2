"""Offline regression tests for the benchmark protocol and split streaming transports."""

import collections
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace

BENCH = Path(__file__).resolve().parents[1] / "scripts/benchmark"
sys.path.insert(0, str(BENCH))
import transports
import run


class BenchmarkTest(unittest.TestCase):
    def test_interleaved_complete_crossover(self):
        schedule = list(transports.protocol_calls())
        self.assertEqual([x[2] for x in schedule[:3]], ["node", "curl", "python"])
        cross = schedule[3:]
        counts = collections.Counter((m, c) for _, m, c, _, _ in cross)
        self.assertEqual(len(counts), 9)
        self.assertEqual(set(counts.values()), {3})
        for model in transports.MODELS:
            self.assertEqual(len({transports.dump(p) for _, m, c, _, p in cross if m == model}), 1)
        for start in range(0, 27, 3):
            self.assertEqual(len({r[2] for r in cross[start : start + 3]}), 3)

    def test_research_does_not_receive_draft_or_gold(self):
        packet = dict(
            club="Club",
            language="nl",
            passages=[dict(id="p", text="football")],
            draft="PLANTED",
            expected="GOLD",
            additional_passages=["HIDDEN"],
        )
        message = run.prompt(packet, "research")
        for word in ("PLANTED", "GOLD", "HIDDEN"):
            self.assertNotIn(word, message)
        self.assertIn("PLANTED", run.prompt(packet, "review"))

    def test_one_critical_failure_denies_role_and_unknown_cost_is_preserved(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            key, grades = {}, {}
            for index, model in enumerate((run.TERRA, transports.MODELS[0])):
                for club in ("a", "b"):
                    alias = f"{index}{club}"
                    key[alias] = [model, club, "research"]
                    checks = dict.fromkeys(run.CHECKS, True)
                    checks["identity"] = index == 0 or club == "a"
                    grades[alias] = dict(accepted=True, checks=checks, corrections=[])
                    run.write(
                        out / "workers" / (alias + ".json"),
                        dict(
                            model=model,
                            packet=club,
                            language="nl",
                            role="research",
                            completed=True,
                            status=200,
                            answer='{"claims":[{"passage_ids":["p"]}]}',
                            retries=0,
                            cost_usd=None,
                            elapsed_s=1,
                            usage=None,
                        ),
                    )
            run.write(out / "private-key.json", key)
            run.write(out / "grades.json", grades)
            row = next(
                r
                for r in run.scorecard(
                    SimpleNamespace(out=out), [{"id": club, "passages": [{"id": "p"}]} for club in ("a", "b")]
                )
                if (r["model"], r["language"], r["role"]) == (transports.MODELS[0], "nl", "research")
            )
            self.assertEqual(row["accepted"], 1)
            self.assertFalse(row["all_critical"])
            self.assertEqual(row["verdict"], "does not qualify")
            self.assertIsNone(row["cost_per_accepted_usd"])

    def test_three_clients_reconstruct_visible_chunks(self):
        payloads = []

        class Server(BaseHTTPRequestHandler):
            def do_POST(self):
                payloads.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for delta, finish in (
                    ({"reasoning_content": "PRIVATE"}, None),
                    ({"content": "é"}, None),
                    ({"content": "én"}, "stop"),
                ):
                    chunk = {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                    self.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Server) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            payload = list(transports.protocol_calls())[-1][-1]
            try:
                for client in transports.CLIENTS:
                    with self.subTest(client=client):
                        result = transports.stream_request(
                            client, payload, "fixture", f"http://127.0.0.1:{server.server_port}/v1", timeout=8
                        )
                        self.assertTrue(result["completed"], result)
                        self.assertEqual(result["answer"], "één")
                        self.assertNotIn("PRIVATE", json.dumps(result))
                        self.assertEqual(result["sent_payload"], payload)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(payloads, [payload] * 3)


if __name__ == "__main__":
    unittest.main()
