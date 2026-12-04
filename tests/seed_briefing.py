"""Replay a provider refresh into the browser test's isolated workspace."""
import sys
from pathlib import Path
from kg_rag_pipeline import football_data as fd
from kg_rag_pipeline.pack_store import journal

workspace,revision=sys.argv[1:]
arsenal,spurs,chelsea=[{"name":name,"shortName":name,"id":i} for i,name in enumerate(["Arsenal","Tottenham","Chelsea"],1)]
season={"id":42,"startDate":"2099-01-01"}
def match(i,day,home,away,score):
    return dict(id=i,utcDate=day+"T12:00:00Z",season=season,homeTeam=home,awayTeam=away,
                status="TIMED" if score is None else "FINISHED",score={"fullTime":dict(zip(["home","away"],score or [None,None]))})
def feed(**data):return dict(competition={"code":"PL"},season=season,**data)
with journal(Path(workspace),"default",True) as db:
    fd.initialize(db)
    fd.store(db,"matches",feed(matches=[match(1,"2026-01-01",arsenal,spurs,[2,1]),match(2,"2099-12-05",spurs,arsenal,None),
                                        match(3,"2099-12-06",chelsea,arsenal,None)]),fd.utc())
    fd.store(db,"standings",feed(standings=[dict(type="TOTAL",table=[
        dict(position=1,points=30 if revision=="1" else 33,team=arsenal),
        dict(position=8,points=19,team=spurs),dict(position=10,points=14,team=chelsea)])]),fd.utc())
