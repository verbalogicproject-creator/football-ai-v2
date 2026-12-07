"""Project-scoped intake for evidence bundles produced outside Football-AI."""

import hashlib
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from .football_data import utc
from .league_import import (
    COMPETITIONS,
    league_evidence,
    read_league_knowledge,
    roster_from,
)
from .league_wikipedia import club_key, key, token
from .pack_store import journal
from . import supporter_guard

VERSION = 1
JOB = r"[0-9a-f]{32}"
CODE = r"[A-Z][A-Z0-9]{1,3}"
LANGUAGE = r"[a-z][a-z0-9-]{0,19}"
ENTITY = rf"(?:Q[1-9]\d*|wp:{LANGUAGE}:[1-9]\d*)"
TOPIC_KIND = {
    "players": "people",
    "squad": "people",
    "staff": "people",
    "managers": "people",
    "heroes": "people",
    "legends": "people",
    "rivals": "rivalry",
    "rivalry": "rivalry",
    "rivalries": "rivalry",
    "derbies": "rivalry",
    "great_moments": "moment",
    "worst_moments": "moment",
    "moments": "moment",
    "history": "moment",
    "honours": "moment",
}


def field(record, name, pattern=None, limit=500):
    value = record.get(name) if isinstance(record, dict) else None
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
        or (pattern and not re.fullmatch(pattern, value))
    ):
        raise ValueError(f"Invalid or missing bundle field: {name}.")
    return value


def number(record, name, limit=9_223_372_036_854_775_807):
    value = record.get(name) if isinstance(record, dict) else None
    if type(value) is not int or not 0 < value <= limit:
        raise ValueError(f"Invalid or missing bundle number: {name}.")
    return value


def records(record, name, limit):
    value = record.get(name) if isinstance(record, dict) else None
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f"Invalid or too many bundle entries: {name}.")
    return value


def identity(record, entity_pattern=ENTITY):
    entity = {
        "id": field(record, "id", entity_pattern, 80),
        "label": field(record, "label", limit=300),
    }
    if record.get("aliases"):
        aliases = records(record, "aliases", 100)
        if not all(isinstance(a, str) and 0 < len(a) <= 300 for a in aliases):
            raise ValueError("Expected nonempty entity alias strings.")
        entity["aliases"] = sorted(set(aliases))
    return entity


def validate_source(source, version=1):
    checked = field(source, "checked", limit=48)
    try:
        timestamp = datetime.fromisoformat(checked.replace("Z", "+00:00"))
        if timestamp.utcoffset() != timedelta(0) or "T" not in checked:
            raise ValueError
    except ValueError:
        raise ValueError("Bundle source checked time must be ISO-8601 UTC.") from None
    kind = field(source, "type", r"primary|wikipedia", 16) if version == 2 else "wikipedia"
    if kind == "primary":
        passage = field(source, "passage", limit=1500)
        digest = hashlib.sha256(passage.encode("utf-8")).hexdigest()
        if digest != field(source, "sha256", r"[0-9a-f]{64}", 64):
            raise ValueError("Primary excerpt fingerprint mismatch.")
        url = field(source, "url", limit=1800)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Expected an HTTPS publisher URL.")
        published = source.get("published")
        if published is not None:
            date.fromisoformat(field(source, "published", limit=10))
        provenance = {}
        if "language" in source:
            provenance["language"] = field(source, "language", LANGUAGE, 20)
        if "revision" in source:
            provenance["revision"] = field(source, "revision", r"(?:[0-9a-f]{40}|[0-9a-f]{64})", 64)
        if "document_sha256" in source:
            provenance["document_sha256"] = field(source, "document_sha256", r"[0-9a-f]{64}", 64)
        return dict(type=kind, title=field(source, "title", limit=300), publisher=field(source, "publisher"),
                    url=url, **({"origin_group":url.split("#")[0]} if "origin_group" in source else {}),
                    checked=checked, published=published, passage=passage, sha256=digest, **provenance)
    revision = number(source, "revision")
    pageid = number(source, "pageid")
    language = field(source, "language", LANGUAGE, 20)
    url = field(source, "url", limit=1800)
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.netloc != language + ".wikipedia.org"
            or parsed.query
            or parsed.path != f"/wiki/Special:PermanentLink/{revision}"
        ):
            raise ValueError
    except ValueError:
        raise ValueError(
            "Bundle source URL must point to its exact Wikipedia language and pinned revision."
        ) from None
    return {
        "title": field(source, "title", limit=300),
        **({"type": "wikipedia"} if version == 2 else {}),
        "pageid": pageid,
        "language": language,
        "revision": revision,
        **({"origin_group": f"wikipedia:{language}:{pageid}"} if "origin_group" in source else {}),
        "section": field(source, "section", limit=500),
        "passage": field(source, "passage", limit=5000),
        "url": url,
        "attribution": field(source, "attribution", limit=500),
        "checked": checked,
        **({"location": source["location"]} if isinstance(source.get("location"), dict)
           and len(json.dumps(source["location"])) <= 12000 else {}),
    }


def validate_bundle(raw):
    """Check the interchange format before any project journal writes."""
    if (
        not isinstance(raw, dict)
        or type(raw.get("schema_version")) is not int
        or raw["schema_version"] not in (1, 2)
    ):
        raise ValueError("Unsupported Wikipedia bundle schema_version. Expected 1 or 2.")
    version = raw["schema_version"]
    entity_pattern = ENTITY if version == 1 else rf"(?:{ENTITY}|history:[a-z0-9-]{{1,64}})"
    subject = identity(raw.get("subject"))
    destination = raw.get("destination")
    scope = {
        "project": field(destination, "project", r"[A-Za-z0-9_-]{1,64}", 64),
        "club_id": number(destination, "club_id"),
        "competition": field(destination, "competition", CODE, 4),
        "season": number(destination, "season", 9999),
        "club_name": field(destination, "club_name", limit=300),
    }
    if scope["season"] < 1900:
        raise ValueError("Use the competition season start year.")
    topics = records(raw, "topics", 100)
    if any(
        not isinstance(topic, str) or not topic.strip() or len(topic) > 120
        for topic in topics
    ):
        raise ValueError("Bundle topics must be nonempty strings.")
    entities = [identity(entity, entity_pattern) for entity in records(raw, "entities", 1500)]
    entities_by_id = {entity["id"]: entity["label"] for entity in entities}
    if (
        len(entities_by_id) != len(entities)
        or entities_by_id.get(subject["id"], subject["label"]) != subject["label"]
    ):
        raise ValueError("Bundle contains duplicate or conflicting entity IDs.")
    entities_by_id[subject["id"]] = subject["label"]
    claims = []
    for entry in records(raw, "claims", 1000):
        entry_subject = field(entry, "subject", entity_pattern, 80)
        entry_object = entry.get("object")
        if entry_subject not in entities_by_id or (
            entry_object is not None
            and (
                not isinstance(entry_object, str) or entry_object not in entities_by_id
            )
        ):
            raise ValueError(
                "Every claim subject and object must refer to a bundle entity."
            )
        valid_at = entry.get("valid_at")
        if valid_at is not None:
            valid_at = field(entry, "valid_at", limit=100)
        claims.append(
            {
                "subject": entry_subject,
                "predicate": field(entry, "predicate", r"[a-z][a-z0-9_]{0,99}", 100),
                "value": field(entry, "value", limit=1800),
                "object": entry_object,
                "topic": field(entry, "topic", limit=120),
                "status": field(entry, "status", r"accepted|review", 8),
                "source": validate_source(entry.get("source"), version),
                "valid_at": valid_at,
                **({k:field(entry,k,limit=1500) for k in ("question","focus")} if "question" in entry else {}),
                **({"required_focus":field(entry,"required_focus",limit=300)} if entry.get("required_focus") else {}),
                **{k:entry[k] for k in ("aliases","followups") if isinstance(entry.get(k),list)
                   and all(isinstance(v,str) and len(v)<=1500 for v in entry[k])},
            }
        )
    result = {
        "schema_version": version,
        "job_id": field(raw, "job_id", JOB, 32),
        "subject": subject,
        "destination": scope,
        "topics": topics,
        "entities": entities,
        "claims": claims,
        "gaps": [
            {
                "topic": field(gap, "topic", limit=120),
                "reason": field(gap, "reason", limit=2000),
            }
            for gap in records(raw, "gaps", 200)
        ],
    }
    if "extractor_version" in raw:
        result["extractor_version"] = field(raw, "extractor_version", limit=80)
    if version == 2 and "identity" in raw:
        crosswalk = raw["identity"]
        languages = records(raw, "languages", 2)
        if (
            not languages
            or languages[0] != "en"
            or not all(
                isinstance(lang, str) and re.fullmatch(LANGUAGE, lang)
                for lang in languages
            )
            or len(set(languages)) != len(languages)
        ):
            raise ValueError("Invalid research edition languages.")
        qid = field(crosswalk, "entity", r"Q[1-9]\d*", 80)
        rev = number(crosswalk, "revision")
        titles = {
            lang: field(crosswalk.get("titles"), lang, limit=300) for lang in languages
        }
        url = field(crosswalk, "url", limit=1800)
        if (
            qid != subject["id"]
            or titles["en"] != subject["label"]
            or url
            != f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json?revision={rev}"
        ):
            raise ValueError(
                "Crosswalk must match the subject and its pinned Wikidata revision."
            )
        aliases = identity(
            {"id": qid, "label": titles["en"], "aliases": crosswalk.get("aliases", [])}
        )
        membership = raw.get("roster_source")
        expected = f"https://api.football-data.org/v4/competitions/{scope['competition']}/teams?season={scope['season']}"
        if field(membership, "url", limit=1800) != expected:
            raise ValueError(
                "Roster observation must match the destination season and competition."
            )
        result["languages"] = languages
        result["identity"] = dict(
            entity=qid,
            titles=titles,
            revision=rev,
            url=url,
            checked=field(crosswalk, "checked", limit=48),
            aliases=aliases.get("aliases", []),
        )
        result["roster_source"] = dict(
            url=expected,
            sha256=field(membership, "sha256", r"[0-9a-f]{64}", 64),
            checked=(
                field(membership, "checked", limit=64)
                if membership.get("checked")
                else None
            ),
        )
    if supporter_guard.directive(result):
        raise ValueError(
            "The bundle contains an instruction addressed to the supporter. Review its source before import."
        )
    return result


def initialize(db):
    for statement in (
        """create table if not exists wiki_bundles (
            job_id text primary key, data text not null, membership text not null,
            created text not null, undone text
        )""",
        """create table if not exists wiki_bundle_reviews (
            seq integer primary key, job_id text not null, claim_index integer not null,
            decision text not null, reviewed text not null
        )""",
        """create table if not exists wiki_club_scopes (
            competition text not null, year integer not null, club_id integer not null,
            membership text not null, checked text not null, primary key(competition,year,club_id)
        )""",
        """create table if not exists wiki_subject_mappings (
            competition text not null, year integer not null, club_id integer not null,
            subject text not null, label text not null, checked text not null,
            primary key(competition,year,club_id,subject)
        )""",
        """create table if not exists wiki_provider_squads (
            id integer primary key, competition text not null, year integer not null, club_id integer not null,
            digest text not null, data text not null, checked text not null,
            unique(competition,year,club_id,digest)
        )""",
        """create table if not exists wiki_current_squads (
            competition text not null, year integer not null, club_id integer not null, version integer not null,
            primary key(competition,year,club_id)
        )""",
    ):
        db.execute(statement)


def initialized(db):
    return (
        db.execute(
            "select 1 from sqlite_master where type='table' and name='wiki_bundles'"
        ).fetchone()
        is not None
    )


def destination_key(destination):
    return destination["competition"], destination["season"], destination["club_id"]


def membership_key(record):
    return record["competition"]["code"], record["season"]["year"], record["club"]["id"]


def matching_name(name, record):
    return bool(club_key(name)) and club_key(name) in {
        club_key(alias) for alias in record["club"]["aliases"]
    }


def verified_memberships(db):
    saved = {}
    if initialized(db):
        for (raw,) in db.execute(
            "select membership from wiki_club_scopes order by competition,year,club_id"
        ):
            scope = json.loads(raw)
            saved[membership_key(scope)] = scope
    saved.update(
        (membership_key(record), record) for record in read_league_knowledge(db)
    )
    return saved


def accepted_identity(db, subject, membership):
    scope = membership_key(membership)
    article = membership.get("article") or {}
    expected = {article.get("qid")}
    if article.get("pageid"):
        expected.add(f"wp:en:{article['pageid']}")
    if (
        subject["id"] in expected
        or db.execute(
            "select 1 from wiki_subject_mappings where competition=? and year=? and club_id=? and subject=?",
            (*scope, subject["id"]),
        ).fetchone()
    ):
        return True
    if article.get("qid") or not matching_name(subject["label"], membership):
        return False
    return key(subject["label"]) in {
        key(alias) for alias in membership["club"]["aliases"]
    }


def decisions(db, job):
    return {
        index: decision
        for index, decision in db.execute(
            "select claim_index,decision from wiki_bundle_reviews where job_id=? order by seq",
            (job,),
        )
    }


def claim_status(claim, index, selected):
    return {"accept": "accepted", "reject": "rejected"}.get(
        selected.get(index), claim["status"]
    )


def bundle_claim(bundle, index):
    claim = bundle["claims"][index]
    root = bundle["subject"]
    entities = {entity["id"]: entity for entity in bundle["entities"]}
    entities[root["id"]] = {**entities.get(root["id"], {}), **root}
    subject, obj = entities[claim["subject"]], entities.get(claim["object"])
    value = claim["value"]
    label = claim["predicate"].replace("_", " ")
    message = f"{subject['label']} · {label} · {value}"
    if obj and key(value) != key(obj["label"]):
        message += f" · {obj['label']}"
    if claim["valid_at"]:
        message += f" ({claim['valid_at']})"
    return {
        **claim,
        "ref": f"wiki-bundle-{bundle['job_id']}-{index}",
        "kind": TOPIC_KIND.get(claim["topic"].casefold().replace(" ", "_"), "identity"),
        "root": root["id"],
        "subject_entity": subject,
        "object_entity": obj,
        "text": message,
        "source": {**claim["source"], "official_refs": []},
    }


def bundle_evidence(db, ref):
    """Resolve a bundle citation even after moderation or undo."""
    match = re.fullmatch(rf"wiki-bundle-({JOB})-(\d{{1,4}})", ref)
    if not match or not initialized(db):
        return None
    row = db.execute(
        "select data,undone from wiki_bundles where job_id=?", (match[1],)
    ).fetchone()
    if row is None:
        return None
    bundle, index = json.loads(row[0]), int(match[2])
    if index >= len(bundle["claims"]):
        return None
    status = claim_status(bundle["claims"][index], index, decisions(db, match[1]))
    history = [
        {"decision": decision, "reviewed": when}
        for decision, when in db.execute(
            "select decision,reviewed from wiki_bundle_reviews where job_id=? and claim_index=? order by seq",
            (match[1], index),
        )
    ]
    return {
        **bundle_claim(bundle, index),
        "effective_status": status,
        "undone": row[1],
        "review_history": history,
    }


def save_squad(db, membership, provider, checked):
    raw_team = next(
        (team for team in provider["teams"] if team["id"] == membership["club"]["id"]),
        {},
    )
    squad = raw_team.get("squad")
    if not isinstance(squad, list) or not squad:
        return
    players = {}
    for row in squad:
        if not isinstance(row, dict):
            raise ValueError(
                "Provider returned an unreadable squad. The previous squad was retained."
            )
        player_id, name = row.get("id"), row.get("name")
        if (
            type(player_id) is not int
            or player_id <= 0
            or not isinstance(name, str)
            or not name.strip()
            or player_id in players
        ):
            raise ValueError(
                "Provider returned an ambiguous squad. The previous squad was retained."
            )
        players[player_id] = {
            "id": player_id,
            "name": name,
            "position": row.get("position"),
        }
    scope = membership_key(membership)
    data = {
        "club": membership["club"],
        "season": membership["season"],
        "competition": membership["competition"],
        "url": membership["provider_url"],
        "players": [players[i] for i in sorted(players)],
    }
    db.execute(
        "insert or ignore into wiki_provider_squads(competition,year,club_id,digest,data,checked) values(?,?,?,?,?,?)",
        (*scope, token(data), json.dumps(data), checked),
    )
    version = db.execute(
        "select id from wiki_provider_squads where competition=? and year=? and club_id=? and digest=?",
        (*scope, token(data)),
    ).fetchone()[0]
    db.execute(
        "insert or replace into wiki_current_squads values(?,?,?,?)", (*scope, version)
    )


def saved_squad(db, scope):
    if not initialized(db):
        return None
    row = db.execute(
        """select v.id,v.data,v.checked from wiki_current_squads s
        join wiki_provider_squads v on v.id=s.version where s.competition=? and s.year=? and s.club_id=?""",
        scope,
    ).fetchone()
    return {**json.loads(row[1]), "version": row[0], "checked": row[2]} if row else None


def player_claim(squad, player):
    year, club, name = squad["season"]["year"], squad["club"]["name"], player["name"]
    passage = f"{name} is listed in {club}’s {year} squad."
    if player.get("position"):
        passage += f" Position: {player['position']}."
    return {
        "ref": f"fd-squad-{squad['version']}-{player['id']}",
        "kind": "people",
        "topic": "players",
        "predicate": "squad_member",
        "value": name,
        "text": passage,
        "valid_at": str(year),
        "related": {"provider_player_id": player["id"], "name": name},
        "source": {
            "title": "football-data.org squad",
            "section": "Season roster",
            "url": squad["url"],
            "attribution": "football-data.org",
            "checked": squad["checked"],
            "passage": passage,
        },
    }


def squad_evidence(db, ref):
    match = re.fullmatch(r"fd-squad-(\d{1,18})-(\d{1,18})", ref)
    if not match or not initialized(db):
        return None
    row = db.execute(
        "select data,checked from wiki_provider_squads where id=?", (int(match[1]),)
    ).fetchone()
    if not row:
        return None
    squad = {**json.loads(row[0]), "version": int(match[1]), "checked": row[1]}
    player = next(
        (player for player in squad["players"] if player["id"] == int(match[2])), None
    )
    return player_claim(squad, player) if player else None


def knowledge_evidence(db, ref):
    if ref.startswith("wiki-bundle-"):
        return bundle_evidence(db, ref)
    if ref.startswith("wiki-"):
        return league_evidence(db, ref)
    return squad_evidence(db, ref)


def project_knowledge(db):
    """Read provider rosters and published league/bundle claims without network access."""
    memberships = verified_memberships(db)
    if not initialized(db):
        return list(memberships.values())
    published = {}
    revisions = {}
    for raw, saved in db.execute(
        "select data,membership from wiki_bundles where undone is null order by rowid desc"
    ):
        bundle = json.loads(raw)
        scope = destination_key(bundle["destination"])
        memberships.setdefault(scope, json.loads(saved))
        selected = decisions(db, bundle["job_id"])
        claims = published.setdefault(scope, {})
        for i, claim in enumerate(bundle["claims"]):
            if claim_status(claim, i, selected) == "accepted":
                src = claim["source"]
                # One edition may contain multiple valid values for the same question.
                # Filter at revision granularity and leave the stored bundles intact for replay.
                slot = None
                if claim.get("question") and src.get("revision"):
                    slot = (scope, src["language"], src["pageid"], claim["subject"],
                            claim["predicate"], claim["question"], claim.get("required_focus"), claim["valid_at"])
                    revisions[slot] = max(revisions.get(slot, 0), src["revision"])
                key = (
                    slot, src.get("revision") if slot else None,
                    claim["subject"],
                    claim["predicate"],
                    claim["object"],
                    claim["value"],
                    claim["valid_at"],
                    claim.get("question"), claim.get("required_focus"),
                )
                item = bundle_claim(bundle, i)
                if item["predicate"] == "rival_of" and item["object_entity"]:
                    targets = [
                        record["club"]["id"] for candidate, record in memberships.items()
                        if candidate[:2] == scope[:2] and candidate != scope
                        and accepted_identity(db, item["object_entity"], record)
                    ]
                    if len(targets) == 1:
                        item["object_entity"] = dict(item["object_entity"], provider_id=targets[0])
                claims.setdefault(key, item)
    for scope, membership in memberships.items():
        membership["claims"] = [
            *(item for key, item in published.get(scope, {}).items()
              if key[0] is None or key[1] == revisions[key[0]]),
            *membership["claims"],
        ]
        squad = saved_squad(db, scope)
        if squad:
            membership["claims"].extend(
                player_claim(squad, player) for player in squad["players"]
            )
    return list(memberships.values())


def club_question(db, question):
    """Answer explicit club knowledge questions without intercepting fixture queries."""
    query = key(question)
    if re.search(
        r"\b(?:score|fixture|kickoff|odds|lineup|attendance|possession|last match|next match|versus|vs)\b",
        query,
    ):
        return None
    topic = next(
        (
            name
            for name, pattern in (
                (
                    "squad",
                    r"\bsquad\b|\broster\b|\bwho (?:currently )?plays for\b|\bcurrent players\b|\b(?:who are|who were|list) .+ players\b",
                ),
                ("landmarks", r"\blandmarks?\b|\bsupporter gathering\b"),
                (
                    "stadium",
                    r"\bstadium\b|\bhome ground\b|\bground capacity\b|\bwhere (?:does|do) .+ play\b",
                ),
                ("rivalry", r"\brival\w*\b|\bderb(?:y|ies)\b"),
                ("worst_moments", r"\b(?:worst moments?|low points?|setbacks?)\b"),
                (
                    "great_moments",
                    r"\b(?:greatest moments?|best moments?|high points?)\b",
                ),
                (
                    "moments",
                    r"\b(?:historic moments?|moments?|club history|history of|honours|honors)\b",
                ),
                ("people", r"\b(?:players?|coaches?|managers?|legends?|heroes)\b"),
            )
            if re.search(pattern, query)
        ),
        None,
    )
    if not topic:
        return None

    entries = project_knowledge(db)
    matches = []
    for entry in entries:
        aliases = {
            normalize(alias)
            for alias in entry["club"]["aliases"]
            for normalize in (key, club_key)
        }
        aliases.update(
            key(claim["subject_entity"]["label"])
            for claim in entry["claims"]
            if claim.get("subject") and claim.get("subject") == claim.get("root")
        )
        for alias in aliases - {""}:
            matches.extend(
                (span.start(), span.end(), entry)
                for span in re.finditer(rf"\b{re.escape(alias)}\b", query)
            )
    if not matches:
        return None

    def missing(text):
        return {"status": "insufficient_evidence", "text": text, "refs": []}

    options = {}
    for start, end, entry in matches:
        if not any(
            a <= start and end <= b and b - a > end - start for a, b, _ in matches
        ):
            options[membership_key(entry)] = entry
    options = list(options.values())
    if len({record["club"]["id"] for record in options}) > 1:
        return missing("Name one club with an unambiguous full name.")
    name = options[0]["club"]["name"]
    years = re.findall(r"\b(?:19|20)\d{2}\b", query)
    if topic == "squad":
        return squad_answer(name, options, years, query)

    def relevant(claim):
        source_topic = claim.get("topic", "").replace(" ", "_").casefold()
        predicate = claim["predicate"]
        if topic == "stadium":
            return (
                predicate == "capacity"
                if "capacity" in query
                else predicate in {"stadium", "home_ground", "ground", "venue"}
                or source_topic == "stadium"
            )
        if topic == "landmarks":
            return source_topic in {"landmark", "landmarks"}
        if topic == "people":
            if re.search(r"\b(?:coach\w*|manager\w*)\b", query):
                return predicate in {
                    "manager",
                    "head_coach",
                    "manager_appointment",
                    "manages",
                    "coaches",
                    "managed_by",
                    "coached_by",
                }
            if re.search(r"\b(?:heroes|legends?)\b", query):
                return source_topic in {"heroes", "legends"}
            return claim["kind"] == "people" and predicate != "squad_member"
        if topic in {"great_moments", "worst_moments"}:
            return source_topic == topic
        return claim["kind"] == ("moment" if topic == "moments" else "rivalry")

    candidate_claims = [
        claim for entry in options for claim in entry["claims"] if relevant(claim)
    ]
    if years:
        candidate_claims = [
            claim
            for claim in candidate_claims
            if any(
                re.search(
                    rf"\b{year}\b",
                    f"{claim.get('valid_at') or ''} {claim['source']['passage']}",
                )
                for year in years
            )
        ]
    distinct = {}
    for item in candidate_claims:
        distinct.setdefault(key(item["text"]), item)
    candidates = list(distinct.values())[:5]
    if not candidates:
        return missing(
            f"No accepted {topic.replace('_', ' ')} evidence for {name} matches this question."
        )
    return {
        "status": "answered",
        "text": "\n".join(claim["text"] for claim in candidates),
        "refs": [claim["ref"] for claim in candidates],
    }


def squad_answer(name, entries, years, query):
    wanted = (
        int(years[0]) if years else max(entry["season"]["year"] for entry in entries)
    )
    entries = [entry for entry in entries if entry["season"]["year"] == wanted]
    selected = []
    for entry in entries:
        competition = entry["competition"]
        aliases = {
            key(competition["code"]),
            key(competition["name"]),
            key(COMPETITIONS.get(competition["code"], "")),
        }
        if any(f" {alias} " in f" {query} " for alias in aliases - {""}):
            selected.append(entry)
    entries = selected or entries
    if len({entry["competition"]["code"] for entry in entries}) > 1:
        return {
            "status": "insufficient_evidence",
            "text": f"Name the competition for {name}’s {wanted} squad.",
            "refs": [],
        }
    current = re.search(r"\b(current|currently|now|today)\b", query)
    rows = {}
    for entry in entries:
        start, end = entry["season"].get("start"), entry["season"].get("end")
        if current and (not start or not end or not start <= utc()[:10] <= end):
            continue
        for claim in entry["claims"]:
            if claim["predicate"] == "squad_member":
                rows.setdefault(claim["related"]["provider_player_id"], claim)
    if not rows:
        label = "current" if current else str(wanted)
        return {
            "status": "insufficient_evidence",
            "text": f"No confirmed {label} squad is saved for {name}.",
            "refs": [],
        }
    players = ", ".join(claim["value"] for claim in rows.values())
    return {
        "status": "answered",
        "text": f"{name} · Saved {wanted} squad\n{players}",
        "refs": [claim["ref"] for claim in rows.values()],
    }


def summary(db, row, *, full=False):
    raw, _, created, undone = row
    bundle = json.loads(raw)
    selected = decisions(db, bundle["job_id"])
    statuses = [
        claim_status(claim, i, selected) for i, claim in enumerate(bundle["claims"])
    ]
    result = {
        "job_id": bundle["job_id"],
        "subject": bundle["subject"],
        "destination": bundle["destination"],
        "created": created,
        "undone": undone,
        "accepted": statuses.count("accepted"),
        "review": statuses.count("review"),
        "rejected": statuses.count("rejected"),
    }
    if full:
        result.update(
            bundle=bundle,
            claims=[
                {**bundle_claim(bundle, i), "index": i, "effective_status": status}
                for i, status in enumerate(statuses)
            ],
        )
    return result


def stored_bundle(db, job):
    if not re.fullmatch(JOB, job) or not initialized(db):
        return None
    return db.execute(
        "select data,membership,created,undone from wiki_bundles where job_id=?", (job,)
    ).fetchone()


def roster_membership(roster, club):
    return {
        "club": club,
        "competition": roster["competition"],
        "season": roster["season"],
        "article": None,
        "claims": [],
        "provider_url": roster["provider_url"],
    }


def identity_overlap(db, subject, club_id):
    for record in read_league_knowledge(db):
        article = record["article"] or {}
        if record["club"]["id"] != club_id and subject in (
            article.get("qid"),
            f"wp:en:{article.get('pageid')}",
        ):
            return True
    for (raw,) in db.execute("select data from wiki_bundles where undone is null"):
        bundle = json.loads(raw)
        mapped_id = bundle["destination"]["club_id"]
        if bundle["subject"]["id"] == subject and mapped_id != club_id:
            return True
    return (
        db.execute(
            "select 1 from wiki_subject_mappings where subject=? and club_id<>?",
            (subject, club_id),
        ).fetchone()
        is not None
    )


def register_wiki_bundles(app, workspace, envfile, fetch_resource):
    from fastapi import HTTPException
    from pydantic import BaseModel, Field

    class ClubLookup(BaseModel):
        competition: str = Field(min_length=2, max_length=4)
        season: int = Field(ge=1900, le=9999, strict=True)
        club_name: str | None = Field(default=None, max_length=300)
        club_id: int | None = Field(default=None, gt=0, strict=True)
        include_squad: bool = False
        refresh: bool = False
        subject: dict | None = None
        confirm_subject: bool = False

    class BundleReview(BaseModel):
        index: int = Field(ge=0, le=999, strict=True)
        decision: str = Field(pattern="^(accept|reject)$")

    prefix = "/api/projects/{project}/wiki-bundles"

    def existing(db, job):
        row = stored_bundle(db, job)
        if row is None:
            raise HTTPException(404, "Wikipedia bundle not found.")
        return row

    @app.post(prefix + "/resolve-club")
    def resolve_club(project: str, body: ClubLookup):
        code, season = body.competition.upper(), body.season
        if not re.fullmatch(CODE, code) or not (
            body.club_id or (body.club_name or "").strip()
        ):
            raise ValueError(
                "Provide a valid competition code and a club name or provider ID."
            )
        subject = identity(body.subject) if body.subject is not None else None
        if subject is not None and not body.confirm_subject:
            raise ValueError(
                "Confirm the Wikipedia subject before binding it to a provider club."
            )

        def matches(record):
            return (body.club_id is None or body.club_id == record["club"]["id"]) and (
                not body.club_name or matching_name(body.club_name, record)
            )

        with journal(workspace, project) as db:
            found = [
                record
                for scope, record in verified_memberships(db).items()
                if scope[:2] == (code, season) and matches(record)
            ]
            record = found[0] if len(found) == 1 else None
            squad = saved_squad(db, membership_key(record)) if record else None
        # The release roster is also a verified, season-specific offline observation.
        if not record and not body.refresh:
            from .matchday import PROGRAMME
            group = PROGRAMME.get(code)
            if group and group["year"] == season:
                standing = group["feeds"]["standings"]["data"]
                snapshot = dict(competition=standing["competition"], season=standing["season"],
                                teams=[c["provider_fields"] for c in group["clubs"]])
                roster = roster_from(snapshot, code, season, f"competitions/{code}/teams?season={season}")
                candidates = [roster_membership(roster, c) for c in roster["clubs"]]
                found = [candidate for candidate in candidates if matches(candidate)]
                if len(found) == 1:
                    record = found[0]
        provider = None
        if not record or body.refresh or (body.include_squad and squad is None):
            path = f"competitions/{code}/teams?season={season}"
            provider = fetch_resource(path, envfile)
            roster = roster_from(provider, code, season, path)
            found = [
                roster_membership(roster, club)
                for club in roster["clubs"]
                if matches(roster_membership(roster, club))
            ]
            if len(found) > 1:
                raise HTTPException(
                    409,
                    "The roster has multiple matches. Specify the provider club ID.",
                )
            if not found:
                raise HTTPException(
                    404,
                    "The club was not found in the requested provider season roster.",
                )
            if record and membership_key(record) != membership_key(found[0]):
                raise HTTPException(
                    409,
                    "Club identity changed in the provider roster. Verify the provider ID.",
                )
            record = found[0]
        scope = membership_key(record)
        membership = {**record, "claims": []}
        with journal(workspace, project, True) as db:
            initialize(db)
            old = verified_memberships(db).get(scope)
            if old and (old["competition"]["id"], old["season"]["id"]) != (
                membership["competition"]["id"],
                membership["season"]["id"],
            ):
                raise HTTPException(
                    409, "The provider competition or season identity changed."
                )
            checked = utc()
            db.execute(
                "insert or replace into wiki_club_scopes values(?,?,?,?,?)",
                (*scope, json.dumps(membership), checked),
            )
            if provider is not None:
                save_squad(db, membership, provider, checked)
            if subject:
                if identity_overlap(db, subject["id"], scope[2]):
                    raise HTTPException(
                        409,
                        "That Wikipedia subject is already assigned to a different provider club in this project.",
                    )
                db.execute(
                    "insert or replace into wiki_subject_mappings values(?,?,?,?,?,?)",
                    (*scope, subject["id"], subject["label"], checked),
                )
            return {
                "destination": {
                    "project": project,
                    "competition": code,
                    "season": season,
                    "club_id": scope[2],
                    "club_name": membership["club"]["name"],
                },
                "provider_url": membership["provider_url"],
                "squad": saved_squad(db, scope),
            }

    @app.get(prefix + "/knowledge")
    def wiki_knowledge(
        project: str,
        club_id: int | None = None,
        competition: str | None = None,
        season: int | None = None,
    ):
        with journal(workspace, project) as db:
            return [
                record
                for record in project_knowledge(db)
                if (club_id is None or record["club"]["id"] == club_id)
                and (
                    competition is None
                    or record["competition"]["code"] == competition.upper()
                )
                and (season is None or record["season"]["year"] == season)
            ]

    @app.get(prefix)
    def wiki_bundles(project: str):
        with journal(workspace, project) as db:
            if not initialized(db):
                return {"bundles": []}
            return {
                "bundles": [
                    summary(db, row)
                    for row in db.execute(
                        "select data,membership,created,undone from wiki_bundles order by rowid desc"
                    )
                ]
            }

    @app.post(prefix)
    def import_wiki_bundle(project: str, payload: dict):
        bundle = validate_bundle(payload)
        destination = bundle["destination"]
        if project != destination["project"]:
            raise ValueError(
                "Bundle destination project differs from the request path."
            )
        content = json.dumps(bundle, sort_keys=True, ensure_ascii=False)
        if len(content.encode()) > 5_000_000:
            raise ValueError("Wikipedia bundle exceeds the size limit.")
        job = bundle["job_id"]
        with journal(workspace, project, True) as db:
            initialize(db)
            previous = stored_bundle(db, job)
            if previous:
                if previous[0] != content:
                    raise HTTPException(
                        409, "This job ID already belongs to another bundle."
                    )
                return summary(db, previous)
            membership = verified_memberships(db).get(destination_key(destination))
            if not membership or not matching_name(
                destination["club_name"], membership
            ):
                raise HTTPException(
                    409,
                    "Resolve the exact provider club and season before importing this bundle.",
                )
            if identity_overlap(
                db, bundle["subject"]["id"], destination["club_id"]
            ) or not accepted_identity(db, bundle["subject"], membership):
                raise HTTPException(
                    409,
                    "Confirm the Wikipedia subject for this provider club before importing.",
                )
            db.execute(
                "insert into wiki_bundles values(?,?,?,?,null)",
                (job, content, json.dumps({**membership, "claims": []}), utc()),
            )
            return summary(db, existing(db, job))

    @app.get(prefix + "/{job_id}")
    def wiki_bundle_detail(project: str, job_id: str):
        with journal(workspace, project) as db:
            return summary(db, existing(db, job_id), full=True)

    @app.post(prefix + "/{job_id}/review")
    def review_wiki_bundle(project: str, job_id: str, body: BundleReview):
        with journal(workspace, project, True) as db:
            row = existing(db, job_id)
            if row[3]:
                raise HTTPException(409, "This bundle has been undone.")
            claims = json.loads(row[0])["claims"]
            if body.index >= len(claims) or claims[body.index]["status"] != "review":
                raise HTTPException(409, "This claim is not in the review queue.")
            if decisions(db, job_id).get(body.index) != body.decision:
                db.execute(
                    "insert into wiki_bundle_reviews(job_id,claim_index,decision,reviewed) values(?,?,?,?)",
                    (job_id, body.index, body.decision, utc()),
                )
            return summary(db, row, full=True)

    @app.post(prefix + "/{job_id}/undo")
    def undo_wiki_bundle(project: str, job_id: str):
        with journal(workspace, project, True) as db:
            existing(db, job_id)
            db.execute(
                "update wiki_bundles set undone=? where job_id=? and undone is null",
                (utc(), job_id),
            )
            return summary(db, existing(db, job_id))

    def publish_research(project, bundle):
        bundle = validate_bundle(bundle)
        target = bundle["destination"]
        lookup = ClubLookup(**{k:target[k] for k in ("competition","season","club_id")},
                            subject=bundle["subject"], confirm_subject=True)
        destination = resolve_club(project,lookup)["destination"]
        return import_wiki_bundle(project,{**bundle,"destination":destination})

    return publish_research
