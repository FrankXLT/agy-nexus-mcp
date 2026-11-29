#!/usr/bin/env python3
"""Thin CLI wrapper for agy_nexus.visual_matrix (see agy_nexus.cli_entrypoints)."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus.cli_entrypoints import (  # noqa: E402
    build_visual_matrix_parser as build_parser,
    visual_matrix_main as main,
)

__all__ = ["build_parser", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
