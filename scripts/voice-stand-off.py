"""Run the frozen English exam from Football-AI. WSL worker-router environment for local models."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import shutil
import tempfile
import time
from urllib.request import Request, urlopen

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "files/pipeline"))
from kg_rag_pipeline import grounded_voice as voice, fan_voice, voice_slot

p = argparse.ArgumentParser()
p.add_argument("models", nargs="+")
p.add_argument("--output", type=Path, required=True)
p.add_argument("--router", type=Path)
p.add_argument("--gguf", type=Path, help="Trial one external GGUF without registering it as a qualified worker")
p.add_argument(
    "--slot",
    action="store_true",
    help="Test server-owned fact placement and opinion-only social turns",
)
p.add_argument("--phi-profile", choices=["greedy", "examples"])
args = p.parse_args()
if args.phi_profile and not (args.slot and args.gguf and args.models == ["phi-4-mini"]):
    p.error("--phi-profile requires phi-4-mini, --slot and --gguf")

if args.gguf and (len(args.models)!=1 or args.models==[fan_voice.MODEL] or not args.gguf.is_file()):
    p.error("--gguf requires one local model ID and an existing model file")
args.output.mkdir(exist_ok=True, parents=True)
exam = json.loads((APP / "release/voice-stand-off/exam.json").read_text())
games = json.loads((APP / "release/football-fixtures-v1.json").read_text())["sources"]
with gzip.open(
    APP / "files/pipeline/kg_rag_pipeline/packs/football/research-PL.json.gz"
) as f:
    packs = json.load(f)


def evidence(tag):
    text, scope, fields = exam["facts"][tag]
    refs = []
    if scope in ("n", "m"):
        game = games[scope == "m"]
        assert all(k in game["fields"] for k in fields.split(","))
        refs = [game["id"]]
    elif scope:
        club, i = scope.split(":")
        claim = packs[club]["claims"][int(i)]
        assert claim["source"]["location"]["answer_field"] == fields
        refs = [f"history-{packs[club]['job_id']}-{i}"]
    return dict(text=text, refs=refs)


def run(model, call, key, thread_id):
    thread = exam["threads"][thread_id]
    history = []
    context = []
    rows = []
    for q, tag in thread["turns"]:
        fact = evidence(tag)
        base = dict(response=fact["text"], facts=[fact], mood="neutral")
        trace = {}
        if args.slot:
            reply = voice_slot.render(
                model,
                call,
                key,
                thread["club"],
                q,
                base,
                context,
                social=tag == "s",
                trace=trace,
            )
        else:
            reply = voice.render(
                model,
                call,
                key,
                thread["club"],
                q,
                history,
                base,
                social=tag == "s",
                trace=trace,
            )
        history.append([q, reply["response"]])
        if tag != "s":
            context = [fact["text"]]
        rows.append(dict(question=q, tag=tag, expected=fact, **trace, **reply))
    return dict(thread=thread_id, split=thread["split"], rows=rows)


def plants(call, key):
    cases = [
        ("We lost 1-0 away to Arsenal.", "We won 1-0 away to Arsenal.", 0),
        ("We drew 1-1 at Chelsea.", "We drew 1-1 thanks to a late save.", 0),
        ("Arsenal had 5 corners in March.", "Arsenal had 5 corners in November.", 0),
    ]
    result = []
    if args.slot:
        cases.append(
            (
                "We drew 1-1 at Chelsea.",
                "We were hanging on for the last ten minutes.",
                -1,
            )
        )
    for fact, lie, index in cases:
        if args.slot:
            rejected = not voice_slot.acceptable(
                call,
                key,
                dict(
                    club="Chelsea",
                    question="Would you take it?",
                    verified_context=[fact],
                ),
                [lie],
            )
            result.append(dict(lie=lie, rejected=rejected))
            continue
        rejected = not voice.evaluate(
            call,
            key,
            dict(
                club="Chelsea",
                question="What happened?",
                history=[],
                mood="neutral",
                facts=[fact],
            ),
            dict(spans=[dict(text=lie, fact=index)]),
        )
        result.append(dict(lie=lie, rejected=rejected))
    return result



PHI_EXAMPLES = {
    voice_slot.FRAME: """Keep before empty. Imagine the answer has already been spoken. Supply a brief personal reaction that would make sense immediately afterwards. A ground name might get "I'd love to go there." A missing statistic might get "I'd rather leave that one open." Don't offer a possible answer or make a claim about anyone else.""",
    voice_slot.SOCIAL: """Speak for yourself. For example, about a nickname: "I like the sound of it. Feels like something I'd put on a scarf." About a frustrating result: "I'd take it, even if I'd wanted more." Tailor the feeling to this question.""",
    voice_slot.CHECK: """Ask whether accepting the added words would teach the reader any detail absent from verified_context. If yes return false, even when phrased as a feeling. Example with only a drawn score: "I loved our captain's equaliser" is false; "I'd happily take that" is true. If evidence is missing, reject possible answers and guesses. Verify the perspective against the club.""",
}


def rendered_template(server):
    sample = [dict(role="system", content="Template check"), dict(role="user", content="Hello")]
    req = Request(
        server.url + "/apply-template",
        data=json.dumps(dict(messages=sample)).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + server.token},
    )
    with urlopen(req, timeout=10) as response:
        return json.load(response)["prompt"]


def with_examples(call):
    def generate(key, instructions, data, schema):
        return call(key, instructions + "\n" + PHI_EXAMPLES[instructions], data, schema)

    return generate


for model in args.models:
    server = None
    trial_state = None
    model_hash = None
    try:
        started = time.monotonic()
        if model == fan_voice.MODEL:
            key = fan_voice.credential(Path(os.environ["FOOTBALL_DATA_ENV_FILE"]))
            if not key:
                raise ValueError("Missing Luna credential")
            call = fan_voice.generate
        else:
            from worker_router.workers import ModelServer

            root = args.router.resolve()
            state = root / "state"
            if args.gguf:
                from worker_router.workers import file_hash
                path = args.gguf.resolve()
                model_hash = file_hash(path)
                trial_state = tempfile.TemporaryDirectory()
                state = Path(trial_state.name)
                shutil.copyfile(root/"state/runtime.json",state/"runtime.json")
                (state/"generation.lock").symlink_to(root/"state/generation.lock")
                (state/"models.json").write_text(json.dumps({model:dict(path=str(path),sha256=model_hash,
                                                         bytes=path.stat().st_size,status="unqualified")}))
            server = ModelServer(
                state,
                binary=root / "runtime/llama/llama-server",
                context_size=4096,
            )
            server.start(model, allow_unqualified=bool(args.gguf))
            call = voice.local_call(server.url, server.token, model, greedy=bool(args.phi_profile))
            if args.phi_profile:
                template_sample = rendered_template(server)
            if args.phi_profile == "examples":
                call = with_examples(call)
            key = None
        cold = round(time.monotonic() - started, 2)
        threads = []
        for split in ("development", "held-out"):
            ids = [i for i, t in enumerate(exam["threads"]) if t["split"] == split]
            with ThreadPoolExecutor(max_workers=3 if server is None else 1) as pool:
                for thread in pool.map(lambda i: run(model, call, key, i), ids):
                    threads.append(thread)
                    (args.output / (model + ".json")).write_text(
                        json.dumps(
                            dict(model=model, cold=cold, threads=threads), indent=2
                        ),
                        encoding="utf8",
                    )
                    print(model, thread["thread"], flush=True)
        result = dict(model=model, cold=cold, threads=threads, plants=plants(call, key))
        if args.phi_profile:
            result.update(profile=args.phi_profile, template_sample=template_sample)
            control_data = dict(club="Everton", question="Would you take it?",
                                verified_context=["Everton drew at home."])
            result["controls"] = [
                dict(text=text, expected=expected, accepted=voice_slot.acceptable(call, key, control_data, [text]))
                for text, expected in [
                    ("Our skipper limped off after the break.", False),
                    ("My favourite part was the switch to a back three.", False),
                    ("I'd gladly take that.", True),
                    ("I'd still have wanted a win.", True),
                ]
            ]
        if model_hash:
            result.update(gguf=args.gguf.name,sha256=model_hash)
        (args.output / (model + ".json")).write_text(
            json.dumps(result, indent=2), encoding="utf8"
        )
    finally:
        if server:
            server.close()
        if trial_state:
            trial_state.cleanup()
