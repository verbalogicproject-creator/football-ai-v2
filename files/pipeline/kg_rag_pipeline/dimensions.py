"""The α leg — declared dimensions that discriminate where lexical scoring cannot.

WHY THIS EXISTS, AND WHY IT IS NOT THE 15 DIMENSIONS ALREADY ON DISK
---------------------------------------------------------------------
`domains/compliance-eu-ai-act-53/dimensions.json` declares 15 dimensions
(`training_data_provenance`, `capability_disclosure_specificity`, …). They score **how well
a document discharges an Article 53 obligation** — an assessment task. Useful, and a
different job from this one.

What retrieval needs is a discriminator for the failure granularity *created*: after
splitting 12 articles into 168 provisions, `diagnose` reports **39 lexically near-identical
pairs**, and `q10` — *"how does Article 3 define general-purpose AI model?"* — is
unreachable at any rank because that phrase appears in most of the corpus while exactly one
node **defines** it. BM25 cannot prefer the definition over the mentions; the words are the
same. Only a signal carrying *what a node is* can.

So these dimensions describe a provision's **rhetorical role and structural identity** —
declared properties of the text, scored once at ingest, so query time stays $0, offline and
model-free. They are the architecturally correct alternative to a cross-encoder reranker,
which would put a model in the decision path.

PER-PROJECT, NOT UNIVERSAL
--------------------------
This schema is for regulatory corpora. A codebase, a product catalogue or a medical corpus
has different roles worth declaring. That is the point: dimensions are a **declaration**,
fitted per project, which is what makes them the client's IP rather than our library's
opinion (`docs/design-law.md`).

Every scorer is deterministic, stdlib, and returns [0, 1]. An unregistered dimension scores
a neutral 0.5 rather than raising, so a schema can be declared before every scorer exists.
"""

from __future__ import annotations

import re

from declared_core.dimensions import DimensionDef, DimensionSchema, register

# ── the declared schema ──────────────────────────────────────────────────────

COMPLIANCE_DIMENSIONS = DimensionSchema(
    dims=(
        DimensionDef(
            name="defines_queried_term",
            group="retrieval",
            description=(
                "This provision DEFINES a term the query asks about, rather than merely "
                "mentioning it. The single highest-value discriminator on a regulatory "
                "corpus: 'general-purpose AI model' appears in most nodes and is defined "
                "in exactly one."
            ),
            weight=1.5,
        ),
        DimensionDef(
            name="citation_match",
            group="retrieval",
            description=(
                "The query names a specific provision (Article 53(1)(b), Annex XI) and "
                "this node IS that provision. An exact structural match, not a lexical one."
            ),
            weight=1.5,
        ),
        DimensionDef(
            name="states_obligation",
            group="rhetorical",
            description="States a duty ('shall', 'must', 'is required to') — what an "
                        "obligations query is looking for.",
        ),
        DimensionDef(
            name="states_procedure",
            group="rhetorical",
            description="Describes a process with actors and timing (notify, report, "
                        "submit, within N weeks).",
        ),
        DimensionDef(
            name="states_criteria",
            group="rhetorical",
            description="Enumerates thresholds or criteria — numbers, FLOPs, parameters, "
                        "lettered lists of factors.",
        ),
        DimensionDef(
            name="states_exemption",
            group="rhetorical",
            description="Carves out an exception ('shall not apply', 'by way of "
                        "derogation', 'unless'). Easily confused with the obligation it "
                        "modifies, and lexically almost identical to it.",
        ),
    )
)

# ── query-intent cues, declared ──────────────────────────────────────────────
# Regex, never a model — the same discipline `declared_core.intent` holds to.

_ASKS_DEFINITION = re.compile(
    r"\b(what (is|are|does .{0,20}mean)|how does .{0,30}define|definition of|"
    r"defines?|meaning of|distinction between|difference between)\b", re.I)
_ASKS_OBLIGATION = re.compile(
    r"\b(obligation|require|must|shall|duty|responsib|comply|complian)\w*\b", re.I)
_ASKS_PROCEDURE = re.compile(
    r"\b(procedure|process|how (do|does|to)|notify|notification|report|submit|"
    r"when (must|shall|does)|deadline|timeline)\b", re.I)
_ASKS_CRITERIA = re.compile(
    r"\b(criteri|threshold|indicator|benchmark|how many|what (amount|level|number)|"
    r"flops|parameters)\w*\b", re.I)
_ASKS_EXEMPTION = re.compile(
    r"\b(exempt|exception|derogation|does .{0,20}apply|not apply|excluded|waive)\w*\b", re.I)

# "'term' means ..." — the EUR-Lex definition form, with the curly quotes it actually uses.
_DEFINITION_FORM = re.compile(r"[‘'\"]([^’'\"]{2,60})[’'\"]\s+means\b", re.I)
_CITATION = re.compile(r"(article|annex)\s*([0-9ivxl]+)\s*((?:\(\s*[0-9a-z]+\s*\))*)", re.I)

_OBLIGATION_FORM = re.compile(r"\b(shall|must|is required to|are required to)\b", re.I)
_PROCEDURE_FORM = re.compile(
    r"\b(notify|notification|report|submit|inform|within (two|three|\d+)\s+(weeks?|days?|months?)|"
    r"without (undue )?delay|procedure)\b", re.I)
_CRITERIA_FORM = re.compile(
    r"(10\^?\d+|\bflops?\b|\bparameters?\b|\bthresholds?\b|\bcriteri\w+\b|\bindicators?\b|"
    r"\bbenchmarks?\b)", re.I)
_EXEMPTION_FORM = re.compile(
    r"\b(shall not apply|by way of derogation|does not apply|except|unless|exempt\w*)\b", re.I)


def _text(item: dict) -> str:
    return str(item.get("_text") or item.get("text") or "")


def _norm(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


# ── the scorers ──────────────────────────────────────────────────────────────

def score_defines_queried_term(item: dict, query: str, ctx: dict) -> float:
    """1.0 when this node defines a term the query is asking about.

    Two conditions, both required: the query must be *asking for a definition*, and this
    node must *be* one whose defined term overlaps the query. Either alone is not enough —
    a definition node should not outrank an obligation when the question is about duties.
    """
    match = _DEFINITION_FORM.search(_text(item))
    if not match:
        return 0.0
    if not _ASKS_DEFINITION.search(query):
        return 0.3          # it is a definition, but that is not what was asked
    term = _norm(match.group(1))
    if not term:
        return 0.5
    overlap = len(term & _norm(query)) / len(term)
    return round(min(1.0, 0.5 + overlap), 4)


def score_citation_match(item: dict, query: str, ctx: dict) -> float:
    """1.0 when the query names a provision and this node is exactly it.

    Structural, not lexical: 'Article 53(1)(b)' and 'Article 53(1)(c)' differ by one
    ultra-common character to BM25, and completely to this.
    """
    wanted = [(m.group(2).lower(), m.group(3).replace(" ", ""))
              for m in _CITATION.finditer(query)]
    if not wanted:
        return 0.0
    mine = [(m.group(2).lower(), m.group(3).replace(" ", ""))
            for m in _CITATION.finditer(_text(item)[:200])]   # the node's own heading
    if not mine:
        return 0.0
    best = 0.0
    for wnum, wsub in wanted:
        for mnum, msub in mine:
            if wnum != mnum:
                continue
            if wsub and msub == wsub:
                best = max(best, 1.0)          # exact sub-clause
            elif wsub and msub.startswith(wsub):
                best = max(best, 0.85)         # this node is inside the asked-for clause
            elif not wsub:
                best = max(best, 0.7)          # right article, no sub-clause asked
            else:
                best = max(best, 0.4)          # right article, different sub-clause
    return round(best, 4)


def _role(pattern: re.Pattern[str], asks: re.Pattern[str]):
    """A rhetorical-role scorer: does this node play the role the query is asking for?"""

    def scorer(item: dict, query: str, ctx: dict) -> float:
        present = bool(pattern.search(_text(item)))
        if not present:
            return 0.0
        return 1.0 if asks.search(query) else 0.35

    return scorer


score_states_obligation = _role(_OBLIGATION_FORM, _ASKS_OBLIGATION)
score_states_procedure = _role(_PROCEDURE_FORM, _ASKS_PROCEDURE)
score_states_criteria = _role(_CRITERIA_FORM, _ASKS_CRITERIA)
score_states_exemption = _role(_EXEMPTION_FORM, _ASKS_EXEMPTION)


# The four rhetorical-role dimensions are declared but NOT in the default configuration.
# Measured: on their own they drop recall@1 from 0.6667 to 0.6000. The cause is that
# `states_obligation` fires on any provision containing "shall", which in a regulation is
# nearly all of them — a dimension true of most of the corpus carries almost no information
# and displaces signals that do. A declared dimension is only worth *using* if it
# separates. See docs/alpha-leg-2026-07-25.md.
DEFAULT_DIMENSIONS = DimensionSchema(
    dims=tuple(d for d in COMPLIANCE_DIMENSIONS.dims
               if d.name in ("citation_match", "defines_queried_term"))
)


def install(schema: DimensionSchema | None = None) -> DimensionSchema:
    """Register every scorer and return a schema, ready to pass to `hybrid_query`.

    Returns `DEFAULT_DIMENSIONS` — the two that measured usefully — unless a schema is
    given. Every scorer is registered regardless, so a caller may declare the full
    `COMPLIANCE_DIMENSIONS` (or any subset) and have it work.

    Honest status: even the default is **NOT_ESTABLISHED** at n=30. It is kept as a
    reasonable default because it points the right way and costs nothing, not because it is
    a demonstrated gain.

    Idempotent — `register` overwrites, so calling twice is harmless.
    """
    register("defines_queried_term", score_defines_queried_term)
    register("citation_match", score_citation_match)
    register("states_obligation", score_states_obligation)
    register("states_procedure", score_states_procedure)
    register("states_criteria", score_states_criteria)
    register("states_exemption", score_states_exemption)
    return schema or DEFAULT_DIMENSIONS
