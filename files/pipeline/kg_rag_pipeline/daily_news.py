"""Discover official articles and queue their original passages for editorial review."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
import re
from urllib.parse import urlencode, urljoin, urlsplit

from . import football_data as fd
from .bilingual_supporters import active_news, news_order, news_time, news_visible, normal
from .pack_store import journal

PILOTS = {
    "SA-2026-471": ("Sassuolo","it","https://www.sassuolocalcio.it/"),
    "SA-2026-103": ("Bologna","it","https://www.bolognafc.it/"),
    "DED-2026-666": ("FC Twente","nl","https://fctwente.nl/nieuws"),
    "PL-2026-64": ("Liverpool","en","https://www.liverpoolfc.com/news"),
    "PL-2026-62": ("Everton","en","https://www.evertonfc.com/news/"),
}
TOPIC = re.compile(r"injur|availab|training|suspens|signing|transfer|appoint|team news|line.up|medical|infortun|allenamento|convocat|squalific|acquist|cedut|allenatore|blessur|inzetbaar|selectie|trainer|schors|contract",re.I)


class Article(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.links, self.paragraphs = [],[]
        self.anchor = None
        self.date = self.title = ""
        self.tag = self.href = ""
        self.words = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=="a":
            self.anchor=(a.get("href",""),[])
        if tag in ("p","title","h1"):
            self.tag, self.words, self.href=tag,[],a.get("href","")
        if tag=="meta" and a.get("property")=="article:published_time":
            self.date=a.get("content","")
        if tag=="time" and not self.date:
            self.date=a.get("datetime","")

    def handle_data(self, data):
        if self.tag:self.words.append(data)
        if self.anchor:self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if tag=="a" and self.anchor:
            self.links.append((self.anchor[0]," ".join("".join(self.anchor[1]).split())))
            self.anchor=None
        if tag!=self.tag:return
        value=" ".join("".join(self.words).split())
        if tag=="p" and value:self.paragraphs.append(value)
        if tag=="h1" or (tag=="title" and not self.title):self.title=value
        self.tag=""


def hosts(club):
    from .club_bulletins import approved_hosts
    code,year,cid=club.split("-")
    return approved_hosts({"member":(code,None,{"id":int(cid)})})


def allowed(url, origins):
    u=urlsplit(url)
    return u.scheme=="https" and u.netloc.lower() in origins and not u.fragment


def tables(db):
    db.execute("create table if not exists news_checks(club text primary key,attempt text,success text,error text)")
    db.execute("""create table if not exists news_leads(club text,key text,document text,
               decision text default 'pending',primary key(club,key))""")


def suggestions(club, fetch):
    name,_,url=PILOTS[club]
    origins=hosts(club)
    key=os.getenv("GOOGLE_SEARCH_API_KEY")
    engine=os.getenv("GOOGLE_SEARCH_ENGINE_ID")
    try:
        page=Article(fetch(url))
        links=[urljoin(url,href) for href,title in page.links if TOPIC.search(href+" "+title) and href.strip() not in ("", "#")]
    except (OSError,ValueError):
        if not (key and engine):raise
        links=[]
    if key and engine:
        query="("+ " OR ".join("site:"+h for h in sorted(origins) if h.startswith("www."))+") "+name+" injury suspension transfer manager"
        params=urlencode(dict(key=key,cx=engine,q=query,num=5,dateRestrict="w1"))
        response=json.loads(fetch("https://www.googleapis.com/customsearch/v1?"+params))
        links.extend(r["link"] for r in response.get("items",[]))
    if not links and club=="PL-2026-62":
        import xml.etree.ElementTree as ET
        root=ET.fromstring(fetch(urljoin(url,"/sitemap.xml")))
        links=[n.text for n in root.iter() if n.tag.endswith("}loc") and n.text and "/news/" in n.text and TOPIC.search(n.text.replace("-"," "))]
    links.sort(key=lambda u: (not bool(re.search(r"injur|medical|blessur|inzetbaar|infortun|team-news|allenamento|transfer",u,re.I)),))
    return list(dict.fromkeys(u for u in links if u.rstrip("/")!=url.rstrip("/") and allowed(u,origins)))[:8]


def draft(club,passage):
    """Offer a bilingual draft only for a unique roster identity and a definite status."""
    from . import matchday
    names=sorted({r["player"]["name"] for k,r in matchday.SQUAD_ROWS.items()
                  if k.startswith("supporter-"+club+"-") and r["player"]["name"].casefold() in passage.casefold()})
    if len(names)!=1 or re.search(r"\b(?:might|could|may|if|not available for selection|forse|potrebbe|mogelijk|misschien)\b",passage,re.I):return None
    patterns=[
        (r"ruled out|niet inzetbaar|indisponibile","ruled_out",("is unavailable","non è disponibile","is niet inzetbaar")),
        (r"suspended|squalificat[oa]|geschorst","suspended",("is suspended","è squalificato","is geschorst")),
        (r"returned to training|tornato ad allenarsi|training hervat","returned_to_training",("has returned to training","ha ripreso gli allenamenti","heeft de training hervat")),
        (r"available for selection|disponibile per la convocazione|beschikbaar voor selectie","available",("is available for selection","è disponibile per la convocazione","is beschikbaar voor selectie")),
        (r"named in the squad|inserito tra i convocati|in de wedstrijdselectie","in_squad",("is in the squad","è tra i convocati","zit in de wedstrijdselectie"))]
    hits=[(status,texts) for pattern,status,texts in patterns if re.search(pattern,passage,re.I)]
    if len(hits)!=1:return None
    status,texts=hits[0]
    return dict(subject=names[0],kind="availability",status=status,
                text={lang:names[0]+" "+t+"." for lang,t in zip(("en","it","nl"),texts) if lang in ("en",PILOTS[club][1])})


def discover(workspace,project,club,fetch=None,search=None):
    from wiki_source_research.captures import fetch_document
    fetch=fetch or fetch_document
    added=0
    errors=[]
    try:
        urls=(search or suggestions)(club,fetch)
        if not urls:errors.append("No relevant article links could be checked")
        for url in urls:
            if not allowed(url,hosts(club)):continue
            try:
                raw=fetch(url)
                article=Article(raw)
                passage=next((p for p in article.paragraphs if TOPIC.search(p) and len(p)<=1500),None)
                if not passage:continue
                checked=fd.utc()
                item=dict(club=club,url=url,title=article.title,published=article.date,observed=checked,
                          passage=passage,document_sha256=sha256(raw.encode()).hexdigest(),
                          language=PILOTS[club][1],draft=draft(club,passage))
                key=sha256(json.dumps([url,passage,article.date],ensure_ascii=False).encode()).hexdigest()
                with journal(workspace,project,True) as db:
                    tables(db)
                    added+=db.execute("insert or ignore into news_leads(club,key,document) values(?,?,?)",
                                      (club,key,json.dumps(item))).rowcount
            except (OSError,ValueError) as exc:
                errors.append(f"{urlsplit(url).hostname}: {type(exc).__name__}")
    except (OSError,ValueError) as exc:
        errors.append(type(exc).__name__)
    now=fd.utc()
    with journal(workspace,project,True) as db:
        tables(db)
        db.execute("""insert into news_checks values(?,?,?,?) on conflict(club) do update set
                   attempt=excluded.attempt,success=coalesce(excluded.success,news_checks.success),error=excluded.error""",
                   (club,now,None if errors else now,", ".join(errors) or None))
    return dict(club=club,new_leads=added,errors=errors)


def instant(value):
    d=datetime.fromisoformat(value.replace("Z","+00:00"))
    if d.utcoffset() is None:raise ValueError("Expected a zoned timestamp")
    return d


def verified(db,club,at):
    if not db.execute("select 1 from sqlite_master where name='club_bulletins'").fetchone():return []
    found=[]
    for (raw,) in db.execute("select event from club_bulletins where club=?",(club,)):
        e=json.loads(raw)
        if e.get("verified_at") and news_visible(e, at):
            found.append(e)
    return sorted(found,key=news_order,reverse=True)


def bulletin_fields(event):
    return {key: event.get(key) for key in ("id", "subject", "kind", "status", "published", "verified_at")}


def bulletin_fact(event, language):
    return dict(
        **bulletin_fields(event),
        text=event["text"].get(language, event["text"]["en"]) + " · " + event["published"],
        refs=event["refs"],
    )


def english_bulletin_answer(db, club, question, context):
    """Answer current and explicitly dated news requests from approved club records."""
    q = question.casefold()
    availability = re.search(r"\b(?:availability|unavailable|available|injured|suspended|ruled out)\b", q)
    if not availability and not re.search(r"\b(?:team news|club news|latest news|bulletin)\b", q):
        return None
    events = verified(db, club, instant(context["as_of"]))
    text = f" {normal(question)} "
    subjects = {normal(event["subject"]) for event in events if f" {normal(event['subject'])} " in text}
    date = re.search(r"\b\d{4}-\d{2}-\d{2}\b", question)
    if date:
        selected = [event for event in events if event["published"].startswith(date[0])]
    else:
        selected = active_news(events, context)
    if subjects:
        selected = [event for event in selected if normal(event["subject"]) in subjects]
    elif not re.search(r"\b(?:team news|club news|latest news|bulletin)\b", q):
        selected = []
    if availability:
        selected = [event for event in selected if event["kind"] == "availability"]
    gap = "I have no verified club bulletin for that date." if date else "I have no current verified bulletin for that question."
    return [bulletin_fact(event, "en") for event in selected] or [dict(text=gap, refs=[])]


def snapshot(db,club,now,language="en"):
    at=instant(now)
    events=verified(db,club,at)
    if club not in PILOTS and not events:return None
    check=None
    if db.execute("select 1 from sqlite_master where name='news_checks'").fetchone():
        check=db.execute("select success,error from news_checks where club=?",(club,)).fetchone()
    latest={}
    for e in events:latest.setdefault((e["subject"].casefold(),e["kind"]),e)
    changed=[e for e in latest.values() if at-instant(e["verified_at"])<=timedelta(days=1)]
    changed.sort(key=lambda e:instant(e["verified_at"]),reverse=True)
    return dict(checked=check[0] if check else None,error=check[1] if check else None,
                changes=[bulletin_fact(e,language) for e in changed[:3]])
