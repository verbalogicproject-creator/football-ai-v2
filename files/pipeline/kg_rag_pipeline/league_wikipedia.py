"""Resolve English Wikipedia club pages and extract evidence from pinned revisions."""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

WIKI = "https://en.wikipedia.org"
ATTRIBUTION = "Wikipedia contributors · CC BY-SA 4.0"
API_HEADERS = {
    "User-Agent": "Football-AI/0.3 (https://github.com/verbalogicproject-creator/Football-ai)",
    "Accept": "application/json",
}
CLUB_FIELDS = {
    "full name": ("identity", "full_name"),
    "nickname(s)": ("identity", "nickname"),
    "nickname": ("identity", "nickname"),
    "founded": ("identity", "founded"),
    "ground": ("identity", "stadium"),
    "stadium": ("identity", "stadium"),
    "capacity": ("identity", "capacity"),
    "manager": ("people", "manager"),
    "head coach": ("people", "head_coach"),
    "chairman": ("people", "chairperson"),
    "chairperson": ("people", "chairperson"),
    "president": ("people", "president"),
}
COMPETITION_SITES = {
    "PL": "premierleague.com",
    "PD": "laliga.com",
    "SA": "legaseriea.it",
    "DED": "eredivisie.nl",
}
SUBJECTIVE = re.compile(
    r"\b(?:greatest|biggest|fiercest|legendary|most (?:successful|heated|intense|famous|important)|"
    r"widely regarded|arguably|considered (?:one of|the)|believed|reportedly|disputed)\b",
    re.IGNORECASE,
)


def key(text):
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(
        re.findall(
            r"[^\W_]+", "".join(c for c in normalized if not unicodedata.combining(c))
        )
    )


def club_key(text):
    words = key(text)
    for designator in (
        "football club",
        "f c",
        "a f c",
        "a c",
        "c f",
        "fc",
        "afc",
        "cf",
    ):
        words = re.sub(rf"^(?:{designator})\s+|\s+(?:{designator})$", "", words)
    return words


def safe_url(value):
    if not isinstance(value, str) or not value:
        return None
    if value.startswith("//"):
        value = "https:" + value
    try:
        parts = urlsplit(value)
        if parts.scheme in ("https", "http") and parts.hostname and not parts.username:
            return value
    except ValueError:
        pass
    return None


def domain(value):
    url = safe_url(value)
    return urlsplit(url).hostname.removeprefix("www.") if url else ""


def official_url(url, domains):
    host = domain(url)
    return host and any(host == d or host.endswith("." + d) for d in domains if d)


def token(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:20]


class WikipediaError(ValueError):
    pass


class Wikipedia:
    def request(self, **params):
        query = urlencode(dict(format="json", formatversion=2, maxlag=5, **params))
        try:
            with urlopen(
                Request(f"{WIKI}/w/api.php?{query}", headers=API_HEADERS), timeout=10
            ) as response:
                payload = response.read(10_000_001)
            if len(payload) > 10_000_000:
                raise WikipediaError(
                    "Wikipedia returned a response beyond the size limit."
                )
            body = json.loads(payload)
            if not isinstance(body, dict) or "error" in body:
                raise WikipediaError(
                    "Wikipedia could not complete the request. Try again later."
                )
            return body
        except (OSError, json.JSONDecodeError) as exc:
            raise WikipediaError(
                "Could not read English Wikipedia. Try again later."
            ) from exc

    def pages(self, **selection):
        result = self.request(
            action="query",
            prop="pageprops|revisions",
            ppprop="wikibase_item|disambiguation|wikibase-shortdesc",
            rvprop="ids|timestamp",
            redirects=1,
            **selection,
        )
        pages = []
        for page in result.get("query", {}).get("pages", []):
            props = page.get("pageprops", {})
            qid = props.get("wikibase_item", "")
            if (
                page.get("ns") != 0
                or "disambiguation" in props
                or not re.fullmatch(r"Q[1-9]\d*", qid)
                or not page.get("revisions")
            ):
                continue
            revision = page["revisions"][0]
            pages.append(
                {
                    "title": page["title"],
                    "pageid": page["pageid"],
                    "qid": qid,
                    "revision": revision["revid"],
                    "timestamp": revision.get("timestamp"),
                    "description": props.get("wikibase-shortdesc", ""),
                    "url": f"{WIKI}/wiki/Special:PermanentLink/{revision['revid']}",
                }
            )
        return pages

    def search(self, name):
        result = self.request(
            action="query",
            list="search",
            srsearch=name,
            srnamespace=0,
            srlimit=5,
            srprop="",
        )
        ids = [
            str(entry["pageid"]) for entry in result.get("query", {}).get("search", [])
        ]
        return self.pages(pageids="|".join(ids)) if ids else []

    def pinned(self, page):
        data = self.request(
            action="parse", oldid=page["revision"], prop="text", disableeditsection=1
        )
        parsed = data.get("parse", {})
        if (
            parsed.get("pageid") != page["pageid"]
            or parsed.get("revid") != page["revision"]
        ):
            raise WikipediaError("Wikipedia returned a different page or revision.")
        if not isinstance(parsed.get("text"), str):
            raise WikipediaError("Wikipedia returned an unreadable article.")
        return parsed["text"]


@dataclass
class Element:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    def elements(self):
        for item in self.children:
            if isinstance(item, Element):
                yield item
                yield from item.elements()

    def classes(self):
        return self.attrs.get("class", "").split()

    def text(self):
        def contents(element):
            if (
                element.tag in {"style", "script", "sup"}
                or "mw-editsection" in element.classes()
            ):
                return ""
            if element.tag in {"br", "li"}:
                return (
                    " "
                    + "".join(
                        contents(child) if isinstance(child, Element) else child
                        for child in element.children
                    )
                    + " "
                )
            return "".join(
                contents(child) if isinstance(child, Element) else child
                for child in element.children
            )

        return " ".join(contents(self).split())


class ArticleHTML(HTMLParser):
    void = frozenset(
        {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }
    )

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = Element("root")
        self.stack = [self.root]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        element = Element(tag, {name: value or "" for name, value in attrs})
        self.stack[-1].children.append(element)
        if tag not in self.void:
            self.stack.append(element)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def infobox(root):
    for table in root.elements():
        if table.tag != "table" or "infobox" not in table.classes():
            continue
        rows = []
        for node in table.elements():
            if node.tag != "tr":
                continue
            label = next(
                (
                    child
                    for child in node.children
                    if isinstance(child, Element) and child.tag == "th"
                ),
                None,
            )
            value = next(
                (
                    child
                    for child in node.children
                    if isinstance(child, Element) and child.tag == "td"
                ),
                None,
            )
            if label and value and value.text():
                rows.append((label.text().casefold().rstrip(":"), value))
        labels = {label for label, _ in rows}
        if labels & {"ground", "stadium"} and labels & {
            "founded",
            "full name",
            "league",
        }:
            return rows
    return []


def links(node):
    return [
        child
        for child in node.elements()
        if child.tag == "a" and child.attrs.get("href")
    ]


def references(root):
    return {
        e.attrs["id"]: e
        for e in root.elements()
        if e.attrs.get("id", "").startswith("cite_note-")
    }


def cite(article, section, anchor, passage, node, notes, domains):
    urls = []
    for link in links(node):
        href = link.attrs["href"]
        cited = (
            notes.get(unquote(urlsplit(href).fragment))
            if href.startswith("#cite_note-")
            else None
        )
        if cited:
            urls.extend(safe_url(link.attrs["href"]) for link in links(cited))
        else:
            urls.append(safe_url(href))
    return {
        "title": article["title"],
        "qid": article["qid"],
        "revision": article["revision"],
        "section": section,
        "attribution": ATTRIBUTION,
        "passage": passage,
        "url": article["url"] + ("#" + quote(anchor) if anchor else ""),
        "official_refs": list(
            dict.fromkeys(url for url in urls if official_url(url, domains))
        ),
    }


def claim(club, kind, predicate, value, source, related=None):
    descriptions = {
        "full_name": "Full name",
        "nickname": "Nickname",
        "founded": "Founded",
        "stadium": "Home ground",
        "capacity": "Ground capacity",
        "manager": "Manager",
        "head_coach": "Head coach",
        "chairperson": "Chairperson",
        "president": "President",
    }
    statement = (
        f"{club['name']} · {descriptions[predicate]}: {value}"
        if predicate in descriptions
        else value
    )
    if predicate == "rival":
        statement = f"{club['name']} has a rivalry with {value}."
    return {
        "ref": f"wiki-{club['id']}-{source['revision']}-{token(predicate, value, source, related)}",
        "kind": kind,
        "predicate": predicate,
        "value": value,
        "text": statement,
        "source": source,
        "related": related,
    }


def exception(reason, proposal=None, *, candidates=()):
    candidates = list(candidates)
    return {
        "id": token(reason, proposal and proposal["ref"], candidates),
        "reason": reason,
        "proposal": proposal,
        "candidates": candidates,
    }


def title_for(link):
    href = link.attrs["href"]
    if href.startswith(("/wiki/", "./")):
        title = unquote(
            href.split("#", 1)[0].removeprefix("/wiki/").removeprefix("./")
        ).replace("_", " ")
        return title if ":" not in title else None
    return None


def club_index(roster):
    index = {}
    for club in roster:
        for alias in club["aliases"]:
            name = club_key(alias)
            if name:
                index.setdefault(name, {})[club["id"]] = club
    return index


def extract(article, root, rows, club, roster, competition):
    found, exceptions = [], []
    notes = references(root)
    domains = (domain(club["website"]), COMPETITION_SITES.get(competition, ""))
    index = club_index(roster)
    for label, value_node in rows:
        if label not in CLUB_FIELDS:
            continue
        kind, predicate = CLUB_FIELDS[label]
        value = value_node.text()
        if predicate == "founded":
            value = re.sub(r"^\s*\d{4}-\d\d-\d\d\s*", "", value)
            value = re.sub(
                r"\s*(?:;\s*\d+\s+years? ago(?:\s*\(\d{4}-\d\d-\d\d\))?|\(\d+\s+years? ago\))",
                "",
                value,
                flags=re.IGNORECASE,
            ).strip()
        if not value or len(value) > 180:
            continue
        source = cite(
            article,
            "Infobox",
            "",
            f"{label.capitalize()} {value_node.text()}"[:420],
            value_node,
            notes,
            domains,
        )
        target = next(
            (title_for(link) for link in links(value_node) if title_for(link)), None
        )
        found.append(
            claim(
                club,
                kind,
                predicate,
                value,
                source,
                {"title": target} if kind == "people" and target else None,
            )
        )

    headings = {}
    for node in root.elements():
        if re.fullmatch(r"h[2-6]", node.tag):
            level = int(node.tag[-1])
            headings = {k: v for k, v in headings.items() if k < level}
            anchor = node.attrs.get("id") or next(
                (e.attrs["id"] for e in node.elements() if e.attrs.get("id")), ""
            )
            headings[level] = (node.text(), anchor)
        if node.tag != "p" or len(node.text()) < 35:
            continue
        section = " / ".join(label for label, _ in headings.values()) or "Lead"
        anchor = next(reversed(headings.values()))[1] if headings else ""
        paragraph = node.text()
        for sentence in re.split(
            r"(?<!F\.C\.)(?<!C\.F\.)(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ0-9])", paragraph
        ):
            if len(sentence) > 420:
                continue
            # A paragraph-level bibliography may support a different sentence.
            citation_node = node if sentence == paragraph else Element("p")
            rivalry = re.search(
                r"\b(?:rivalr(?:y|ies)|(?:main|local|traditional|biggest|historic) rivals?)\b",
                sentence,
                re.IGNORECASE,
            )
            if rivalry:
                before = key(sentence[: rivalry.start()])
                aliases = {key(alias) for alias in club["aliases"]} | {"the club"}
                belongs_to_club = any(
                    before == alias or before.startswith(alias + " ")
                    for alias in aliases
                )
                related = (
                    rival_links(sentence, node, club, index) if belongs_to_club else []
                )
                source = cite(
                    article, section, anchor, sentence, citation_node, notes, domains
                )
                if not related:
                    proposal = claim(
                        club, "rivalry", "rivalry_passage", sentence, source
                    )
                    exceptions.append(
                        exception(
                            "Rival club could not be identified unambiguously.",
                            proposal,
                        )
                    )
                    continue
                for target, candidates in related:
                    qualified = SUBJECTIVE.search(sentence) or re.search(
                        r"\b(?:not|never|no rivalry|denied)\b", sentence, re.IGNORECASE
                    )
                    if len(candidates) != 1 or qualified:
                        proposal = claim(
                            club,
                            "rivalry",
                            "rivalry_passage",
                            sentence,
                            source,
                            {"title": target},
                        )
                        reason = (
                            "Subjective or qualified rivalry wording."
                            if qualified
                            else "Rival club is outside the roster or ambiguous."
                        )
                        exceptions.append(exception(reason, proposal))
                    else:
                        rival = candidates[0]
                        found.append(
                            claim(
                                club,
                                "rivalry",
                                "rival",
                                rival["name"],
                                source,
                                {"title": target, "provider_id": rival["id"]},
                            )
                        )
                continue

            dated = re.search(r"\b(?:18|19|20)\d{2}\b", sentence)
            appointment = re.match(
                r"^(?P<name>[^,]{3,70}?) (?:was|became) (?:appointed (?:as )?)?(?:the )?"
                r"(?:(?:club(?:'|’)s )(?:manager|head coach)|(?:manager|head coach) of the club)\b",
                sentence,
                re.IGNORECASE,
            )
            if appointment and dated:
                name = appointment["name"]
                person = next(
                    (
                        title_for(link)
                        for link in links(node)
                        if link.text() == name and title_for(link)
                    ),
                    None,
                )
                if (
                    person
                    and club_key(name) not in index
                    and not SUBJECTIVE.search(sentence)
                ):
                    source = cite(
                        article,
                        section,
                        anchor,
                        sentence,
                        citation_node,
                        notes,
                        domains,
                    )
                    found.append(
                        claim(
                            club,
                            "people",
                            "manager_appointment",
                            sentence,
                            source,
                            {"title": person, "name": name},
                        )
                    )
            achievement = re.search(
                r"\b(?:won|lifted|were promoted|was promoted|were relegated|was relegated|reached the final|were founded|was founded)\b",
                sentence,
                re.IGNORECASE,
            )
            subject = sentence[: achievement.start()].strip(" ,") if achievement else ""
            subject = re.sub(
                r"^(?:in|during) (?:the )?\d{4}(?:[–-]\d{2,4})?\s*,?\s*",
                "",
                subject,
                flags=re.IGNORECASE,
            )
            subject = re.sub(
                r"\s+(?:has|have|had|first|also|then)$",
                "",
                subject,
                flags=re.IGNORECASE,
            )
            mentions_club = club_key(subject) in index and set(
                index[club_key(subject)]
            ) == {club["id"]}
            if dated and achievement and (mentions_club or key(subject) == "the club"):
                source = cite(
                    article, section, anchor, sentence, citation_node, notes, domains
                )
                proposal = claim(club, "moment", "dated_event", sentence, source)
                if SUBJECTIVE.search(sentence):
                    exceptions.append(
                        exception(
                            "Subjective or qualified historical wording.", proposal
                        )
                    )
                else:
                    found.append(proposal)
    return list({entry["ref"]: entry for entry in found}.values()), list(
        {item["id"]: item for item in exceptions}.values()
    )


def rival_links(sentence, paragraph, club, index):
    results = {}
    for link in links(paragraph):
        name = link.text()
        target = title_for(link)
        if not name or not target:
            continue
        names = {club_key(name), club_key(target)} - {""}
        matches = {i: r for alias in names for i, r in index.get(alias, {}).items()}
        if club["id"] in matches:
            continue
        # A direct grammatical relationship keeps incidental club links out of this claim.
        name_pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
        if re.search(
            r"\brival(?:ry|ries|s?)\b[^.;:!?]{0,36}\b(?:with|include|includes|are|is)\s+(?:the\s+)?"
            + name_pattern,
            sentence,
            re.IGNORECASE,
        ) or re.search(
            name_pattern
            + r"\s+(?:are|is)\s+(?:an?\s+|the\s+)?(?:[\w-]+\s+){0,4}rivals?\b",
            sentence,
            re.IGNORECASE,
        ):
            results[target] = list(matches.values())
    return list(results.items())


def resolve(client, club, roster, competition, mapping=None, previous=None):
    aliases = {club_key(name) for name in club["aliases"]} - {""}
    index = club_index(roster)
    primary = club_key(club["name"])
    website = domain(club["website"])
    viable = {}
    matches = []
    inspected = set()

    def inspect(pages):
        for page in pages:
            if page["pageid"] in inspected:
                continue
            inspected.add(page["pageid"])
            if re.search(
                r"\b(?:women|women's|disambiguation|season of)\b",
                page.get("description", ""),
                re.IGNORECASE,
            ):
                continue
            root = ArticleHTML(client.pinned(page)).root
            rows = infobox(root)
            if not rows:
                continue
            full_names = {
                club_key(value.text()) for label, value in rows if label == "full name"
            }
            title = club_key(page["title"])
            viable[page["qid"]] = page
            website_match = any(
                official_url(link.attrs["href"], (website,))
                for label, node in rows
                if label == "website"
                for link in links(node)
            )
            unique_alias = bool(aliases & ({title} | full_names)) and all(
                set(index.get(alias, {})) == {club["id"]}
                for alias in aliases & ({title} | full_names)
            )
            if mapping:
                accepted = (
                    page["pageid"] == mapping["pageid"]
                    and page["qid"] == mapping["qid"]
                )
            else:
                accepted = (
                    (website_match and unique_alias)
                    or (unique_alias and (primary in full_names or title == primary))
                    or (unique_alias and title in aliases and full_names & aliases)
                )
            if accepted:
                matches.append((page, root, rows))

    if mapping:
        inspect(client.pages(pageids=str(mapping["pageid"])))
    else:
        titles = list(dict.fromkeys(club["aliases"] + [club["name"].rstrip(".")]))
        inspect(client.pages(titles="|".join(titles)))
        if not matches:
            inspect(client.search(club["name"]))
    if len(matches) == 1:
        page, root, rows = matches[0]
        if previous and previous["qid"] != page["qid"] and not mapping:
            return {
                "article": None,
                "claims": [],
                "exceptions": [
                    exception(
                        "Wikipedia club identity changed. Confirm the article.",
                        candidates=[page],
                    )
                ],
            }
        claims, exceptions = extract(page, root, rows, club, roster, competition)
        if claims:
            return {"article": page, "claims": claims, "exceptions": exceptions}
    return {
        "article": None,
        "claims": [],
        "exceptions": [
            exception(
                "Confirm the Wikipedia article for this club.",
                candidates=viable.values(),
            )
        ],
    }
