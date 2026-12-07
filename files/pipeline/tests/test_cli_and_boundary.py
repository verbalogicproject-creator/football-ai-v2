"""The CLI contract and the repo's declared boundary.

The boundary tests are the ones worth reading twice: they mechanically enforce the four
promises the package makes about itself, so a future change that quietly breaks one
fails here rather than in someone's compliance review.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kg_rag_pipeline.cli import main

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "fixtures" / "eu-ai-act"


# ── CLI ───────────────────────────────────────────────────────────────────────

def test_declare_reports_the_corpus(capsys):
    code = main(["--json", "declare", "--nodes", str(FIX / "nodes.json"),
                 "--edges", str(FIX / "edges.json"), "--name", "eu-ai-act"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["nodes"] == 12 and out["edges"] == 19


def test_declare_refuses_an_edgeless_corpus(tmp_path, capsys):
    empty = tmp_path / "none.json"
    empty.write_text("[]")
    code = main(["declare", "--nodes", str(FIX / "nodes.json"), "--edges", str(empty)])
    assert code == 3, "bad input must exit 3, never 0"
    assert "refused" in capsys.readouterr().err


def test_query_ranks_and_receipts(tmp_path, capsys):
    db = str(tmp_path / "runs.db")
    code = main(["--json", "query", "--nodes", str(FIX / "nodes.json"),
                 "--edges", str(FIX / "edges.json"), "--task",
                 "What must the Article 53(1)(a) technical documentation contain?",
                 "--limit", "3", "--journal", db])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["hits"]) == 3
    assert out["receipt"]["verified"] is True


def test_rank_then_gate_round_trip(tmp_path, capsys):
    """The two verbs compose: `rank` emits exactly what `gate` consumes."""
    out_file = tmp_path / "rankings.json"
    code = main(["rank", "--nodes", str(FIX / "nodes.json"), "--edges", str(FIX / "edges.json"),
                 "--queries", str(FIX / "queries.json"), "--limit", "5", "--out", str(out_file)])
    assert code == 0
    capsys.readouterr()

    code = main(["--json", "gate", "--base", str(out_file), "--candidate", str(out_file),
                 "--gold", str(FIX / "gold.json"), "--k", "3", "--iterations", "200"])
    # Identical rankings: refused as redundant (1) or undecided (2) — never admitted (0).
    assert code in (1, 2)
    assert json.loads(capsys.readouterr().out)["admitted"] is False


def test_verify_reports_a_clean_chain(tmp_path, capsys):
    db = str(tmp_path / "runs.db")
    main(["query", "--nodes", str(FIX / "nodes.json"), "--edges", str(FIX / "edges.json"),
          "--task", "Article 53", "--limit", "2", "--journal", db])
    capsys.readouterr()
    assert main(["--json", "verify", "--journal", db]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_missing_file_fails_loudly(capsys):
    """Every failure exits through the documented contract, not through a stray SystemExit."""
    assert main(["declare", "--nodes", "/nope.json", "--edges", "/nope.json"]) == 3
    assert "no such file" in capsys.readouterr().err


def test_undecided_never_shares_an_exit_code_with_success():
    from kg_rag_pipeline.admit import EXIT_ADMIT, EXIT_REFUSE, EXIT_UNDECIDED
    from kg_rag_pipeline.cli import EXIT_BAD_INPUT

    assert len({EXIT_ADMIT, EXIT_REFUSE, EXIT_UNDECIDED, EXIT_BAD_INPUT}) == 4


# ── declared boundary ─────────────────────────────────────────────────────────

def _executable_source(path: Path) -> str:
    """Source with docstrings and comments stripped — what the module actually *does*.

    A boundary test must judge code, not prose. Naming `rag_evaluator` in a docstring to
    explain that it is deliberately excluded is exactly the documentation we want; an
    `import` of it is a licence breach. Only the second should fail.
    """
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body.pop(0)          # drop the docstring
    # `ast.unparse` drops comments too, so this is source stripped of all prose.
    return ast.unparse(tree)


def test_rag_evaluator_is_never_imported():
    """It is proprietary and is a dev/CI gate only. Shipping it would be a licence breach."""
    for path in (ROOT / "kg_rag_pipeline").rglob("*.py"):
        assert "rag_evaluator" not in _executable_source(path), (
            f"{path} must not import or reference rag_evaluator in executable code"
        )


def test_the_boundary_test_would_actually_catch_an_import(tmp_path):
    """Guard the guard: a docstring mention passes, a real import fails."""
    ok = tmp_path / "ok.py"
    ok.write_text('"""We never ship rag_evaluator."""\nX = 1\n')
    assert "rag_evaluator" not in _executable_source(ok)

    bad = tmp_path / "bad.py"
    bad.write_text("import rag_evaluator\n")
    assert "rag_evaluator" in _executable_source(bad)


def test_no_runtime_dependencies_are_declared():
    """Invariant 2: the $0/offline floor is a packaging fact, not an aspiration."""
    text = (ROOT / "pyproject.toml").read_text()
    assert "dependencies = []" in text


def test_numpy_is_not_used_anywhere():
    for path in (ROOT / "kg_rag_pipeline").rglob("*.py"):
        assert "numpy" not in path.read_text(encoding="utf-8"), f"{path} must not use numpy"


def test_declared_core_appears_at_most_once():
    """Invariant: exactly one copy, top-level, never nested inside another vendored package."""
    copies = [
        p for p in ROOT.rglob("declared_core")
        if p.is_dir() and not p.is_relative_to(ROOT / "build")
    ]
    assert len(copies) <= 1, f"declared_core must appear once, found: {copies}"
    for copy in copies:
        assert copy.parent == ROOT, f"declared_core must be top-level, found at {copy}"


def test_roman_subpoints_keep_their_parent_letter():
    """A wrong citation is the worst defect a compliance system can ship.

    The splitter emitted `Article 53(1)(i)` for what the regulation calls
    `Article 53(1)(b)(i)` — a different provision, cited authoritatively. Root cause was
    subtle: `(i)` matches the single-letter point pattern (it IS a letter) and never
    reached the roman branch. Disambiguated on context, the way the document does.
    """
    import json

    meta_path = ROOT / "fixtures" / "eu-ai-act-subarticle" / "node_meta.json"
    if not meta_path.exists():
        pytest.skip("sub-article fixture not built")
    meta = json.loads(meta_path.read_text())
    citations = {v["citation"] for v in meta.values()}

    assert "Article 53(1)(b)(i)" in citations
    assert "Article 53(1)(b)(ii)" in citations
    # the wrong forms must be gone
    assert "Article 53(1)(i)" not in citations
    assert "Article 53(1)(ii)" not in citations
    assert "Article 53(1)(i)(ii)" not in citations


def test_every_citation_is_unique():
    """A citation is a legal reference — two nodes sharing one means one is misattributed."""
    import json
    from collections import Counter

    meta_path = ROOT / "fixtures" / "eu-ai-act-subarticle" / "node_meta.json"
    if not meta_path.exists():
        pytest.skip("sub-article fixture not built")
    meta = json.loads(meta_path.read_text())
    dupes = {c: n for c, n in Counter(v["citation"] for v in meta.values()).items() if n > 1}
    assert not dupes, f"colliding citations: {dupes}"


def test_annexes_with_lettered_criteria_are_split():
    """Annex XIII is a flat list of criteria (a)-(g) — no section, no numbered item.

    The section-plus-item rule missed it entirely, collapsing the whole annex to one node
    while Annex XI yielded five. The lawmaker's segmentation is the unit either way.
    """
    import json

    meta_path = ROOT / "fixtures" / "eu-ai-act-subarticle" / "node_meta.json"
    if not meta_path.exists():
        pytest.skip("sub-article fixture not built")
    meta = json.loads(meta_path.read_text())

    xiii = {v["citation"] for v in meta.values() if v["parent"] == "annex-xiii"}
    assert len(xiii) >= 7, f"annex-xiii should split into its lettered criteria, got {xiii}"
    assert "Annex XIII (a)" in xiii
    assert "Annex XIII (g)" in xiii


def test_no_document_collapses_to_a_single_node_unannounced():
    """A whole-document fallback is legitimate but must be rare and visible, not routine."""
    import collections
    import json

    meta_path = ROOT / "fixtures" / "eu-ai-act-subarticle" / "node_meta.json"
    if not meta_path.exists():
        pytest.skip("sub-article fixture not built")
    meta = json.loads(meta_path.read_text())
    per_parent = collections.Counter(v["parent"] for v in meta.values())
    singletons = [p for p, n in per_parent.items() if n == 1]
    assert not singletons, f"these documents did not split at all: {singletons}"
