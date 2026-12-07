"""Replay the independently inspected implementations from the December worker trial."""
import hashlib
import json
from pathlib import Path
import time

from club_workers import AUDITOR, handoff, read, terra, write

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release/europe/staging/worker-wave/comparison"
INSPECTED = {"gemini-4-hydrogen-medium": "75f2de5e3964e23097dba76eea0fd4380e10bdeddf84990c96d9c80eee5b0c33",
             "gpt-6-luna": "5d2c66883cbf4a8959f8ab616b6dbdcfb9bbf16dfcab0779a358d192bb87e36c"}


def check(model):
    code = read(OUT / model / "result.json")["code"]
    if hashlib.sha256(code.encode()).hexdigest() != INSPECTED[model]:
        raise ValueError("Inspect changed implementation before execution")
    cases = [([], 0), ([(1, 1)], 0), ([(1, 3), (3, 6)], 5),
             ([(5, 7), (1, 2), (2, 6)], 6), ([(0, 10), (1, 2), (0, 10)], 10),
             ([(-1.5, 1), (3, 7)], 6.5)]
    scope = {"__builtins__": {"ValueError": ValueError, "sorted": sorted, "max": max}}
    exec(code, scope)
    for intervals, expected in cases:
        before = intervals.copy()
        if scope["active_seconds"](intervals) != expected or before != intervals:
            raise ValueError("Result mismatch or input mutation")
        if scope["active_seconds"](iter(intervals)) != expected:
            raise ValueError("Iterator support failed")
    try:
        scope["active_seconds"]([(4, 3)])
    except ValueError:
        pass
    else:
        raise ValueError("Accepted backwards interval")
    return code, len(cases) * 2 + 1


def main():
    results = {}
    for model in INSPECTED:
        start = time.monotonic()
        code, checks = check(model)
        test_s = time.monotonic() - start
        def validate(obj):
            if type(obj.get("accepted")) is not bool or not obj.get("reason"):
                raise ValueError("Missing reviewer verdict")
        prompt = ("Independently review code for computing union duration of numeric intervals. "
                  "Must support empty, unsorted, nested, touching, disjoint, zero length, "
                  "iterable/generator inputs, preserve caller input and reject backwards intervals. "
                  "No tools. Return JSON {accepted:boolean,reason:string}.\n" + code)
        review, cached = handoff(OUT / model / "review", "review", AUDITOR, prompt,
                                 lambda p: terra(p, 180), validate)
        results[model] = dict(executable_checks=checks, test_seconds=test_s, review=review,
                              review_cache_hit=cached,
                              implementation=read(OUT / model / "checkpoint.json"),
                              reviewer=read(OUT / model / "review/checkpoint.json"))
    write(OUT / "implementation-results.json", results)
    print(json.dumps({k: v["review"] for k, v in results.items()}))

if __name__ == "__main__":
    main()
