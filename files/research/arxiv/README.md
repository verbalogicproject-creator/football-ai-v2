# arXiv submission package — 4D Persona / Factored Persona State

**Author:** Eyal Nof

| File | Date | Status |
|---|---|---|
| `4d-persona-architecture.tex` | Jan 2026 | v1 — original. Keep for provenance. |
| `4d-persona-architecture-v2.tex` | Jan 2026 | v2 — de-escalated "Embodied RAG" → "Grounded Persona RAG"; added the note conceding "4D" is a metaphor. |
| **`4d-persona-architecture-v3.tex`** | **Aug 2026** | **Current.** Rewritten against measured reality. Submit this one. |

**Amended 2026-08-03** — v3 gained §2.5 *Structure-Aware Retrieval* (4 verified
citations) and the monotone-restrictive / monotone-expansive distinction, which
extends the integrity-boundary argument in §7: only mechanisms that can
*remove* evidence may participate in the grounding decision. 768 → 825 lines;
18 `\cite` / 18 `\bibitem`, all refs resolved. Rationale and the drop/integrate
register live in `~/projects/portfolio/topology-upgrade-2026-08-03.ngf.md`.

---

## What changed in v3, and why

v1 and v2 argued the architecture and illustrated it with one hand-written
before/after example pair. Their own Limitations section named the gap:
*"quantitative evaluation of persona quality is an open problem… future work
should develop metrics."*

The reference implementation was then audited, repaired, measured, and
hardened. v3 reports what was found. Three things changed materially:

**1. It has an evaluation section.** Fourteen measurements, on-device,
reproducible, most requiring no model at all. Plus an ablation holding the
model fixed and varying only whether retrieval ran — which is what separates
"the architecture works" from "the model is good".

**2. It retracts two claims.** Both are listed explicitly in Appendix D rather
than quietly dropped:

- *"Persona state cannot be manipulated because it is computed."* An
  unauthenticated write endpoint set the mood table, which fed every prompt.
  The architecture was right; the deployment defeated it.
- *"The observed abstention was produced by the ground-truth mechanism."* That
  module was not reachable from the served application. The observation was
  real; the attributed cause was not.

**3. The retraction became the paper's best contribution.** *A persona computed
from a data store is exactly as trustworthy as the write authorization on that
store.* That clause was missing from v1/v2 and is now §7 — with the partitioned
sensitive-store design that follows from it, and the confused-deputy trap that
sinks the naive version.

Also new: the **ceiling effect** result (§8.3). The same context-isolation
control measured 0.000 → 0.000 against a frontier model and 0.500 → 0.000
against a 1.9B local model. Measured only against the strong model, a working
defence looks like a no-op — and was initially recorded as one.

---

## Before submitting — checklist

- [ ] **Verify the seven original v3 citations.** Greshake 2023, Hines 2024
      (spotlighting), Zou 2024 (PoisonedRAG), Hardy 1988, Robertson & Zaragoza
      2009, Jeong 2024 (Adaptive-RAG), Asai 2023 (Self-RAG). They were added
      from knowledge, not from a fetched bibliography. Check IDs, venues, and
      author lists.
- [x] **Four structure-aware-retrieval citations — VERIFIED 2026-08-03**, each
      fetched from the primary source rather than recalled: Wang et al. 2024
      (`arXiv:2405.17602`, 9-author list confirmed, **preprint — no venue**);
      Wu & Luo 2026 (ACL Findings, pp. 34097–34108, read at full PDF including
      every results table); Zhao et al. 2026 (`arXiv:2602.19240`, ICLR 2026);
      Dantart & Kóvacs-Navarro 2026 (`arXiv:2601.10215`).
      ⚠️ **Two pairs share titles** — Wu & Luo vs Zhao et al. are both
      "TopoRAG"; Wang et al. vs Dantart are both "Topo-RAG". §2.5 cites by
      author and states this explicitly. Do not "tidy" that sentence away.
- [ ] **Compile.** `pdflatex` is not installed on this device, so v3 has never
      been through a LaTeX run. Structure is checked (labels/refs balanced,
      every `\cite` has a `\bibitem`) but that is not the same as compiling.
      ```bash
      pdflatex 4d-persona-architecture-v3.tex   # ×3, no bibtex needed —
      ```                                        # thebibliography is inline
- [ ] **Repository URL** — Appendix A and the abstract-adjacent claim of a
      reference implementation. The repo is now under git (7 commits, source
      data committed, `BOOTSTRAP.md` documents the rebuild) but has no public
      remote. Either publish it or drop the availability claim; do not submit
      with a placeholder.
- [ ] **Acknowledgments** — currently `[To be added]`.
- [ ] Re-read §9 Limitations. It names an *unfixed* defect (the emotional
      aspect defaults to `passionate` on empty data rather than propagating
      absence). That is deliberate and should stay — but know it is there
      before a reviewer finds it.

## Metadata

- **Title:** Factored Persona State: Computing Agent Identity from a System of
  Record, and the Integrity Boundary It Requires
- **Primary category:** cs.AI · **Secondary:** cs.CR, cs.CL
  — note cs.CR is new for v3 and is now arguably the better primary, since the
  integrity boundary and the ceiling-effect result are the novel parts.
- **Comments:** 14 pages, 5 tables, reference implementation, evaluation
  harnesses included

## What the paper claims, precisely

It does **not** claim computed personas are better than declared ones — that
remains unevaluated, and §9 says so. It claims:

1. Persona state can be factored and computed from an external store, and here
   is a working system that does it.
2. Doing so relocates the trust boundary to that store's write path, with a
   worked failure from the author's own system.
3. Defence evaluation against frontier models is subject to a ceiling effect,
   with a measured example.

Claims 2 and 3 came from auditing claims already made in writing. That is the
paper's actual method, and §11 says so.
