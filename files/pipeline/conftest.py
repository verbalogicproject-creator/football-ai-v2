"""Make the pipeline and the fleet packages it composes importable from a bare checkout.

Stage 1 composes the fleet in place; `extract-repo` (Stage 2) vendors these into the repo
so a shipped clone needs none of this. Until then, point at the fleet sources — and point
at exactly ONE `declared_core`, because the invariant this project enforces everywhere is
that it appears once. All four fleet copies were verified byte-identical
(tree hash `00793459a4088ae5`, 15 files) on 2026-07-25.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLEET = HERE.parent

for path in (
    HERE,                                # kg_rag_pipeline itself
    FLEET / "declared-engine-ship",      # declared_engine + its vendored declared_core, sqlite3_sag
    FLEET / "NLKE-mud-detection",        # mud_detection (the L7 gate)
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
