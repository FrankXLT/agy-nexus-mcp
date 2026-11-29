#!/usr/bin/env python3
"""
Thin CLI wrapper for agy_nexus.bounded_check (see agy_nexus.cli_entrypoints).

Runs a check command, persists complete raw output to session scratch or fallback
temp storage, prints ONLY the strict <=1500-byte bounded digest to stdout, and
exits with the underlying command exit code.
"""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus.bounded_check import run_bounded_check  # noqa: E402,F401
from agy_nexus.cli_entrypoints import build_check_digest_parser, check_digest_main  # noqa: E402


def _build_parser():
    return build_check_digest_parser(prog="bounded_check.py")


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments, execute bounded check, print digest, return exit code."""
    return check_digest_main(argv, prog="bounded_check.py")


if __name__ == "__main__":
    raise SystemExit(main())
