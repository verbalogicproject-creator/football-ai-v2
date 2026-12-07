"""Exercise a true football record, a competition-scope control and validated resume."""
import argparse
from pathlib import Path
from club_workers import audit_claims, read, write

ROOT = Path(__file__).resolve().parents[1]
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    args = parser.parse_args()
    edition = read(ROOT / "release/europe/staging/SA/gemini-qualification/SA/edition.json")
    club = next(c for c in edition["clubs"] if c["id"] == 5911)
    story = next(s for s in club["stories"] if s["id"] == "record-league-appearances")
    good = dict(question=story["questions"]["en"][0], answer=story["answer"], refs=story["refs"])
    wrong = dict(good, answer={"en": "Fulvio Saini made 552 appearances in all competitions.",
                                "it": "Fulvio Saini ha totalizzato 552 presenze in tutte le competizioni."})
    packet = args.stage / "auditor", club["name"], "it", [good, wrong], edition["passages"]
    decisions, cached = audit_claims(*packet)
    if {r["i"]: r["accepted"] for r in decisions["items"]} != {0: True, 1: False}:
        raise ValueError("Competition control failed")
    def no_call(_):
        raise AssertionError("Validated resume called the model")
    repeated, reused = audit_claims(*packet, invoke=no_call)
    if repeated != decisions or not reused:
        raise AssertionError("Resume failed")
    write(args.stage / "acceptance.json", dict(initial_cache_hit=cached, resume_cache_hit=reused,
          resume_model_calls=0, decisions=decisions))
    print(decisions, flush=True)

if __name__ == "__main__":
    main()
