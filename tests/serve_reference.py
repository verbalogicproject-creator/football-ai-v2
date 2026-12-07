"""Serve the production app at a fixed observation time for pinned browser cases."""
import sys
from pathlib import Path
from unittest.mock import patch

from kg_rag_pipeline.pack_server import serve

workspace, port, *clock = sys.argv[1:]
with patch("kg_rag_pipeline.football_data.utc", return_value=clock[0] if clock else "2026-12-04T16:00:00Z"):
    serve(Path(workspace), int(port))
