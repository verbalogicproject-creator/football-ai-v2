"""Discover, list and review dated news in a Football-AI project."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"files/pipeline"))
from kg_rag_pipeline import daily_news as news, football_data as fd, club_bulletins
from kg_rag_pipeline.pack_store import journal


def pending(workspace,project):
    with journal(workspace,project) as db:
        news.tables(db)
        return [dict(key=k,**json.loads(raw)) for k,raw in db.execute(
            "select key,document from news_leads where decision='pending' order by club,key")]


def review(workspace,project,key,row,cache,capture=None):
    from wiki_source_research.dated_claims import reopen
    with journal(workspace,project) as db:
        item=db.execute("select club,document,decision from news_leads where key=?", (key,)).fetchone()
    if not item:raise ValueError("Unknown lead")
    club,raw,decision=item
    if decision!="pending":return decision
    lead=json.loads(raw)
    code,_,cid=club.split("-")
    pilot=dict(member=(code,None,{"id":int(cid)}),language=news.PILOTS[club][1],news=[])
    if row["club"]!=club or row["source"]["url"]!=lead["url"]:
        raise ValueError("Review must identify the discovered club and publication")
    if row["source"]["passage"]!=lead["passage"]:
        raise ValueError("Review must cite the captured passage")
    if not row.get("subject","").strip() or not row.get("status","").strip():
        raise ValueError("Resolve the subject and the precise event status before approval")
    if row["kind"]=="availability" and row["status"] not in {
        "ruled_out","suspended","returned_to_training","available","in_squad","uncertain"}:
        raise ValueError("Unknown availability status")
    record=club_bulletins.prepare(row,pilot,cache,"review",capture or reopen)
    now=fd.utc()
    if news.news_time(row)>news.instant(now):raise ValueError("Publication is in the future")
    with journal(workspace,project,True) as db:
        state=db.execute("select decision from news_leads where club=? and key=?",(club,key)).fetchone()[0]
        if state!="pending":return state
        events=news.verified(db,club,news.instant(now))
        related=[e for e in events if e["subject"].casefold()==row["subject"].casefold() and e["kind"]==row["kind"]]
        duplicate=next((e for e in related if e["id"]==row["id"] and e["status"]==row["status"]),None)
        if duplicate:
            identity=duplicate["id"]
        else:
            older=[e for e in related if news.news_time(e)<=news.news_time(row)]
            if "fixture" in row:
                if type(row["fixture"]) is not int:raise ValueError("Expected a provider fixture ID")
                record["event"]["fixture"]=row["fixture"]
            record["event"].update(status=row["status"],observed_at=lead["observed"],verified_at=now,
                                   supersedes=older[0]["id"] if older else None)
            club_bulletins.save(db,[record],{club:pilot},{})
            identity=record["event"]["id"]
        db.execute("update news_leads set decision=? where club=? and key=?",(identity,club,key))
    return identity


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--project",default="default")
    commands=p.add_subparsers(dest="command",required=True)
    scan=commands.add_parser("discover")
    scan.add_argument("--club",choices=news.PILOTS)
    commands.add_parser("pending")
    approve=commands.add_parser("approve")
    approve.add_argument("key");approve.add_argument("reviewed",type=Path)
    reject=commands.add_parser("dismiss");reject.add_argument("key")
    a=p.parse_args()
    a.workspace.mkdir(parents=True,exist_ok=True)
    if a.command=="discover":
        result=[news.discover(a.workspace,a.project,c) for c in ([a.club] if a.club else news.PILOTS)]
        from kg_rag_pipeline import matchday, match_forecast
        from kg_rag_pipeline.bilingual_supporters import Editions
        from kg_rag_pipeline.pack_store import install
        import gzip
        install("football",a.workspace)
        groups=dict(matchday.PROGRAMME)
        with gzip.open(club_bulletins.PACKS/"matchday-europe.json.gz","rt",encoding="utf8") as f:
            groups.update(json.load(f))
        envfile=Path(__import__("os").environ.get("FOOTBALL_DATA_ENV_FILE",a.workspace.parent/".env"))
        snapshots=matchday.Snapshots(a.workspace,envfile,fd.fetch,groups)
        for summary in result:
            club=summary["club"]
            code,year,cid=club.split("-")
            group=groups[code]
            team=next(t for t in group["clubs"] if t["id"]==int(cid))
            snapshots.prepare(a.project,code)
            with journal(a.workspace,a.project,True) as db:
                ctx=matchday.match_context(db,(code,group,team),[],"UTC")
                issued=match_forecast.issue(db,club,ctx,fd.utc())
                summary["forecast_receipt"]=issued["id"] if issued else None
    elif a.command=="pending":result=pending(a.workspace,a.project)
    elif a.command=="approve":
        result=review(a.workspace,a.project,a.key,json.loads(a.reviewed.read_bytes()),a.workspace/"news-captures")
    else:
        with journal(a.workspace,a.project,True) as db:
            result=db.execute("update news_leads set decision='dismissed' where key=? and decision='pending'",(a.key,)).rowcount
    print(json.dumps(result,ensure_ascii=True,indent=2))
    if a.command=="discover" and any(r["errors"] for r in result):sys.exit(1)


if __name__=="__main__":main()
