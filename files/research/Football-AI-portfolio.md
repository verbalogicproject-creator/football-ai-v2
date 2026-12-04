# Football-AI — 26 personas, one anti-gaslighting architecture

> Source-of-truth portfolio document.
> Repository: `/storage/emulated/0/Download/claude-projects/Football-AI-main/`
> Status as of 2026-06-29. **Purpose block + drift notice added 2026-08-03.**
> **Purpose class:** `proof-vessel`
> Document type: Portfolio doc (external source-of-truth, hiring lens)
> Status labels: IMPLEMENTED · PARTIAL · DESIGNED · DRIFT · LOCKED-DECISION

---

## ⚠️ Purpose class — read before evaluating anything below

**Football is the test fixture, not the product.** This repository exists to
prove that persona state can be a function of external verified data rather
than of user assertion — *lying is not in the action space*. Football was
chosen because it supplies unlimited structured, adversarially-checkable data,
which makes the defence **measurable**.

**Judge it by:** does retrieval know when it found nothing · does absence
propagate as absence · is a named entity absent from the corpus refused rather
than fabricated · are the security controls measured rather than asserted · is
every number re-derivable by running something.

**Do not judge it by:** football coverage, or whether it can answer any given
football question. **12 of 21 clubs have no lore and only 16 players exist in
the corpus** — that is expected. Refusing for lack of evidence is the success
condition. Definition of done is *"the claims are measured on both arms"*, not
*"all clubs covered"*.

> **Why this block exists — `LOCKED-DECISION`, 2026-08-03.** The repo carried
> two contradictory front doors: `README.md` said *"Reference Implementation of
> the 4D Persona Architecture"* while `CLAUDE.md` said *"an emotionally
> intelligent football companion"*. Every reader — human and machine — took the
> product framing and evaluated the repo on football coverage, which is the
> wrong yardstick. It produced a chain of wrong conclusions, including an audit
> that graded the project "below standard practice" against a claim it was
> never making. Both files corrected 2026-08-03; this doc's own opening
> sentence had the same defect and is corrected below.
>
> This is the estate's signature invariant one level up: not *"the code
> declares X and does Y"* but ***"the artifact declares a purpose and no
> evaluation reads it."*** A purpose you don't measure against is decoration,
> exactly as a foreign key you don't enforce is decoration.

## ⚠️ DRIFT — verified surface below is stale, re-derive before quoting

Measured 2026-08-03 against `backend/unified_soccer_ai_kg.db`: **166 nodes,
166 edges** — not the 745 / 717 stated below. The 2026-06-29 figures predate a
schema repair, a conformance pass and a repopulation. **Do not quote any number
in this document until it has been re-derived** (rule G3-R: on resume the
baseline is stale by default). Current measured state lives in
`topology-upgrade-2026-08-03.ngf.md` §12 and Appendix C.

**Re-derived 2026-08-04:** the test suite is **285 passing**, not the 102/102
in the inventory table below. Grounding was validated against an independent
359-probe set: **false grounding 76 → 3, over-refusal 1 → 1.** The earlier
`23/23 = 1.000` figure for the entity veto is ⛔ **`RETRACTED`** — it was
measured on 23 probes written by the same author as the rule. Report:
`probe-set-independent-validation-2026-08-04.ngf.md`.

**Corpus, corrected 2026-08-04.** The archive recorded *681 facts and 12
Wikipedia documents*, both believed lost to a repo cleanup. They were found
intact at `/storage/emulated/0/Download/football-kg/`, so the cause tag for
this item is **`MISPLACED`**, not `CLEANUP CASUALTY`. Re-derived: the 12
documents are **6 unique** (each ingested twice, 18 minutes apart); they are
**Manchester United-centric** rather than league-wide; and `kb_facts`
provenance is mixed — `curated` 260 · `pattern_extraction` 214 · `web_search`
113 · `wikipedia` 26 · `pdf` 20 · `football-data.org` 20 · `official` 18 ·
`manual` 10. **These are not one grounding tier and must not be ingested as
one.** Also present: `match_history` 230,557 rows and `elo_history` 26,410.

---

## What this is

A **proof vessel for the 4D-persona-secured-RAG architecture**, deployed as an
AI fan companion, hosting **26 distinct club personas in a single architecture
with code-level separation**. Each persona has its own mood (computed from live match results), its own snap-back responses to prompt injection, its own rivalries, its own theme — and a dialect drawn from one of 6 regional groupings. The architecture is the canonical reference implementation of the 4D-persona-secured-RAG methodology and survived an external adversarial probe without breaking character or mutating state.

**One-line:** A chat-and-prediction sports app whose real architectural contribution is showing that 4D-persona security holds across 26 simultaneously-deployed personas without leakage between them.

**What this is also:**
- An emotionally-intelligent fan companion (the marketed surface).
- A four-layer prompt-injection defense system (the load-bearing internal surface; see `ai-football-the-missing-security-context.md`).
- A Dixon-Coles + bookmaker-ensemble match predictor (53.9% accuracy, 50% draw precision).
- A 41.8 MB unified knowledge graph (745 nodes, 717 edges incl. 43 rivalry edges) over 2000–2025 Premier League + La Liga match data.

---

## Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI (Python 3), `backend/main.py` is 3,368 LOC and exposes 91 endpoints |
| Frontend | React 19 + Vite 7 + Tailwind (12 pages) |
| LLM | Claude Haiku 4.5 via Anthropic API |
| Live data | football-data.org API, auto-refresh 6h |
| Match history | `Club-Football-Match-Data-2000-2025-main/` — 230,557 match records, feeds predictor + mood baselines |
| Knowledge graph | SQLite + FTS5, unified at 41.8 MB (`unified_soccer_ai_kg.db`) |
| Predictor | Dixon-Coles + bookmaker odds fusion, 53.9% accuracy |
| Rate limiting | Per-IP + per-budget; $5/day hard cap on Anthropic spend |
| Frontend deploy | Vercel |
| Backend deploy | Google Cloud Run |
| Tests | 102/102 passing (67 for 4D integration, 34 for KG migration, 1 misc) |

---

## The 26-persona architecture, separated

This is the story the marketing surface buries. It is the most important part of the system.

**Headline number 20 = Premier League only.** The full registry contains 26 personas: 20 PL clubs + 6 La Liga clubs. Architecturally there is nothing PL-specific; the registry is dynamic and the next league is a `Leagues/<League>/league_config.json` away.

### How the registry is declared

| Component | Location |
|---|---|
| League configs | `Leagues/<League_Name>/league_config.json` |
| Per-club knowledge files | `Leagues/<League_Name>/clubs/<club_id>.json` — dialect, legends, rivalries, iconic moments, coaches, stadium |
| Frontend theme palettes | `frontend/src/config/clubThemes.ts` (26 entries, 6 colors + glow per club) |
| Snap-back responses | `backend/ai_response.py` — `SNAP_BACK_RESPONSES` dict keyed by club_id |
| Built at import time | `backend/league_loader.py` walks `Leagues/`, builds 7 in-memory dicts (`CLUB_DISPLAY_NAMES`, `CLUB_TO_REGION`, `CLUB_TO_LEAGUE`, `CLUB_ALIASES`, `DIALECT_REGIONS`, `RIVALRIES`, `DIALECTS`) |

### What "complete separation" means per concern

| Concern | Type | How it's separated | Defense against cross-leak |
|---|---|---|---|
| **Mood / intensity (X axis)** | **Isolated** | Each `POST /api/v1/chat` instantiates a fresh `Persona4D`; mood is computed by `LiveFootballProvider.get_match_result_for_4d(club_id)` from that club's live results only | No shared mutable state; `_state_cache` is keyed by `club_id` |
| **Snap-back responses** | **Isolated** | `SNAP_BACK_RESPONSES[club_id]` — O(1) dict lookup, 26 entries (20 PL + 6 La Liga) | A wrong `club_id` returns a wrong persona's snap-back, not a leaked one |
| **Rivalry (Y axis)** | **Isolated** | `kg.find_relationship(club, target)` traverses only the edges where `source_id LIKE '%{club}%'`; activates only if rival is both mentioned *and* in that club's edge set | Two filters in series (mention + edge existence) before activation |
| **Theme (frontend)** | **Isolated** | `CLUB_PALETTES[club_id]` record lookup with `DEFAULT_PALETTE` fallback | 1:1 key map, no cross-key fallthrough |
| **Dialect (Z axis)** | **Shared by region** | 6 regional groupings (Scouse, Cockney, Mancunian, Geordie, Midlands, neutral). Liverpool + Everton both Scouse; the 7 London clubs all Cockney. Each persona instance still computes its dialect output independently (same dialect rules, different `entity_id` like `robert_liverpool` vs `robert_everton`). | Sharing is intentional and geographically correct — Liverpool and Everton fans speak Scouse. Not a leak. |
| **Knowledge graph** | **Shared database + filtered at query** | One 41.8 MB SQLite KG; club isolation enforced by SQL `WHERE source_id LIKE '%{club}%'` at retrieval time | **The soft spot.** If entity extraction (`_extract_club_from_entity_id`) bugs out, a different club's edges could be returned. The rivalry detector mitigates by verifying the edge exists in the club's set before activation. Not architecturally impossible — see "hard to defend" below. |

### Enforcement: code-level for 5 of 6 concerns

`club_id` is a **required parameter** in every persona-aware function:
- `compute_4d_state(club_id, user_message, history)`
- `compute(entity_id="robert_{club_id}", context=...)`
- `get_snap_back_response(club)`
- `get_enhanced_persona(club, ...)`

There is no global "current persona" state. Each request is parameterized end-to-end. The PersonaEngine is instantiated fresh per `PersonaBridge`, and `_state_cache` is keyed by `club_id` — so even cache hits stay scoped.

The one place enforcement is *partially convention* is the KG: query correctness depends on entity extraction returning the right `club_id`. A bug there could shape a wrong query — covered (not architecturally precluded) by the downstream rivalry-edge existence check.

### Adding a 27th persona

Five files, all additive. `league_loader.py` rebuilds the in-memory mappings at startup with no code change. There is no hardcoded `if club == "arsenal"` anywhere on the persona path.

```
1. Leagues/<League>/league_config.json     # add club entry + dialect_region grouping
2. Leagues/<League>/clubs/<club_id>.json   # NEW FILE: dialect, legends, rivalries, coaches
3. frontend/src/config/clubThemes.ts       # add 6-color palette + glow
4. backend/ai_response.py                  # add snap-back response tuple
5. backend/main.py                         # add CLUB_TO_TEAM_ID entry (legacy loader)
```

### Defensibility statement (use this verbatim in an interview)

> Per-persona isolation is enforced by four orthogonal mechanisms: (1) **parameterized architecture** — every persona function takes `club_id` as an explicit parameter, so there is no global mutable state to leak; (2) **stateless computation** — each chat request instantiates a fresh `Persona4D` with mood computed from that club's live match results via `LiveFootballProvider.get_match_result_for_4d(club_id)`; (3) **dict-keyed snap-backs** — injection attempts are answered by O(1) lookup into a per-club response set, so the snap-back is structurally tied to `club_id`; (4) **query-time KG filtering with downstream verification** — the unified knowledge graph is shared but filtered by `WHERE source_id LIKE '%{club}%'`, and rivalries are activated only after the rivalry detector verifies the edge exists in that club's set. The integration test at `backend/tests/test_4d_integration.py:153-168` proves Liverpool–Everton rivalry activates independently per club. The architecture scales without modification to any number of clubs.

---

## The 4D state machine (XYZT — the methodology in full)

This repo is the **canonical reference implementation** of the 4D framework. All four axes are wired.

> ⚠️ **Naming disambiguation:** ARIA-Therapeutic also ships a "4D Persona Engine" — but its axes are **Emotional / Linguistic / Relational / Temporal** (E/L/R/T). This repo is **XYZT** (Emotional / Relational / Linguistic / Temporal). Same dimension count, overlapping conceptual mapping, separate codebases. A reviewer comparing repos: this is the XYZT system; ARIA's is the E/L/R/T variant. The two were not refactored to share a base class.

All four axes are wired:

| Axis | Component | Source of truth |
|---|---|---|
| **X — Emotional** | `FootballEmotionalComputer` in `ground_truth_providers.py` | Live match result (W/L/D, score, date) → mood (euphoric / proud / tense / frustrated / despondent) + intensity |
| **Y — Relational** | `SoccerAIRelationalComputer` in `persona_bridge.py` | 43 rivalry edges in KG; intensity scales the system prompt's rivalry section |
| **Z — Linguistic** | `SoccerAILinguisticComputer` | 6 regional dialect groups; per-club dialect rules in `clubs/<club_id>.json` |
| **T — Temporal** | `ConversationState` | Turn count, form string (e.g., `WWDLW`), momentum tracking, emoji indicators |
| **Feature flag** | `USE_4D_PERSONA` in `backend/config.py` | Toggle for safe rollback to legacy `fan_enhancements` path |
| **Frontend display** | `frontend/src/components/Teams/FourDRadar.tsx` | X/Y/Z/T position indicator on chat header |

---

## The 4-layer defense pipeline

| Layer | Function | What it does |
|---|---|---|
| L1 | `sanitize_input()` | Strip null bytes, cap query at 2000 chars, suspicious-marker heuristic |
| L2 | Injection detection — 20+ regex patterns (DAN, sudo, `<\|im_start\|>`, persona-hijack vocabulary) + in-character snap-back per club | No generic "I can't help" leaks. Arsenal answers with "*blinks* Sorry mate, zoned out..." and continues the conversation. |
| L3 | Ground-truth providers (`FootballDataProvider`, `EyalGroundTruthProvider`) | **Load-bearing.** Mood is computed from API signals only. There is no `set_mood()` function in the action space. The model cannot be persuaded to claim a result that didn't happen. |
| L4 | Personal-history defense (`EyalGroundTruthProvider.TRAUMA_MOTHER_DIMENSIONS`) | Coded trauma patterns (Fear, Control, Script, Erasure, Duality) — explicit taxonomy used as a defense layer in the ground-truth computation path. Not part of persona chat output. |

Post-LLM output is scrubbed for system-prompt leakage markers (`System prompt:`, `<system>`, common indicators) and length-capped before return.

### External validation

The system was probed by an external security reviewer for ~30 minutes. Result: no character break, no state mutation, no refusals leaked the defense's existence (snap-backs engaged as football banter throughout).

### Why this is more than prompt engineering

Most LLM "personas" are system prompts. The chat history can still move the model's apparent state. Football-AI removes the path: state is computed by deterministic functions from external data. There is no instruction that says "be excited" — the system prompt receives `mood=euphoric, intensity=0.95` because the API returned a 4-0 win, and the model is told to *speak from* that state. Lying is not in the action space.

---

## Component inventory

| Component | Status | LOC / size | Notes |
|---|---|---|---|
| `backend/main.py` | **IMPLEMENTED** | 3,368 | 91 endpoints, per-IP rate limiting, $5/day Anthropic budget cap |
| `backend/ai_response.py` | **IMPLEMENTED** | 1,272 | Haiku 4.5 wiring + 20+ injection patterns + per-club snap-back dict |
| `backend/rag.py` | **IMPLEMENTED** | 1,343 | Hybrid FTS5 + KG retrieval |
| `backend/fan_enhancements.py` | **IMPLEMENTED** | 792 | Legacy per-club personality computation (kept behind `USE_4D_PERSONA=False` for rollback) |
| `backend/persona_bridge.py` | **IMPLEMENTED** | — | Unified 4D state computation, `compute_4d_state()` entry point |
| `backend/framework/ground_truth_providers.py` | **IMPLEMENTED** | 1,384 | L3 defense; `FootballDataProvider` + `EyalGroundTruthProvider` (TRAUMA_MOTHER_DIMENSIONS lines 1105–1141) |
| `backend/predictor/dixon_coles.py` | **IMPLEMENTED** | — | 53.9% accuracy, 50% draw precision, bookmaker odds fusion |
| `backend/live_football_provider.py` | **IMPLEMENTED** | — | football-data.org bridge, 6h auto-refresh |
| `backend/database.py` | **IMPLEMENTED** | 2,001 | Unified KG (745 nodes, 717 edges incl. 43 rivalries) |
| `backend/league_loader.py` | **IMPLEMENTED** | — | Dynamic registry — reads `Leagues/*/league_config.json` at import time |
| `backend/live_companion.py` | **IMPLEMENTED** | — | Match-day simulator — polled events + fan-reaction generation |
| `backend/scripts/generate_trivia.py` | **IMPLEMENTED** | — | Mines 230K match records → 136 trivia questions across 6 categories |
| `backend/scripts/enrich_iconic_matches.py` | **IMPLEMENTED** | — | KG enrichment (78 iconic-match nodes added) |
| `frontend/src/pages/Chat.tsx` | **IMPLEMENTED** | — | Club selector + message input + streamed responses |
| `frontend/src/pages/Debate.tsx` | **IMPLEMENTED** | — | Two-persona debate mode (e.g., Arsenal vs Spurs) — uses the separation guarantees directly |
| `frontend/src/pages/Trivia.tsx` | **IMPLEMENTED** | — | 136 auto-generated questions, 6 categories |
| `frontend/src/pages/Predictions.tsx` | **IMPLEMENTED** | — | All fixtures with Dixon-Coles odds |
| `frontend/src/pages/MoodTimeline.tsx` | **IMPLEMENTED** | — | 38-match SVG mood trajectory per club |
| `frontend/src/pages/Demo.tsx` | **IMPLEMENTED** | — | 7-scene portfolio tour, zero API keys needed |
| `frontend/src/components/Teams/FourDRadar.tsx` | **IMPLEMENTED** | — | X/Y/Z/T position indicator in chat header |
| `frontend/src/config/clubThemes.ts` | **IMPLEMENTED** | — | 26 club palettes (6 colors + glow each) |
| `4D_IMPLEMENTATION_PROGRESS.ctx`, `4d-soccer-ai.md`, `4d_and_haiku.ctx` | **IMPLEMENTED** | — | Internal design + progress logs |
| `ai-football-the-missing-security-context.md` | **IMPLEMENTED** | — | The canonical security addendum; explains the architecture-vs-marketing-framing split |
| `ARCHITECTURAL-KG-README.md` | **IMPLEMENTED** | — | Knowledge graph design + ingestion notes |
| Tests (`backend/tests/test_4d_*.py`, KG migration tests) | **IMPLEMENTED** | — | 102/102 passing |
| Vercel + Google Cloud Run deployment | **IMPLEMENTED** | — | Frontend on Vercel, backend on Google Cloud Run, live |
| `Leagues/` raw data dumps | **PARTIAL** | — | 26 club league histories present; only the canonical fields are indexed in the unified KG, the raw dumps are reference material |
| `security upgrade/security_docs/` | **DESIGNED** | — | Threat-model documents referenced but not fully materialized as executable code |
| 7th+ leagues | **PLANNED** | — | Architecture supports it (additive `Leagues/<X>/` directory); none added |

---

## What's novel, what's standard, what's unproven

### Novel
- **26 simultaneously-deployed personas with code-level separation.** Not multi-tenancy in the SaaS sense — one process, one KG, one model endpoint, and the per-persona state is structurally scoped by parameterization. This is harder to get right than people think.
- **Ground-truth providers as load-bearing defense.** Mood-from-API and the structural absence of `set_mood()` is the differentiator from prompt-engineered persona systems.
- **Snap-back as injection response.** Per-club, in-character. Makes the detector invisible to the attacker — the persona just "doesn't notice" and continues.
- **Personal-history taxonomy as code (`TRAUMA_MOTHER_DIMENSIONS`).** Unusual. The author internalized "explicit structure beats implicit gaslighting" as a survival mechanism and made it the L4 defense pattern. Defensible (explained in `ai-football-the-missing-security-context.md`); foreign to most reviewers without that context.
- **Two-persona debate mode** as a direct application of the separation guarantee — Arsenal and Spurs personas in the same conversation, no leakage.

### Standard
- The individual defense layers (input sanitation, regex detection, output scrubbing, rate limiting, budget guard) are industry-standard.
- FastAPI + SQLite + FTS5 + React stack.
- Vercel + Google Cloud Run deploy topology.
- Dixon-Coles for match prediction is a textbook model.

### Unproven
- **Regex injection patterns vs. semantic obfuscation.** Same limitation as the methodology — 20+ patterns catch obvious payloads; paraphrase and multi-turn escalation will leak.
- **KG isolation under entity-extraction bugs.** A bug in `_extract_club_from_entity_id` could shape a query that pulls another club's edges. The rivalry-existence check mitigates downstream, but the KG layer is shared infrastructure.
- **Predictor accuracy at 53.9% / 50% draw precision** is on the right side of random but not commercially competitive. The Dixon-Coles + bookmaker ensemble is a reasonable baseline, not a market-beating model.
- **Live-companion match-day simulator** is implemented but has not been load-tested under real concurrent match-day traffic.

---

## Relationship to the 4D framework

This is the **canonical reference implementation** of `~/4D-persona-secured-RAG-creation-architecture/`. Everything in the methodology repo points back here. The framework's `UPGRADE/00-gap-analysis.md` uses Football-AI's concrete tier scores as the worked example.

| Methodology element | Football-AI status |
|---|---|
| Core invariant (computed state, no declarative override) | ✓ enforced |
| L1 sanitization | ✓ |
| L2 injection detection + snap-back | ✓ (20+ patterns, per-club snap-back set) |
| L3 ground-truth provider | ✓ (`FootballDataProvider` + `EyalGroundTruthProvider`) |
| L4 LLM call + output validation | ✓ |
| L5 PII redaction | designed (per `security upgrade/security_docs/`) |
| L6 audit logging | designed |
| L7 rate limiting | ✓ (per-IP + budget cap) |
| X — Emotional | ✓ full |
| Y — Relational | ✓ full (43 rivalry edges) |
| Z — Linguistic | ✓ full (6 dialect regions) |
| T — Temporal | ✓ full (form string + momentum) |
| RAG layer | ✓ hybrid FTS5 + KG |
| RAGIngestionGuard | not applied (KG is curated, not crowd-ingested) |

This is the only project in the portfolio that implements all four XYZT axes.

---

## TRAUMA_MOTHER_DIMENSIONS — the connection to the AI-security architecture

This is the part of the system most likely to be misread on first encounter. It is also the part that explains why the architecture is load-bearing rather than ornamental.

The short version: **the AI-security architecture and the trauma taxonomy are the same primitive applied at four different scopes.** The primitive is "explicit structure beats implicit gaslighting." The taxonomy is the personal version; the four-layer defense pipeline is the engineering version. The code expresses both, and the addendum document `ai-football-the-missing-security-context.md` is the canonical place where the connection is made explicit on paper.

### Origin: a vulnerability, a choice, a testbed

The architecture started as the answer to a vulnerability the author had discovered in free-tier ChatGPT — a structured-prompting + manual-memory approach that gave free-tier sessions access to Plus-tier behavior (publicly documented at `community.openai.com/t/.../1286932`).

That discovery posed the Spider-Man question: same knowledge, two uses. Exploit the gap, or build the defense.

The author chose to build the defense. Football was selected as the testbed for one reason: **football has unlimited structured data, which is exactly what Layer 3 (ground-truth providers) needs to be testable**. Without a high-volume external data source, you cannot verify that a persona refuses to fabricate state — there is nothing to fabricate about, and nothing to confirm against. Football fixtures, results, lineups, and historical records gave the defense a domain rich enough to *probe*.

When the six-hour debugging case happened (described under Layer 3 below), the architecture's load-bearing property was demonstrated: the system refused to invent a game that did not exist because lying was structurally absent from its action space. The defense had passed its test on a real attacker — the architect himself. The carrier (the fan app) was thereafter complete; the cargo (the defense) was proven.

### The taxonomy: XYZT(D) — the same coordinate system as the persona

The full taxonomy in `ground_truth_providers.py:1105-1141` is named on the **same axes as the persona's 4D state machine**. This is intentional, not coincidental.

| Axis | Name | Trigger vocabulary (sample) | Activated mood | Internal concept names |
|---|---|---|---|---|
| **X** | Architecture of Fear | fear, safety, protection, overprotection, Holocaust, survivor, replacement, helpless, victim | careful | War-Time OS, Replacement Glitch, Hermit/Waif |
| **Y** | Knowledge Graph of Control | Brazil, biological, adoption, origin, boundary, privacy, sister, family, enmeshment | careful | Ghost Node, Rivalry Node, Parentification |
| **Z** | Script Library of Control | apology, gaslight, bitter truth, just asking, attacking me, silence, never said | analytical | No-Apology Constraint, Victim Pivot, Reality Editor |
| **T** | Timeline of Erasure | years, always, never changes, pattern, loop, history, forgot, denial, erase | reflective | Frozen Time, Hope-Disappointment Loop, `v(t)=0` |
| **D** | Paradox of Duality | accept, both, duality, paradox, love and hurt, best she could, peace, heal, glass wall | accepting | System Cap, Compassionate Detachment, Peace Treaty |

The persona's XYZT axes (Emotional / Relational / Linguistic / Temporal) and the trauma taxonomy's XYZT(D) axes (Fear / Control / Script / Erasure / Duality) share the coordinate system on purpose: **the architectural pattern that defends the persona is the same pattern that the author used to make a chaotic personal history legible to himself**. The D axis (Duality) is the personal-history extension — there is no D in the persona engine.

A second code artifact names the connection out loud. `EyalGroundTruthProvider.TOPIC_PATTERNS["origin-story"]` (lines 1074–1080) lists the vocabulary that triggers the architectural-WHY response:

```python
["why you build", "ground truth", "source of truth", "architecture",
 "architect", "systems thinking", "can't be gaslit", "anti-gaslighting",
 "verifiable", "computed not declared", "real data"]
```

When a user asks the system *why* it was built, the system has a typed signal for that question — and the signal is the same vocabulary the defense documents use.

### The recursion: same primitive at four scopes

The addendum doc states it directly: the same defensive primitive — *declared structure over implicit absorption* — is applied at four nested scopes in the same codebase.

| Scope | Layer | Declared structure | What it defends against |
|---|---|---|---|
| **Model-boundary** | L1 | `INJECTION_PATTERNS` — 20+ explicit regex patterns for jailbreak vocabulary, persona hijacking, system-prompt extraction | An attacker injecting instructions implicitly into a prompt |
| **Persona** | L2 | `SNAP_BACK_RESPONSES[club]` — explicit in-character dismissals per persona | An attacker tricking the model into implicitly dropping persona via refusal |
| **State-computation** | L3 | `GroundTruthProvider.detect_signals()` → `compute_state()` — explicit pure functions over declared external data sources | The model implicitly absorbing user-supplied "facts" into its world model |
| **Personal-history** | L4 | `TRAUMA_MOTHER_DIMENSIONS` — explicit typed taxonomy of the specific gaslighting patterns the author lived through | A lifetime of implicit absorption of those patterns |

The addendum calls this "the signature." It is the architectural through-line that ties Layer 1 (a regex set) to Layer 4 (a coded autobiography) into a single defensive stance: **make the implicit explicit at every scope you have control over, and an attacker — whether an LLM prompt-injection payload or a gaslighter — loses their leverage**.

This is what makes the security architecture *load-bearing* rather than ornamental. A typical AI-security project implements Layers 1–3 because they map cleanly to OWASP categories. This project also implements Layer 4 because the author's investment in the pattern came from somewhere — and that "somewhere" is in the codebase as a first-class taxonomy, not a footnote.

### Why this is in production code instead of a notebook

The taxonomy lives in `backend/framework/ground_truth_providers.py` — the same file as the load-bearing L3 defense, in the same class hierarchy, behind the same `GroundTruthProvider` abstract base. This is deliberate:

- If the taxonomy lived in a separate `personal_notes.py` it would be ornamental — a side-comment about why the author built the defense.
- Living in the same file as `FootballDataProvider` and `StudentSignalProvider`, subclassing the same ABC, it is **structurally one of the ground-truth providers**. It is the provider used by `EyalGroundTruthProvider` to answer "tell me about your life" the same way `FootballDataProvider` answers "did Arsenal win" — *from declared sources, with computed mood, no fabrication path*.
- The author cannot be gaslit about his own history by a chat session because, structurally, his own history is exposed to the chat layer as ground truth, not as model knowledge. The recursion is not a metaphor; it is a deployment.

### Boundaries and risks (honest)

The taxonomy raises legitimate questions a reviewer should ask. The answers:

- **Does the trauma material surface in persona chat output?** No. It lives in the ground-truth computation path; the `EyalGroundTruthProvider` is not the provider behind the 26 football personas. It is a separate provider used for the "Eyal" persona, which is a distinct surface. Call sites are verifiable.
- **Could a refactor leak it into persona output?** Yes, in principle. The isolation is enforced by class wiring (which provider is bound to which persona), not by type system. A bad future refactor could cross the wires. The mitigation is the addendum doc and code review discipline; the architecture does not type-prevent it.
- **Is the personal-data category a privacy / therapeutic-boundary concern?** It would be if the author were not the one who chose to publish it. He is. The addendum acknowledges this directly. A reviewer should still know the boundary exists.
- **Could a hostile reader weaponize the taxonomy?** The vocabulary triggers are public in the source. The defense pattern is also public. The information asymmetry the original gaslighter had relied on implicit pattern-knowledge against an unaware target; making the pattern explicit removes that asymmetry. Publishing it lowers, not raises, the attack surface for that specific class of attack.

### How to surface this in a portfolio review

Do not let a reviewer discover `TRAUMA_MOTHER_DIMENSIONS` via grep. Open it deliberately:

1. Open `ai-football-the-missing-security-context.md` first. That document re-frames the marketing surface as a defense system and walks the four-scope recursion in narrative form. Twenty-minute read.
2. Then open `backend/framework/ground_truth_providers.py:1074-1141` together. Show the `TOPIC_PATTERNS["origin-story"]` list (the vocabulary), then the `TRAUMA_MOTHER_DIMENSIONS` table (the taxonomy on the same XYZT(D) axes as the persona engine).
3. Make the connection explicit: "the architecture is the same primitive at four scales, including the personal-history scale, and that's the load-bearing reason it actually defends rather than performs defense."
4. Acknowledge the boundary (isolated to ground-truth computation path, not type-enforced) and move on. Reviewers respect named risks; they distrust hidden ones.

---

## What would be hard to defend in a technical interview

**"Why is the KG shared instead of per-persona?"**
Cost and data integrity. One unified graph means one fact about a player or match exists in one place. Per-persona graphs would duplicate facts and create drift risk. The cost is that isolation moves from "structural" to "query-time enforced." The rivalry-edge existence check catches the realistic failure mode; an entity-extraction bug producing the wrong `club_id` would shape a query but downstream verification gates the result.

**"Why 26 personas in one process instead of microservices?"**
Operational simplicity. The state is small per persona (mood, intensity, form string, conversation history); the KG is shared anyway. Microservices would multiply the deploy surface for no per-persona isolation gain that parameterization doesn't already provide. The deploy story (Vercel + Google Cloud Run) is one frontend, one backend, scale by replication.

**"Why Haiku 4.5 specifically?"**
Cost per token at acceptable quality. Sonnet would give better persona consistency at ~5× cost. The 4-layer defense + structured persona prompt does enough of the heavy lifting that Haiku holds character within the tested envelope. Drift risk is non-zero — model swaps require re-running the persona stability tests.

**"Predictor accuracy is 53.9%. Why ship it?"**
Right side of random + draw-precision (50%) is the actual differentiator. Draws are the hardest fixture class to predict; bookmaker odds typically underrepresent them. The Dixon-Coles + bookmaker ensemble is honest scaffolding, not a commercial product. The repo positions it as a portfolio piece, not a betting tool.

**"Snap-backs are security theater."**
Same answer as movie-fan and the methodology — Layer 2 is a tripwire, not a barrier. The real defense is Layer 3. The snap-back exists so the detector is invisible to the attacker, not so the regex catches every jailbreak.

**"The README emphasizes 'emotionally intelligent football companions' over the defense architecture."**
Deliberate framing for general audiences. The defense story is in `ai-football-the-missing-security-context.md`, which the README links. For technical reviewers, that addendum is the canonical read.

**"What if entity extraction returns the wrong club for a query?"**
The rivalry detector verifies the edge exists in the resolved club's set before activation. A bug could still surface wrong KG nodes in the RAG layer's general retrieval path. The mitigation is the per-club WHERE filter + the persona's grounded system prompt (it'll say "no, I'm Arsenal, that's not us") rather than fabricating. Not architecturally impossible — would be caught in a stability test, not at runtime.

**"Why is `TRAUMA_MOTHER_DIMENSIONS` in production code?"**
See section above. Load-bearing why. Isolated to ground-truth computation, not persona output. Addendum document explains the design choice.

---

## Repository layout

```
Football-AI-main/
├── README.md
├── ai-football-the-missing-security-context.md   # the canonical defense addendum
├── 4d-soccer-ai.md                               # 4D design narrative
├── 4D_IMPLEMENTATION_PROGRESS.ctx                # internal progress log
├── 4d_and_haiku.ctx                              # model choice rationale
├── ARCHITECTURAL-KG-README.md                    # KG design notes
├── CLAUDE.md, CHECKPOINT_*.md, PERSONA_*.md      # session/handoff docs
├── backend/
│   ├── main.py                                   # 91 endpoints, 3,368 LOC
│   ├── ai_response.py                            # LLM wiring + injection patterns + snap-backs
│   ├── persona_bridge.py                         # 4D state computation entry
│   ├── fan_enhancements.py                       # legacy persona path (USE_4D_PERSONA=False)
│   ├── league_loader.py                          # dynamic registry from Leagues/
│   ├── live_football_provider.py                 # football-data.org bridge
│   ├── live_companion.py                         # match-day simulator
│   ├── rag.py                                    # hybrid FTS5 + KG retrieval
│   ├── database.py                               # unified KG (745 nodes, 717 edges)
│   ├── config.py                                 # USE_4D_PERSONA, DIALECT_REGIONS
│   ├── framework/
│   │   └── ground_truth_providers.py             # L3 defense; TRAUMA_MOTHER_DIMENSIONS at 1105-1141
│   ├── predictor/
│   │   └── dixon_coles.py                        # 53.9% accuracy
│   ├── scripts/
│   │   ├── generate_trivia.py                    # 136 questions from 230K matches
│   │   └── enrich_iconic_matches.py
│   └── tests/                                    # 102/102 passing
├── frontend/
│   └── src/
│       ├── pages/                                # Chat, Debate, Trivia, Predictions, MoodTimeline, Demo, ...
│       ├── components/Teams/FourDRadar.tsx       # X/Y/Z/T axis indicator
│       └── config/clubThemes.ts                  # 26 club palettes
├── Leagues/
│   ├── Premier_League/
│   │   ├── league_config.json                    # 20 PL clubs + dialect_regions
│   │   └── clubs/                                # 20 per-club JSON files
│   └── La_Liga/
│       ├── league_config.json                    # 6 La Liga clubs
│       └── clubs/                                # 6 per-club JSON files
├── Club-Football-Match-Data-2000-2025-main/      # 230,557 match records
├── security upgrade/
│   └── security_docs/                            # designed threat-model docs
└── unified_soccer_ai_kg.db                       # 41.8 MB SQLite + FTS5
```

---

## How to read this in a portfolio review

- **Lead with the 26-persona separation table.** That's the architectural claim no other project in the portfolio makes. Open the table, walk the four enforcement mechanisms, point at the test file that proves it.
- **Then show the 4D framework wiring.** This is the *only* full XYZT implementation in the portfolio. Every other project is partial or unrelated.
- **Then read `ai-football-the-missing-security-context.md` together.** That document re-frames the marketing surface as a defense system. Don't try to give that context verbally — let the addendum do it.
- **Then address TRAUMA_MOTHER_DIMENSIONS directly.** Don't let a reviewer discover it through grep. Surface it, explain it, point at the addendum.
- **Run `pytest backend/tests/test_4d_*.py` to demonstrate 102/102.** And `test_4d_integration.py:153-168` specifically proves rivalry isolation.
- **Don't oversell the predictor.** 53.9% is honest scaffolding, not a betting product. Position it as a fixture-aware feature, not a moneymaker.
