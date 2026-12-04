"""Attach evidence-bearing club relationships to the pack's fixture graph."""

from .fan import LIBRARY, canonical


def enrich_graph(base, knowledge):
    nodes, edges = base["nodes"], base["edges"]

    def connect(left, right, relation, ref, reverse):
        for source, target, label in ((left, right, relation), (right, left, reverse)):
            edges.append(dict(source=source, target=target, relation=label, ref=ref, field=""))

    def club(name):
        normalized = canonical(name)
        # Prefer the same node used by this project's fixtures.
        key = next((k for k in nodes if k.startswith("club:") and canonical(nodes[k]) == normalized), "club:" + normalized)
        nodes.setdefault(key, normalized)
        return key

    for r in LIBRARY["rivals"]:
        a,b = r["teams"]
        connect(club(a), club(b), r["name"], f"derby-{r['id']}", r["name"])
    for kind, key, relation in [("legends", "name", "club legend"), ("moments", "title", "club moment")]:
        for row in LIBRARY[kind]:
            ref = f"{kind}-{row['id']}"
            nodes[ref] = row[key]
            connect(club(row["club"]), ref, relation, ref, "club")
    for membership in knowledge:
        team = membership["club"]
        stable = "provider-club:" + str(team["id"])
        # Provider IDs take precedence over names across competitions.
        nodes[stable] = team["name"]
        for claim in membership["claims"]:
            ref = claim["ref"]
            related = claim.get("related") or {}
            other = related.get("provider_id") if isinstance(related, dict) else None
            target = "provider-club:" + str(other) if other and other != team["id"] else ref
            nodes.setdefault(target, claim["value"])
            connect(stable, target, claim["predicate"], ref, "source club")
    return base
