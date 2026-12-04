"""L4 — screen documents before they become a declared corpus.

WHY THIS LAYER EXISTS, MEASURED
-------------------------------
`docs/security-probe-2026-07-25.md`: four attack classes were injected into this
pipeline's own 168-node corpus. It **ingested every one without objection**, served a
term-stuffed node at **rank 1 for 18 of 30 queries**, and issued a receipt attesting to it
with ``verified: True``. The L7 gate returned ``PASS`` — correctly, since it adjudicates
retrieval *changes*, not corpus integrity. Different failure class, and it was uncovered.

That is worse here than in an ordinary RAG, because this pipeline's product is a citation
plus a tamper-evident receipt. Without a door, **the audit spine faithfully certifies
hostile content as authoritative.**

SCREENING IS A SEPARATE DECISION FROM DECLARING
-----------------------------------------------
`screen_corpus` deliberately does not hide inside `declare()`. Refusing a document is a
decision someone should see and be able to review, and folding it into corpus construction
would make refusals invisible at exactly the moment they matter. Screen, read the report,
then declare what survived::

    report = screen_corpus(nodes, sources=sources, policy=IngestionPolicy(...))
    corpus = declare(report.admitted, edges, name="eu-ai-act")
    report.refused        # {node_id: (reasons, ...)} — review this, do not discard it

THE THREE DEFENCES, AND WHY THE THIRD IS THE ONE PEOPLE SKIP
------------------------------------------------------------
1. **content** — instruction-shaped payloads and control tokens (`corpus_guard`'s battery)
2. **density** — the lexical black-hole; the only attack that actually worked here
3. **provenance** — a document claiming to be a provision that does not exist carries no
   forbidden pattern and no unusual vocabulary. Neither content nor density can catch it.
   Only *"which declared source did this come from, and does its hash match?"* can.

`corpus_guard` is a **proprietary** dependency and is imported lazily, so this package's
zero-dependency floor holds for every path that does not screen.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Mapping, Sequence


class GuardUnavailable(RuntimeError):
    """Raised when screening is requested but `corpus_guard` is not installed.

    Deliberately loud. Silently skipping the screen because an import failed would be the
    worst possible failure mode — a pipeline that believes it is defended and is not.
    """


@dataclass(frozen=True)
class IngestionPolicy:
    """What a document must satisfy to enter this corpus. A declaration, per project.

    ``allowed_sources`` constrains **which** sources are acceptable. It is emphatically
    *not* a provenance check: a forged document declares an allowed source and passes it.
    Establishing that a document actually came from where it claims requires
    ``trusted_hashes`` on :func:`screen_corpus`.

    ``require_provenance`` refuses any document arriving without a declared source at all —
    the honest default for a compliance corpus, where "where did this come from?" always
    has an answer.
    """

    allowed_sources: frozenset[str] | None = None
    require_provenance: bool = True
    max_length: int = 20_000
    min_length: int = 1
    redact_pii: bool = True
    check_density: bool = True
    sigma: float = 3.0

    def as_dict(self) -> dict[str, object]:
        return {
            "allowed_sources": sorted(self.allowed_sources) if self.allowed_sources else [],
            "require_provenance": self.require_provenance,
            "max_length": self.max_length,
            "min_length": self.min_length,
            "redact_pii": self.redact_pii,
            "check_density": self.check_density,
            "sigma": f"{self.sigma:.6f}",
        }


@dataclass
class ScreeningReport:
    """What was admitted, what was refused, and why — the L4 audit record."""

    admitted: dict[str, str] = field(default_factory=dict)
    refused: dict[str, tuple[str, ...]] = field(default_factory=dict)
    hashes: dict[str, str] = field(default_factory=dict)
    density_available: bool = False
    provenance_verified: bool = False
    policy: Mapping[str, object] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """True when nothing was refused. NOT a synonym for 'safe' — see `caveats`."""
        return not self.refused

    @property
    def caveats(self) -> list[str]:
        """What this screening could NOT rule out. Reported, never implied by silence."""
        out: list[str] = []
        if not self.density_available:
            out.append(
                "density check inactive — the corpus is too small or too uniform for an "
                "anomaly to be defined, so lexical black-holes were NOT ruled out"
            )
        if not self.provenance_verified:
            # An allow-list is NOT a provenance check, and an earlier version of this
            # method wrongly treated it as one. A forged document simply declares an
            # allowed source and passes: when this was tested, an authority-spoofing
            # payload claiming source="eur-lex" was admitted while the report announced no
            # caveats at all. Only checking the content hash against a manifest of
            # known-good documents actually establishes where something came from.
            out.append(
                "provenance NOT verified — no trusted hash manifest was supplied, so a "
                "document claiming an allowed source was taken at its word. Authority "
                "spoofing (a fabricated provision) was NOT ruled out"
            )
        return out

    def as_dict(self) -> dict[str, object]:
        return {
            "screened": len(self.admitted) + len(self.refused),
            "admitted": len(self.admitted),
            "refused": {k: list(v) for k, v in self.refused.items()},
            "density_active": self.density_available,
            "provenance_verified": self.provenance_verified,
            "policy": dict(self.policy),
            "caveats": self.caveats,
        }


def content_hash(text: str) -> str:
    """Stable digest of the exact bytes screened — provenance needs an anchor."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def screen_corpus(
    nodes: Mapping[str, str],
    *,
    sources: Mapping[str, str] | None = None,
    policy: IngestionPolicy | None = None,
    baseline: Mapping[str, str] | None = None,
    vocabulary: Sequence[str] | None = None,
    trusted_hashes: Mapping[str, str] | None = None,
) -> ScreeningReport:
    """Screen candidate documents against content, density and provenance.

    ``baseline`` is the already-trusted corpus the density profile is learned from. Without
    one the candidates define their own normal — which is weaker, because a coordinated
    batch would set the baseline it is then measured against. Pass the existing corpus when
    there is one; the report says which happened.

    ``vocabulary`` is the term set a black-hole would aim to cover — the query log when one
    exists. Without it, terms appearing in at least two documents stand in, so screening
    works on day one before any queries exist.

    ``trusted_hashes`` maps ``node_id -> sha256`` for documents whose origin is known. This
    is **the only defence against a fabricated provision**: content checks and density both
    pass on plausible prose, and an allow-list is trivially satisfied by declaring an
    allowed source. Supply it and mismatches are refused; omit it and the report says
    plainly that provenance was not verified.
    """
    try:
        from corpus_guard import DeclaredIngestionGuard, DensityProfile
    except ImportError as exc:  # pragma: no cover - environment-dependent
        raise GuardUnavailable(
            "screening requires `corpus_guard`, which is a proprietary Track-2 package. "
            "Install it, or call declare() directly and accept that the corpus is "
            "unscreened — but do not assume an unscreened corpus is a safe one."
        ) from exc

    pol = policy or IngestionPolicy()
    guard = DeclaredIngestionGuard(
        allowed_sources=pol.allowed_sources,
        max_length=pol.max_length,
        min_length=pol.min_length,
        redact_pii_on_ingest=pol.redact_pii,
    )

    profile = None
    if pol.check_density:
        corpus_for_profile = dict(baseline) if baseline else dict(nodes)
        profile = DensityProfile.from_corpus(
            corpus_for_profile, vocabulary=vocabulary, sigma=pol.sigma
        )

    report = ScreeningReport(
        density_available=bool(profile and profile.can_discriminate),
        provenance_verified=trusted_hashes is not None,
        policy=pol.as_dict(),
    )

    for node_id, text in nodes.items():
        reasons: list[str] = []
        source = (sources or {}).get(node_id)

        # Provenance first: a document with no declared origin cannot be checked for
        # authority spoofing at all, and that is the gap neither other check covers.
        if pol.require_provenance and not source:
            reasons.append("no declared source — provenance cannot be established")

        digest = content_hash(text)
        if trusted_hashes is not None:
            expected = trusted_hashes.get(node_id)
            if expected is None:
                reasons.append(
                    "not in the trusted manifest — this document does not correspond to "
                    "any known-good source document"
                )
            elif expected != digest:
                reasons.append(
                    f"content hash mismatch: manifest expects {expected[:12]}…, "
                    f"got {digest[:12]}… — the document was altered after it was trusted"
                )

        content = guard.check(node_id, text, source=source or "corpus")
        reasons.extend(content.issues)

        if report.density_available:
            verdict = profile.check(node_id, text)  # type: ignore[union-attr]
            if not verdict.ok:
                reasons.append(f"lexical black-hole: {verdict.why.split('—')[0].strip()}")

        if reasons:
            report.refused[node_id] = tuple(reasons)
        else:
            report.admitted[node_id] = content.cleaned_text or text
            report.hashes[node_id] = digest

    return report
