"""Offline, paired supporter retrieval and infobox trials on the December recovery edition."""
import argparse
import gzip
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import time
from urllib.error import URLError
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / "release/europe/staging/soccer-recovery"
ARCHIVE = ROOT / "files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz"
PINS = {"SA":"11432311b8403df8314b631d30214d763f9454e9b4f2ca82f8261e23cf83497e",
        "DED":"c73b5cdd864dc0e8f201a4eea4664dfd306dab871e39bf12cbee4e3d56efa79e",
        "archive":"c4ec42078b9a4678436901515fb687ccb4e997d68a92f018b0bd56a34a8d8d37"}
# Evaluator-owned cases. The graph and indexes receive only the staged club corpus.
# The expected source is a reviewed account. Equivalent passages are accepted below
# when the response and the independently reopened passage both carry the key facts.
CASES = [
    (103, "en", "Bologna's Brigate Rossoblù and Commandos joined forces. Which year was that?", "archive-0-forever-ultras", ("1974",)),
    (103, "it", "Per il Bologna, a quanto ammonta il bottino di reti di Angelo Schiavio?", "archive-0-angelo-schiavio", ("251",)),
    (471, "en", "Which opponent did Sassuolo overcome to clinch its 2013 promotion from Serie B?", "archive-0-livorno-promotion", ("livorno",)),
    (471, "it", "Nel 2014 quale avversaria subì quattro gol nella partita che assicurò la salvezza al Sassuolo?", "archive-0-genoa-survival", ("genoa",)),
    (666, "en", "What was Blaise Nkufo's record goal total for Twente?", "archive-0-blaise-nkufo", ("138",)),
    (666, "nl", "Welke tegenstander moest in 1977 buigen voor Twente bij de eerste bekerwinst?", "archive-0-pec-cup-1977", ("zwolle",)),
    (666, "nl", "Hoeveel doelpunten maakt Twente in de bekerfinale van 2040?", None, ()),
    (103, "en", "Which player will score Bologna's fifth goal in the cup final in 2040?", None, ()),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_graph(path, club):
    """Club-scoped projection includes both languages and all actual references."""
    with sqlite3.connect(path) as db:
        db.execute("create table nodes(id text primary key, name text, type text, description text)")
        db.execute("create table edges(from_node text,to_node text,type text,weight real)")
        for story in sorted(club["stories"], key=lambda s: s["id"]):
            text = " ".join(list(story["answer"].values()) + list(story["followup"].values()))
            db.execute("insert into nodes values(?,?,?,?)", (story["id"], story["subject"], "story", text))
            for ref in story["refs"]:
                db.execute("insert or ignore into nodes values(?,?,?,?)", ("source:"+ref, ref, "source", ""))
                db.execute("insert into edges values(?,?,?,?)", (story["id"], "source:"+ref, "cites", 1))


def parser_trial(parser):
    archive = json.loads(gzip.decompress(ARCHIVE.read_bytes()))
    cases = [("SA-103","en","Bologna FC 1909","Founded","1909"),("SA-103","it","Bologna Football Club 1909","Fondazione","1909"),
             ("DED-666","nl","FC Twente","Opgericht","1965")]
    rows = []
    for team, lang, title, key, expected in cases:
        page = next(p for p in archive[team] if p["meta"]["language"] == lang and p["meta"]["title"] == title)
        fields = [r for r in page["rows"] if r[1].startswith("Infobox / ")]
        ref, _, observed = next(r for r in fields if r[1] == "Infobox / " + key)
        result = parser.parse("\n".join(r[2] for r in fields), ref)
        extracted = result.get("infobox", {})
        expected_fields = {}
        aliases={"full name":"full_name","nicknames":"nickname","bijnaam":"nickname",
                 "founded":"founded","fondazione":"founded","opgericht":"founded",
                 "stadium":"ground","stadio":"ground","stadion":"ground"}
        for field_ref, section, text in fields:
            label,value = text.split("|",1)
            name = aliases[label.strip().casefold()]
            candidate = extracted.get(name,"").strip().lstrip("|").strip()
            expected_fields[name]=dict(ref=field_ref,accepted=value.strip(),candidate=candidate,
                                       correct=candidate==value.strip())
        rows.append(dict(club=team, language=lang, source=ref, revision=page["meta"]["revision"],
                         baseline=observed, baseline_correct=expected in observed, extracted=extracted,
                         field_comparison=expected_fields,additional_fields=sorted(extracted.keys()-expected_fields.keys()),
                         candidate_correct=any(expected in str(extracted.get(k,"")) for k in ("founded",key.lower()))))
    return rows


def run(tools_dir):
    sys.path[:0] = [str(tools_dir), str(ROOT/"files/pipeline"), str(ROOT/"files/pipeline/tests")]
    from miner_retriever import MinerRetriever
    from structural_embedding_miner import StructuralEmbeddingMiner
    from topology_miner import TopologyMiner
    from wikipedia_football_parser import WikipediaFootballParser
    from kg_rag_pipeline.bilingual_supporters import digest
    from kg_rag_pipeline.pack_server import create_app
    from kg_rag_pipeline.pack_store import install
    from test_league_import import ASGIClient

    def offline(*args, **kwargs):
        raise URLError("offline fixture")

    os.environ.update(FOOTBALL_PREVIEW_EDITIONS=str(STAGED), FOOTBALL_DATA_API="", OPENAI_API_KEY="",
                      FOOTBALL_DATA_ENV_FILE=os.devnull, FOOTBALL_SA_RETRIEVAL="baseline", FOOTBALL_DED_RETRIEVAL="baseline")
    if any(sha(STAGED/c/"edition.json")!=PINS[c] for c in ("SA","DED")) or sha(ARCHIVE)!=PINS["archive"]:
        raise ValueError("Requalify the independent source keys for the new revision")
    indexes=list((STAGED/"SA/index").glob("*.zip"))
    if len(indexes)!=1:
        raise ValueError("Expected one exact staged index for the qualified Italian control")
    for port in (18049,18051):
        with socket.create_connection(("127.0.0.1",port),timeout=2):
            pass
    os.environ.update(FOOTBALL_SA_INDEX=str(indexes[0]),FOOTBALL_SA_EVIDENCE_PORT="18049",FOOTBALL_EMBED_PORT="18051")
    report = dict(archive=sha(ARCHIVE), editions={}, cases=[], fallbacks=[], index_runs=[],
                  control="Offline staged app, baseline Italian router and separately qualified dense Italian router; Dutch uses baseline. Isolated conversation per question and mode.",
                  italian_index_sha256=sha(indexes[0]),
                  challenger="Top reviewed story rendered in the requested language with its stored sources; no production routing or abstention layer.",
                  tools={p:sha(tools_dir/p) for p in ("miner_retriever.py","structural_embedding_miner.py","topology_miner.py","wikipedia_football_parser.py")},
                  dependencies={p:importlib.metadata.version(p) for p in ("networkx","scipy","numpy")},
                  parser=parser_trial(WikipediaFootballParser()))
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        install("football", root/"workspace")
        client = ASGIClient(create_app(root/"workspace",fetch_resource=offline))
        for cid in sorted({r[0] for r in CASES}):
            league = "DED" if cid == 666 else "SA"
            edition = STAGED/league/"edition.json"
            report["editions"][league] = sha(edition)
            data = json.loads(edition.read_bytes())
            club = next(c for c in data["clubs"] if c["id"] == cid)
            stories = {s["id"]:s for s in club["stories"]}
            graph = root/f"{cid}.db"
            results = root/f"{cid}-index.db"
            build_graph(graph, club)
            for cls in (StructuralEmbeddingMiner,TopologyMiner):
                miner = cls(str(graph),str(results))
                try:
                    miner.run()
                finally:
                    miner.close()
            report["index_runs"].append(dict(club=cid,stories=len(stories),graph_sha256=sha(graph)))
            retriever = MinerRetriever(str(graph),str(results))
            try:
                for i,(club_id, lang, question, key, facts) in enumerate(CASES):
                    if club_id != cid:
                        continue
                    api=f"/api/projects/trial{i}"
                    def score(answer, refs):
                        reopened = [client.get(f"{api}/source/{r}") for r in refs]
                        documents = [r.json()["original"].get("source",{}) for r in reopened if r.status_code==200]
                        cited = " ".join(str(d.get("passage","")) for d in documents).casefold()
                        anchored = set(refs) & {"history-eu-"+digest(data["passages"][r]) for r in stories[key]["refs"]} if key else set()
                        if key:
                            good = all(f in answer.casefold() for f in facts) and all(r.status_code==200 for r in reopened) and bool(anchored or documents and all(f in cited for f in facts))
                        else:
                            good = any(t in answer.casefold() for t in ("can't know","cannot know","have no verified",
                                                                        "geen geverifieerde","niet weten","andere geverifieerde bron nodig"))
                        return dict(answer=answer,refs=refs,reopened=[r.status_code for r in reopened],passed=good)
                    before=time.perf_counter()
                    os.environ["FOOTBALL_SA_RETRIEVAL"]="baseline"
                    actual=client.post(api+"/fans/chat",json=dict(club_id=f"{league}-2026-{cid}",message=question)).json()
                    elapsed=time.perf_counter()-before
                    row=dict(club=cid,language=lang,question=question,expected_story=key,required_facts=facts,
                             control=dict(score(actual["response"],[s["ref"] for s in actual["sources"]]),ms=round(1000*elapsed,2)))
                    os.environ["FOOTBALL_SA_RETRIEVAL"]="dense"
                    api=f"/api/projects/qualified{i}"
                    before=time.perf_counter()
                    actual=client.post(api+"/fans/chat",json=dict(club_id=f"{league}-2026-{cid}",message=question)).json()
                    elapsed=time.perf_counter()-before
                    row["qualified"]=dict(score(actual["response"],[s["ref"] for s in actual["sources"]]),ms=round(1000*elapsed,2))
                    for label,graph_on,dense in (("lexical",False,False),("graph",True,False),("graph_dense",True,True)):
                        before=time.perf_counter()
                        hits=retriever.query(question,k=8,use_rerank=False,use_n2v=False,use_graph=graph_on,use_dense=dense)
                        elapsed=time.perf_counter()-before
                        chosen=next((h for h in hits if h.node_id in stories),None)
                        story=stories[chosen.node_id] if chosen else None
                        answer=story["answer"][lang]+" "+story["followup"][lang] if story else ""
                        refs=["history-eu-"+digest(data["passages"][r]) for r in story["refs"]] if story else []
                        row[label]=dict(score(answer,refs),node=chosen.node_id if chosen else None,
                                        ms=round(1000*elapsed,2),signals=sorted({e.source for h in hits for e in h.evidence}))
                    report["cases"].append(row)
            finally:
                retriever.close()
            missing=root/"absent.db"
            probe=MinerRetriever(str(graph),str(missing))
            try:
                with patch("urllib.request.urlopen",side_effect=offline):
                    hits=probe.query(club["name"],use_rerank=True,use_n2v=False)
                diagnostics={stage:dict(info,reason=info["reason"].replace(str(root),"<trial>"))
                             for stage,info in probe.stage_diagnostics.items()}
                report["fallbacks"].append(dict(club=cid,diagnostics=diagnostics,
                       signals=sorted({e.source for h in hits for e in h.evidence}),missing_db_created=missing.exists()))
            finally:
                probe.close()
    report["correct"]={r:sum(c[r]["passed"] for c in report["cases"]) for r in ("control","qualified","lexical","graph","graph_dense")}
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools_dir",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    report=run(args.tools_dir.resolve())
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(report["correct"])
