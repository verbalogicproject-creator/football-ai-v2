"""L2 — the declared-edge layer, and the gate that refuses a corpus without one.

Graph structure is where the measured retrieval win comes from, and in this architecture
that structure is **declared, not extracted**. That is the whole cost argument: the market
pays 10-40x indexing cost to *discover* a graph with a model; a declared edge is a
decision a human already made, written down once, costing nothing to re-derive and
trivially auditable.

The corollary is unforgiving and is enforced here: **a corpus with no declared edges has
no graph signal at all.** The `gamma * graph_boost` term is identically zero, and the
pipeline silently becomes plain BM25 while still calling itself a knowledge-graph RAG.
That silent degradation is exactly the kind of thing this fleet refuses to do, so
`declare()` raises `NoDeclaredEdges` rather than return a corpus that cannot deliver what
its name promises.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

# Edge endpoints that do not resolve to a node are the single most common corpus defect:
# a typo'd id produces an edge that exists in the file, contributes nothing to retrieval,
# and never announces itself. The integrity gate makes it loud.


class NoDeclaredEdges(ValueError):
    """Raised when a corpus declares no usable edges.

    Not a warning. Without edges the graph term is identically zero, so the pipeline would
    be BM25 wearing a knowledge-graph label — and would still emit receipts implying a
    graph contributed. Refusing is the honest behaviour.
    """


class DanglingEdge(ValueError):
    """Raised when an edge names an endpoint that is not a declared node."""


class SelfLoop(ValueError):
    """Raised when an edge connects a node to itself.

    Not pedantry. Degree feeds the graph term, and a self-loop adds two to a node's degree
    while asserting nothing — so it is an unearned relevance boost that no reviewer of the
    edge file would notice.
    """


@dataclass(frozen=True)
class EdgeDeclaration:
    """One typed, directed, hand-declared relation between two corpus nodes.

    ``confidence`` follows kg_toolkit's vocabulary (higher wins on merge) and
    ``declared_by`` records provenance — who or what asserted this edge. Both are carried
    into the receipt so an auditor can ask "on whose authority does this edge exist?" and
    get an answer.
    """

    source: str
    target: str
    relation: str
    confidence: float = 1.0
    declared_by: str = "human"

    def as_dict(self) -> dict[str, object]:
        # Float-free: journal payloads refuse raw floats, because cross-language canonical
        # hashing is not byte-identical for them.
        return {
            "source": self.source,
            "target": self.target,
            "relation": self.relation,
            "confidence": f"{self.confidence:.6f}",
            "declared_by": self.declared_by,
        }


@dataclass(frozen=True)
class DeclaredCorpus:
    """Nodes plus their declared edges, verified to be internally consistent."""

    nodes: Mapping[str, str]                       # node_id -> text
    edges: tuple[EdgeDeclaration, ...]
    degree: Mapping[str, int] = field(default_factory=dict)
    name: str = "corpus"

    @property
    def node_ids(self) -> tuple[str, ...]:
        return tuple(self.nodes)

    def neighbours(self, node_id: str) -> tuple[str, ...]:
        """Nodes one declared hop away, in either direction."""
        out = [e.target for e in self.edges if e.source == node_id]
        out += [e.source for e in self.edges if e.target == node_id]
        return tuple(dict.fromkeys(out))

    def summary(self) -> dict[str, object]:
        relations = sorted({e.relation for e in self.edges})
        return {
            "name": self.name,
            "nodes": len(self.nodes),
            "edges": len(self.edges),
            "relations": relations,
            "max_degree": max(self.degree.values()) if self.degree else 0,
            "isolated_nodes": sum(1 for n in self.nodes if self.degree.get(n, 0) == 0),
        }


def _coerce(edge: EdgeDeclaration | Sequence | Mapping) -> EdgeDeclaration:
    """Accept the three shapes an edge declaration realistically arrives in."""
    if isinstance(edge, EdgeDeclaration):
        return edge
    if isinstance(edge, Mapping):
        return EdgeDeclaration(
            source=edge["source"],
            target=edge["target"],
            relation=edge.get("relation", "relates_to"),
            confidence=float(edge.get("confidence", 1.0)),
            declared_by=edge.get("declared_by", "human"),
        )
    src, tgt, *rest = edge
    return EdgeDeclaration(src, tgt, rest[0] if rest else "relates_to")


def declare(
    nodes: Mapping[str, str],
    edges: Iterable[EdgeDeclaration | Sequence | Mapping],
    *,
    name: str = "corpus",
    strict: bool = True,
) -> DeclaredCorpus:
    """Build a declared corpus and refuse it if the declaration does not hold up.

    ``strict=True`` (the default) raises on a dangling endpoint. ``strict=False`` drops
    such edges instead — useful while a corpus is being authored, never in a pipeline
    that emits receipts, because a dropped edge is a silent capability loss.

    Raises:
        NoDeclaredEdges: no usable edges survive. The graph term would be zero.
        DanglingEdge: an edge names an endpoint that is not a declared node (strict only).
    """
    if not nodes:
        raise ValueError("a corpus must declare at least one node")

    declared = [_coerce(e) for e in edges]
    kept: list[EdgeDeclaration] = []
    dangling: list[EdgeDeclaration] = []
    self_loops: list[EdgeDeclaration] = []
    seen: set[tuple[str, str, str]] = set()
    for e in declared:
        if e.source == e.target:
            # A node is not related to itself. Left in, a self-loop adds two to that
            # node's degree for a relation carrying no information — and degree feeds the
            # graph term, so it is a free relevance boost for whoever declares one.
            self_loops.append(e)
            continue
        if e.source not in nodes or e.target not in nodes:
            dangling.append(e)
            continue
        # The same relation declared twice must not count twice. Duplicates arrive
        # routinely from merged or regenerated edge files, and each copy silently
        # multiplies both endpoint degrees and the mass the graph term propagates.
        key = (e.source, e.target, e.relation)
        if key in seen:
            continue
        seen.add(key)
        kept.append(e)

    if self_loops and strict:
        shown = ", ".join(f"{e.source}->{e.target}" for e in self_loops[:5])
        raise SelfLoop(
            f"{len(self_loops)} self-loop(s) declared: {shown}. A node cannot be related to "
            "itself; each one silently doubles that node's degree and buys it an unearned "
            "graph boost. Remove them, or pass strict=False to drop them."
        )

    if dangling and strict:
        shown = ", ".join(f"{e.source}->{e.target}" for e in dangling[:5])
        raise DanglingEdge(
            f"{len(dangling)} edge(s) name an endpoint that is not a declared node: {shown}"
            f"{' …' if len(dangling) > 5 else ''}. A dangling edge contributes nothing to "
            "retrieval and never announces itself — fix the ids, or pass strict=False to "
            "drop them deliberately."
        )

    if not kept:
        raise NoDeclaredEdges(
            f"corpus {name!r} declares {len(nodes)} node(s) and no usable edges. The graph "
            "term is identically zero without them, so this would be BM25 presented as "
            "knowledge-graph RAG. Declare edges, or use a plain retrieval engine."
        )

    degree: dict[str, int] = {n: 0 for n in nodes}
    for e in kept:
        degree[e.source] += 1
        degree[e.target] += 1

    return DeclaredCorpus(nodes=dict(nodes), edges=tuple(kept), degree=degree, name=name)
