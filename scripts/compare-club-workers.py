"""Compare implementation routes on identical input; retain code for independent checking."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from club_workers import BUILDER, IMPLEMENTER, handoff, terra
from club_stream import gemini

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release/europe/staging/worker-wave/comparison"
PROMPT = """Implement a small Python function active_seconds(intervals) for our club-worker
scorecard. Input is an iterable of (start, end) numeric times in seconds. Return the
duration covered by at least one interval, allowing overlaps, touching intervals,
empty input and zero-length intervals. Preserve caller input. Reject backwards intervals
with ValueError. No imports, tools, file access, examples or annotations. Return a JSON
object with a single key code giving the full function definition as a Python string."""


def run(model):
    def validate(obj):
        if not isinstance(obj.get("code"), str) or not obj["code"].startswith("def active_seconds("):
            raise ValueError("Expected one function")
    def call(prompt):
        if model == IMPLEMENTER:
            return terra(prompt, 200, model)
        return gemini(prompt, model, ROOT / ".runtime/worker-wave/model-streams/comparison")
    handoff(OUT / model, "implementation", model, PROMPT, call, validate)
    print(model, flush=True)

if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run, (IMPLEMENTER, BUILDER)))
