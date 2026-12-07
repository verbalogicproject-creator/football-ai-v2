"""Exercise Flags fixture identity and semantic parity on football and calculus."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def parity_trial(flags, root):
    from query_factory.generator.fixture_builder import build_fixture_database, logical_fixture_checksum
    from query_factory.parity import load_mapping, normalize_result, validate_result

    (root/"query_packs").mkdir()
    domains = root/"domain_packs"
    shutil.copytree(flags/"domain_packs/calculus",domains/"calculus")
    football = domains/"football"
    shutil.copytree(domains/"calculus", football)
    config = json.loads((football/"domain.json").read_bytes())
    # Use the fixture builder with a real staged football claim and evidence ID.
    config["id"] = "football"
    edition = ROOT/"release/europe/staging/soccer-recovery/DED/edition.json"
    data = json.loads(edition.read_bytes())
    story = next(s for c in data["clubs"] if c["id"]==666 for s in c["stories"] if s["id"]=="archive-0-pec-cup-1977")
    ref = story["refs"][0]
    (football/"sources/fixture-notes.md").write_text(data["passages"][ref]["passage"],encoding="utf8")
    config["sources"][0]["citation"] = data["passages"][ref]["url"]
    config["provenance"]["source"] = edition.name
    (football/"domain.json").write_text(json.dumps(config),encoding="utf8")
    with closing(sqlite3.connect(":memory:")) as seed:
        seed.executescript((football/"schema.sql").read_text())
        seed.executemany("insert into nodes values(?,?,?,?,?)",[(45,"story",story["subject"],story["answer"]["en"],story["id"]),
                                                                (44,"source",ref,data["passages"][ref]["passage"],str(data["passages"][ref]["revision"]))])
        seed.execute("insert into edges values(57,45,44,'cites')")
        inserts=[line for line in seed.iterdump() if line.startswith("INSERT INTO")]
    (football/"seed.sql").write_text("\n".join(inserts),encoding="utf8")
    mapping = load_mapping(flags/"query_packs/impact_analysis/dkg-recipe.json")
    # Adapt the result contract's declared fields to the observed directed edge.
    mapping = dict(mapping,semantic_fields={"source":"source","target":"target","relation":"relation"})

    def observe(db, domain, revision):
        source,target,relation = db.execute("select source_id,target_id,relation from edges where id=57").fetchone()
        item=dict(id="57",attributes=dict(source=source,target=target,relation=relation),
                  evidence=[dict(source=domain,record_ids=["57",str(source),str(target)],relationship=relation)])
        native=dict(schema_version="query-result/v1",query_id=mapping["flags_query_id"],domain_id=domain,status="ok",
                    items=[item],summary="Directed edge",warnings=[],meta={"result_count":1})
        r=normalize_result(mapping,case_id="impact_analysis.positive",source_binding=dict(revision=revision,domain=domain),result=native)
        validate_result(r)
        return r

    rows={}
    for domain in ("football","calculus"):
        a=build_fixture_database(root,domain_id=domain)
        b=build_fixture_database(root,domain_id=domain,output=f"build/{domain}-repeat.db")
        revision=hashlib.sha256((domains/domain/"sources/fixture-notes.md").read_bytes()).hexdigest()
        with closing(sqlite3.connect(root/a["output"])) as db, closing(sqlite3.connect(root/b["output"])) as repeat:
            previous=observe(db,domain,revision)
            changed=observe(db,domain,revision+"-superseded")
            db.execute("update edges set source_id=target_id,target_id=source_id where id=57")
            reversed_edge=observe(db,domain,revision)
            rows[domain]=dict(repeat_checksum_equal=a["logical_checksum"]==b["logical_checksum"],logical_checksum=a["logical_checksum"],
                              repeat_receipt_equal=previous["result_sha256"]==observe(repeat,domain,revision)["result_sha256"],
                              reversed_edge_changes_semantics=previous["semantic_sha256"]!=reversed_edge["semantic_sha256"],
                              reversed_edge_changes_database=a["logical_checksum"]!=logical_fixture_checksum(db),
                              revised_source_changes_binding=previous["source_binding_sha256"]!=changed["source_binding_sha256"],
                              revised_source_changes_receipt=previous["result_sha256"]!=changed["result_sha256"])
    return rows


def timing_trial():
    from workflow_analyzer import WorkflowAnalyzer, WorkflowStep
    result={}
    for league in ("SA","DED"):
        timing=json.loads((ROOT/f"release/europe/staging/soccer-recovery/{league}/exam-timing.json").read_bytes())
        measured={name:timing[name+"_seconds"] for name in ("shared","independent")}
        steps=[WorkflowStep(name=name,complexity="moderate",estimated_time_hours=seconds/3600)
               for name,seconds in measured.items()]
        model=WorkflowAnalyzer().analyze_workflow(steps)
        result[league]=dict(measured_seconds=measured,cache_hits=timing["preexisting_grade_hits"],
                            newly_graded=timing["newly_graded"],proposed=model.optimization_results)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node_ai",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    source=args.node_ai.resolve()
    sys.path[:0]=[str(source/"tools"),str(source/"flags")]
    with tempfile.TemporaryDirectory() as temp:
        result=dict(flags=parity_trial(source/"flags",Path(temp)),workflow=timing_trial())
    args.output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
