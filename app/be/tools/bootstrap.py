"""Utilities for bootstrapping scripts in this package."""

from __future__ import annotations

import sys
from pathlib import Path


def ensure_src_on_path() -> None:
    """Ensure the project `src` directory is available on `sys.path`."""
    src_dir = Path(__file__).resolve().parents[1] / "src"
    src_str = str(src_dir)

    if src_dir.exists() and src_str not in sys.path:
        sys.path.insert(0, src_str)


ensure_src_on_path()
