"""Compare staged supporter replies under two frozen runtimes using the same regression cases."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import sys
from time import perf_counter

PROJECT = Path(__file__).resolve().parents[1]
STAGING = PROJECT / "release/europe/staging/soccer-recovery"
CODES = ("SA", "DED")


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--cold", action="store_true",
                        help="Start each league without a preparatory chat turn")
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    sys.path[:0] = [str(runtime/"files/pipeline"),str(runtime/"scripts")]
    for code in CODES:
        for key in ("RETRIEVAL","INDEX","EVIDENCE_PORT"):
            os.environ.pop(f"FOOTBALL_{code}_{key}",None)
    os.environ.update(FOOTBALL_QUALIFICATION_STAGING=str(STAGING),FOOTBALL_DATA_ENV_FILE=os.devnull,
                      OPENAI_API_KEY="",FOOTBALL_DATA_API="",FOOTBALL_SA_RETRIEVAL="dense",
                      FOOTBALL_SA_INDEX=str(next((STAGING/"SA/index").glob("*.zip"))),
                      FOOTBALL_SA_EVIDENCE_PORT="18049")
    qa=runpy.run_path(str(runtime/"scripts/qualify-europe-holdout.py"))
    original=json.loads((PROJECT/"release/evolved-fresh-clubs.json").read_bytes())["cases"]
    cases=[]
    rows=[]
    warmup_ms={}
    args.out.mkdir(parents=True,exist_ok=True)
    for code in CODES:
        edition=(STAGING/code/"edition.json").read_bytes()
        passages=json.loads(edition)["passages"]
        subset=[c for c in original if c["club"].startswith(code+"-")]
        clubs={c["club"].rsplit("-",1)[1] for c in subset}
        with qa["candidate_client"](code,edition,clubs) as client:
            if not args.cold:
                warm = perf_counter()
                if code == "SA":
                    question = "Which passage describes our club's early history?"
                else:
                    question = "Welke bron beschrijft de geschiedenis van onze club?"
                started = client.post("/api/projects/holdout/fans/chat",
                    json=dict(club_id=subset[0]["club"],message=question,timezone="UTC"))
                if started.status_code != 200:
                    raise ValueError(f"{code} warm-up failed")
                warmup_ms[code]=(perf_counter()-warm)*1000
            for case in subset:
                expected=passages[case["expected_source"]]
                case_id=case["expected_source"]
                cases.append(dict(id=case_id,expect="supported",source=expected["url"],
                    passage=case["expected_passage"],revision=case["expected_revision"],
                    required=[re.escape(term) for term in case["expected_terms"]]))
                start=perf_counter()
                response=client.post("/api/projects/holdout/fans/chat",
                    json=dict(club_id=case["club"],message=case["question"],timezone="UTC"))
                if response.status_code!=200:
                    raise ValueError(f"Chat failed on {case_id}")
                reply=response.json()
                citations=[]
                for item in reply["sources"]:
                    opened=client.get(item["url"])
                    if opened.status_code!=200:
                        raise ValueError(f"Cannot reopen {item['ref']}")
                    citation=opened.json()["citation"]
                    citations.append(dict(source=citation["url"],passage=citation["passage"],
                                          revision=citation["revision"]))
                language=reply["discussion"]["language"]
                status="supported" if citations and language==case["expected_language"] else "other"
                rows.append(dict(id=case_id,elapsed_ms=(perf_counter()-start)*1000,
                    observed=dict(reply=reply["response"],status=status,sources=citations,language=language)))
    fixture=args.out/"cases.json"
    write(fixture,cases)
    write(args.out/"observed.json",dict(domain="supporter-comparisons",
        exam_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest(),
        temperature="cold-app" if args.cold else "warm-app",warmup_ms=warmup_ms,rows=rows))


if __name__ == "__main__":
    main()
