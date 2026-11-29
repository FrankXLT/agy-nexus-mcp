"""Installable console-script entrypoints (`agy-visual-matrix`, `agy-check-digest`).

The `scripts/visual_matrix.py` and `scripts/bounded_check.py` files are thin
wrappers around these functions so source checkouts and pip installs behave
identically.
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from .bounded_check import MAX_DIGEST_BYTES, SUPPORTED_RUNNERS, run_bounded_check
from .visual_matrix import DEFAULT_PRESET, run_visual_matrix


def build_visual_matrix_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for the headless visual matrix runner."""
    p = argparse.ArgumentParser(prog="agy-visual-matrix", description="Standalone headless CDP visual matrix runner.")
    p.add_argument("--spec", "--matrix", dest="spec", required=True, help="JSON spec file path or inline JSON.")
    p.add_argument("--preset", "--viewports", dest="preset", default=DEFAULT_PRESET, help="Comma-separated presets or WxH (default: 390,860,1440).")
    p.add_argument("--themes", default=None, help="Comma-separated themes override (e.g. light,dark).")
    p.add_argument("--out-dir", default=None, help="Output directory for captured PNGs.")
    p.add_argument("--prefix", default="vmat", help="Output filename prefix (default: vmat).")
    p.add_argument("--cache-dir", default=None, help="Directory for .visual_matrix_cache.json and cached PNGs.")
    p.add_argument("--no-cache", action="store_true", help="Bypass SHA-256 incremental cache.")
    p.add_argument("--paired", action="store_true", help="Generate side-by-side light+dark __paired.png plates.")
    p.add_argument("--browser-path", default=None, help="Explicit Chrome/Chromium/Edge binary path.")
    p.add_argument("--server-cmd", default=None, help="Optional preview server command to manage.")
    p.add_argument("--health-url", default=None, help="Health-check URL for --server-cmd.")
    p.add_argument("--server-timeout", type=float, default=None, help="Health-check timeout seconds.")
    p.add_argument("--server-cwd", default=None, help="Working directory for server and watch_paths.")
    return p


def visual_matrix_main(argv: list[str] | None = None) -> int:
    """CLI entrypoint: run visual matrix and emit one <2KB compact JSON summary."""
    args = build_visual_matrix_parser().parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.prefix or ""):
        print(json.dumps({"ok": False, "all_passed": False, "failures": [{"check": "invalid_prefix", "measured": str(args.prefix)[:60]}]}))
        return 2
    try:
        summary = run_visual_matrix(
            args.spec,
            preset=args.preset,
            themes=args.themes,
            out_dir=args.out_dir,
            prefix=args.prefix,
            cache_dir=args.cache_dir,
            no_cache=args.no_cache,
            paired=True if args.paired else None,
            browser_path=args.browser_path,
            server_cmd=args.server_cmd,
            health_url=args.health_url,
            server_timeout=args.server_timeout,
            server_cwd=args.server_cwd,
        )
    except (ValueError, OSError, json.JSONDecodeError, re.error) as exc:
        err = {"ok": False, "all_passed": False, "cache_hits": 0, "rendered_count": 0, "failures": [{"check": "invalid_spec", "measured": str(exc)[:180]}], "saved_files": []}
        print(json.dumps(err, separators=(",", ":")))
        return 2
    print(json.dumps(summary, separators=(",", ":")))
    return 0 if summary.get("all_passed") else 1


def build_check_digest_parser(prog: str = "agy-check-digest") -> argparse.ArgumentParser:
    """Build CLI parser for the bounded check digest runner."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description="Run a test/lint/typecheck command and emit a <=1500-byte digest.",
    )
    parser.add_argument("--runner", default="auto", choices=SUPPORTED_RUNNERS, help="Runner parser to use (default: auto).")
    parser.add_argument("--conv-id", default="", help="Optional session conversation ID for scratch logging.")
    parser.add_argument("--log-dir", default=None, help="Fallback log directory when conv_id is absent/invalid.")
    parser.add_argument("--timeout", type=int, default=180, help="Command timeout in seconds (default: 180).")
    parser.add_argument("--max-bytes", type=int, default=MAX_DIGEST_BYTES, help="Digest byte ceiling, capped at 1500 (default: 1500).")
    parser.add_argument("--json", action="store_true", dest="json_mode", help="Emit compact JSON digest.")
    parser.add_argument("cmd", nargs=argparse.REMAINDER, help="Command to execute (optionally preceded by --).")
    return parser


def check_digest_main(argv: list[str] | None = None, prog: str = "agy-check-digest") -> int:
    """Parse CLI arguments, execute bounded check, print digest, return exit code."""
    parser = build_check_digest_parser(prog)
    args = parser.parse_args(argv)
    cmd = list(args.cmd or [])
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if args.max_bytes <= 0:
        parser.error("--max-bytes must be >= 1")
    if not cmd:
        parser.print_usage(sys.stderr)
        return 2
    try:
        result = run_bounded_check(
            cmd=cmd,
            runner=args.runner,
            timeout=args.timeout,
            conv_id=args.conv_id,
            log_dir=args.log_dir,
            max_bytes=args.max_bytes,
            json_mode=args.json_mode,
        )
    except KeyboardInterrupt:
        return 130
    sys.stdout.write(f"{result['digest']}\n")
    return int(result["exit_code"])
