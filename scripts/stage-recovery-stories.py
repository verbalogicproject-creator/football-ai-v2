"""Add two missing relegation accounts to separate, unpublished editions."""
from pathlib import Path
import argparse
import gzip
import json

ROOT=Path(__file__).resolve().parents[1]
STORIES=[
 ("SA",103,"wp-en-1389254001-b813b575fea6273e",1982,"Bologna's consecutive relegations",
  {"en":"Bologna went down from Serie A in 1981–82 after fighting for survival with Cagliari and Genoa. A second successive relegation took the club into Serie C1.",
   "it":"Il Bologna retrocesse dalla Serie A nel 1981–82 dopo aver lottato per la salvezza con Cagliari e Genoa. Con la seconda retrocessione consecutiva scese in Serie C1."},
  {"en":"Bologna won promotion from C1 the next year and returned to Serie A for 1988–89.","it":"Il Bologna risalì dalla C1 l'anno dopo e tornò in Serie A nella stagione 1988–89."},
  {"en":["How far down the pyramid did those consecutive relegations take Bologna?"],"it":["In quale serie ci portarono le due retrocessioni consecutive?"]}),
 ("DED",666,"wp-nl-72296829-850bd31db3d00263",2018,"Twente's second relegation",
  {"en":"In 2017–18 Twente were relegated from the Eredivisie for the second time in their history.","nl":"In het seizoen 2017/18 degradeerde FC Twente voor de tweede keer uit de Eredivisie."},
  {"en":"Twente won the Eerste Divisie in 2018–19 and returned immediately.","nl":"Een jaar later keerde Twente als kampioen van de Eerste Divisie terug."},
  {"en":["Which season brought our second relegation from the Eredivisie?"],"nl":["Wanneer degradeerden we voor de tweede keer uit de Eredivisie?"]})
]


def build(base,out):
    archive=json.loads(gzip.decompress((ROOT/"files/pipeline/kg_rag_pipeline/packs/football/history-europe.json.gz").read_bytes()))
    for code,cid,key,year,label,answer,followup,qs in STORIES:
        data=json.loads((base/code/"edition.json").read_bytes())
        club=next(c for c in data["clubs"] if c["id"]==cid)
        ref=f"{cid}-{key}"
        sources=[dict(page["meta"],id=k,section=s,passage=p) for page in archive[f"{code}-{cid}"] for k,s,p in page["rows"] if k==key]
        if len(sources)!=1:raise ValueError("Expected one pinned source")
        data["passages"][ref]=sources[0]
        club["stories"].append(dict(id=f"recovered-relegation-{year}",topic="painful_defeat",subject=label,
                                   era=year,refs=[ref],answer=answer,followup=followup,questions=qs))
        dest=out/code/"edition.json"
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open("x",encoding="utf8") as f:json.dump(data,f,ensure_ascii=False,indent=2)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("base",type=Path);p.add_argument("out",type=Path)
    args=p.parse_args();build(args.base,args.out)
