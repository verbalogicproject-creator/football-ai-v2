# EU AI Act fixture — provenance

Measured artifacts, not synthetic ones.

- `nodes.json` — 12 entities as ingested for Sprint 0 (2026-07-02) from the
  official EUR-Lex text: Articles 3/28/51-56/73 plus Annexes XI/XII/XIII. Whitespace
  collapsed and truncated to 6000 chars per entity; otherwise verbatim.
- `edges.json` — the 19 regulatory cross-reference edges declared by hand in
  Sprint 0's `add-edges.py`. These are DECLARED data, not extracted: each one is a
  reading of the regulation, which is why they cost nothing to re-derive and can be
  audited by a lawyer rather than a model.
- `queries.json` — the 30-query EN holdout authored for Sprint 0.
- `gold.json` — retrieval-level gold, AUTHORED 2026-07-25 (see the `_declaration`
  block in the source file). Sprint 0 measured faithfulness only, so no retrieval gold
  existed; this was written before any retrieval was run and cannot have been fitted
  to a result. It is a declaration and carries a declaration's risk.
