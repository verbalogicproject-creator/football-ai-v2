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
            if "subject_entity" in claim:
                source = bundle_node(nodes, claim["subject_entity"], claim["root"], stable)
                target = bundle_node(nodes, claim["object_entity"], claim["root"], stable)
                if target is None:
                    target = ref
                    nodes[target] = claim["value"]
                relation = claim["predicate"].replace("_", " ")
                reverse = relation if claim["predicate"] == "rival_of" else "inverse · " + relation
                connect(source, target, relation, ref, reverse)
                if stable not in (source, target):
                    connect(stable, source, "club context", ref, "club")
                continue
            related = claim.get("related") or {}
            player = related.get("provider_player_id")
            other = related.get("provider_id") if isinstance(related, dict) else None
            if player:
                target = "provider-player:" + str(player)
            elif other and other != team["id"]:
                target = "provider-club:" + str(other)
            else:
                target = ref
            nodes.setdefault(target, claim["value"])
            connect(stable, target, claim["predicate"], ref, "source club")
    return base


def bundle_node(nodes, entity, root, club):
    if entity is None:
        return None
    if entity["id"] == root:
        return club
    identity = ("provider-club:" + str(entity["provider_id"]) if entity.get("provider_id")
                else "wiki-entity:" + entity["id"])
    nodes.setdefault(identity, entity["label"])
    return identity
