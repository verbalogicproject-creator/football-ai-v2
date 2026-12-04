#!/usr/bin/env python3
"""Split EUR-Lex article files into declared sub-article nodes.

WHY THIS EXISTS
---------------
The 12-node EU AI Act corpus stores one node per article. Article 3 is a single
1357-line node holding **68 separate definitions**; Article 53 is one node holding four
distinct obligations, 53(1)(a) through (d). The 30-query holdout asks about sub-clauses
--- "what must the Article 53(1)(a) technical documentation contain?", "how does Article 3
define intended purpose?" --- and a retriever cannot rank a sub-clause that is not a node.

Measured before writing this: recall@1 = 0.5667, recall@3 = 0.9333, and **10 of 13 rank-1
errors are a declared NEIGHBOUR of the correct answer** --- the retriever finds the right
region and loses the right node. Neighbouring provisions share vocabulary by construction,
so no re-weighting of lexical-vs-graph signals can separate them. Granularity can.

This matches the published finding for statutory corpora: retrieval units that preserve the
lawmaker's own segmentation (section / subsection) outperform fixed windows and semantic
clustering, and the bottleneck for formal legal text is granularity rather than noise.

THE SPLITTING RULES ARE DECLARATIONS, NOT HEURISTICS
----------------------------------------------------
Each rule below encodes a structural boundary the legislator drew. They are written out
explicitly so a lawyer can check them, which is the whole point of declaring rather than
inferring structure --- and why this costs nothing to re-derive.

    definitions   Article 3 only: `(N)` markers, each a self-contained defined term.
    paragraph     `N.` markers at article level -> Article 53(1), 53(2), ...
    point         `(a)`-style markers inside a paragraph -> Article 53(1)(a), ...
    section       Annex `Section N` headers, then numbered items within.

Every emitted node carries `parent` (its article id) and `citation` (the human-readable
reference), so an answer can always be traced back to the provision it came from.

    python tools/split_eurlex.py --corpus <dir> --out fixtures/eu-ai-act-subarticle
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

# EUR-Lex uses non-breaking spaces inside citations ("Article\xa053"); normalise so the
# markers below match and so BM25 tokenises the same way across both corpora.
NBSP = " "

DEF_MARKER = re.compile(r"^\((\d+)\)$")                    # (1) .. (68)  — Article 3
PARA_MARKER = re.compile(r"^(\d+)\.\s")                    # 1.  2.  3.
POINT_MARKER = re.compile(r"^\(([a-z])\)$")                # (a) (b) (c)
ROMAN_MARKER = re.compile(r"^\((i{1,3}|iv|v|vi{0,3})\)$")  # (i) (ii) ...
SECTION_MARKER = re.compile(r"^Section\s*(\d+)$")


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace(NBSP, " ")).strip()


def lines_of(path: Path) -> list[str]:
    raw = path.read_text(encoding="utf-8")
    body = raw.split("---", 2)[2] if raw.startswith("---") else raw
    body = unicodedata.normalize("NFKC", body.replace(NBSP, " "))
    return [ln.strip() for ln in body.splitlines() if ln.strip() and ln.strip() != ">"]


def split_definitions(article_id: str, lines: list[str]) -> list[dict]:
    """Article 3: one node per defined term. 68 definitions in one node is the problem."""
    out, current, buf = [], None, []

    def flush():
        if current and buf:
            text = clean(" ".join(buf))
            # The defined term is quoted first: ‘provider’ means ...
            term = re.match(r"^[‘'\"]([^’'\"]+)[’'\"]", text)
            label = term.group(1) if term else f"definition {current}"
            out.append({
                "id": f"{article_id}-def-{current}",
                "parent": article_id,
                "citation": f"Article 3({current})",
                "title": label,
                # Repeat the citation and term in the text: a sub-node must be
                # self-identifying, because it is retrieved without its parent's context.
                "text": f"Article 3({current}) — definition of {label}. {text}",
            })

    for ln in lines:
        m = DEF_MARKER.match(ln)
        if m:
            flush()
            current, buf = m.group(1), []
        elif current:
            buf.append(ln)
    flush()
    return out


def split_article(article_id: str, number: str, heading: str, lines: list[str]) -> list[dict]:
    """Numbered articles: paragraph, then point. Article 53(1)(a) becomes its own node."""
    out: list[dict] = []
    para = None
    point = None
    buf: list[str] = []

    def flush():
        if para is None or not buf:
            return
        text = clean(" ".join(buf))
        # `point` already carries any nesting, e.g. "b)(i" -> Article 53(1)(b)(i)
        cite = f"Article {number}({para})" + (f"({point})" if point else "")
        slug = (point or "").replace(")(", "").replace("(", "").replace(")", "")
        out.append({
            "id": f"{article_id}-{para}{slug}",
            "parent": article_id,
            "citation": cite,
            "title": heading,
            "text": f"{cite} — {heading}. {text}",
        })

    for ln in lines:
        pm = PARA_MARKER.match(ln)
        letter = POINT_MARKER.match(ln)
        roman = ROMAN_MARKER.match(ln)

        # `(i)`, `(v)` and `(x)` are BOTH valid letter points and valid roman numerals,
        # and the letter pattern matches first — which silently turned Article 53(1)(b)(i)
        # into Article 53(1)(i). Disambiguate the way the document itself does: EUR-Lex
        # letter sequences run (a),(b),(c)…, so an `(i)` arriving while a letter point is
        # already open is a roman sub-point of that letter, not a jump from (b) to (i).
        if letter and point and letter.group(1) in "ivx":
            roman, letter = ROMAN_MARKER.match(ln), None

        if pm:
            flush()
            para, point, buf = pm.group(1), None, [ln[pm.end():]]
        elif letter and para is not None:
            flush()
            point, buf = letter.group(1), []
        elif roman and para is not None:
            # A roman numeral is a sub-point OF THE CURRENT LETTER, not a sibling of it.
            # Article 53(1)(b)(i) must never be emitted as "Article 53(1)(i)" — that is a
            # DIFFERENT provision, and in a compliance answer a wrong citation is the worst
            # defect available: it looks authoritative and points at the wrong law.
            flush()
            base = point.split(")(")[0] if point else None
            point = f"{base})({roman.group(1)}" if base else roman.group(1)
            buf = []
        elif para is not None:
            buf.append(ln)
    flush()
    return out


def split_annex(annex_id: str, roman: str, heading: str, lines: list[str]) -> list[dict]:
    """Annexes: Section N with numbered items, OR a bare lettered list.

    Both shapes occur in this regulation. Annex XI/XII use `Section N` then `1.`, `2.`;
    **Annex XIII is a flat list of lettered criteria (a)–(g) with no section and no
    numbered item at all** — which the section-plus-item rule missed entirely, collapsing
    the whole annex to one node while Annex XI yielded five. The lawmaker's segmentation is
    the unit either way; the rule has to follow the document rather than assume one shape.
    """
    out: list[dict] = []
    section, item, buf = None, None, []

    def flush():
        if not buf or item is None:
            return
        text = clean(" ".join(buf))
        # a lettered criterion cites as "(a)"; a numbered item as "§1"
        marker = f"({item})" if str(item).isalpha() else f"§{item}"
        cite = f"Annex {roman}" + (f" Section {section}" if section else "") + f" {marker}"
        out.append({
            "id": f"{annex_id}-s{section or 0}-{item}",
            "parent": annex_id,
            "citation": cite,
            "title": heading,
            "text": f"{cite} — {heading}. {text}",
        })

    for ln in lines:
        sm = SECTION_MARKER.match(ln)
        pm = PARA_MARKER.match(ln) or re.match(r"^(\d+)\.$", ln)
        lm = POINT_MARKER.match(ln)
        if sm:
            flush()
            section, item, buf = sm.group(1), None, []
        elif lm and not pm:
            flush()
            item, buf = lm.group(1), []
        elif pm:
            flush()
            item, buf = pm.group(1), [ln[pm.end():]]
        elif item is not None:
            buf.append(ln)
    flush()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", required=True, help="dir of EUR-Lex per-article .md files")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    src, out_dir = Path(args.corpus), Path(args.out)
    nodes: dict[str, str] = {}
    meta: dict[str, dict] = {}

    for path in sorted(src.glob("*.md")):
        stem = path.stem
        if stem.startswith("README"):
            continue
        lines = lines_of(path)
        heading = next((l for l in lines[1:4] if not re.match(r"^(Article|ANNEX)", l)), stem)

        if stem == "article-3":
            produced = split_definitions(stem, lines)
        elif stem.startswith("article-"):
            produced = split_article(stem, stem.split("-")[1], heading, lines)
        elif stem.startswith("annex-"):
            produced = split_annex(stem, stem.split("-")[1].upper(), heading, lines)
        else:
            produced = []

        if not produced:
            # Refuse to silently drop a document: fall back to the whole article as one
            # node rather than lose it. A corpus that quietly loses a provision is worse
            # than a coarse one.
            produced = [{
                "id": stem, "parent": stem, "citation": stem,
                "title": heading, "text": clean(" ".join(lines)),
            }]
            print(f"  !! {stem}: no sub-structure matched — kept whole ({len(lines)} lines)")

        for n in produced:
            nodes[n["id"]] = n["text"][:8000]
            meta[n["id"]] = {k: n[k] for k in ("parent", "citation", "title")}
        print(f"  {stem:<14} -> {len(produced):>3} nodes")

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "nodes.json").write_text(json.dumps(nodes, indent=2, ensure_ascii=False))
    (out_dir / "node_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"\n{len(nodes)} sub-article nodes -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
