#!/usr/bin/env python3
"""Check or apply SHA-256 parity between repo agents/*.md and ~/.gemini/config/agents/*.md."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_DIR = REPO_ROOT / "agents"
DEFAULT_TARGET_DIR = Path(os.getenv("AGY_CONFIG_DIR", "").strip() or str(Path.home() / ".gemini/config")).expanduser() / "agents"

try:
    from agy_nexus.role_aliases import (
        ROLE_ALIASES,
        get_role_aliases,
        resolve_canonical_role,
    )
except ImportError:
    src_dir = str(REPO_ROOT / "src")
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    from agy_nexus.role_aliases import (
        ROLE_ALIASES,
        get_role_aliases,
        resolve_canonical_role,
    )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _index_target_by_canonical(target_dir: Path) -> dict[str, list[Path]]:
    """Index existing target_dir/*.md files by resolved canonical role without mutating files."""
    by_canonical: dict[str, list[Path]] = {}
    if not target_dir.is_dir():
        return by_canonical
    for existing in sorted(target_dir.glob("*.md")):
        if existing.name.upper() == "README.MD" or existing.is_symlink():
            continue
        resolved = resolve_canonical_role(existing.stem)
        if resolved in ROLE_ALIASES.values():
            by_canonical.setdefault(resolved, []).append(existing)
    return by_canonical


def _find_legacy_alias_matches(
    src_stem: str,
    canonical_role: str,
    target_dir: Path,
    target_by_canonical: dict[str, list[Path]],
) -> list[Path]:
    """Return existing target_dir alias files matching canonical_role when canonical file is absent."""
    matches: list[Path] = []
    seen_names: set[str] = set()
    candidate_stems: list[str] = []
    for cand in (*get_role_aliases(canonical_role), canonical_role):
        if cand and cand != src_stem and cand not in candidate_stems:
            candidate_stems.append(cand)
    for cand in candidate_stems:
        cand_path = target_dir / f"{cand}.md"
        if not cand_path.is_symlink() and cand_path.is_file() and cand_path.name not in seen_names:
            matches.append(cand_path)
            seen_names.add(cand_path.name)
    for extra_path in target_by_canonical.get(canonical_role, ()):
        if not extra_path.is_symlink() and extra_path.stem != src_stem and extra_path.name not in seen_names:
            matches.append(extra_path)
            seen_names.add(extra_path.name)
    return matches


def check_agent_sync(
    source_dir: Path = DEFAULT_SOURCE_DIR,
    target_dir: Path = DEFAULT_TARGET_DIR,
) -> dict[str, Any]:
    """Compute per-file SHA-256 parity and legacy-alias coverage between repo and global agents."""
    rows: list[dict[str, Any]] = []
    synced = legacy_alias = out_of_sync = missing = 0
    target_by_canonical = _index_target_by_canonical(target_dir)
    if source_dir.is_dir():
        for src in sorted(source_dir.glob("*.md")):
            if src.name.upper() == "README.MD" or src.is_symlink():
                continue
            canonical_role = resolve_canonical_role(src.stem) or src.stem
            dst = target_dir / src.name
            if dst.is_symlink():
                continue
            src_sha = _sha256_file(src)
            matched_aliases: list[Path] = []
            if dst.is_file():
                dst_sha = _sha256_file(dst)
                if src_sha == dst_sha:
                    status = "synced"
                    synced += 1
                else:
                    status = "out_of_sync"
                    out_of_sync += 1
            else:
                matched_aliases = _find_legacy_alias_matches(
                    src.stem, canonical_role, target_dir, target_by_canonical
                )
                if matched_aliases:
                    dst_sha = _sha256_file(matched_aliases[0])
                    status = "legacy_alias"
                    legacy_alias += 1
                else:
                    dst_sha = ""
                    status = "missing"
                    missing += 1
            rows.append({
                "file": src.name,
                "name": src.stem,
                "canonical_role": canonical_role,
                "aliases": list(get_role_aliases(canonical_role)),
                "status": status,
                "alias_present": bool(matched_aliases),
                "matched_legacy_name": matched_aliases[0].stem if matched_aliases else "",
                "matched_legacy_files": [p.name for p in matched_aliases],
                "repo_sha256": src_sha[:12],
                "global_sha256": dst_sha[:12] if dst_sha else "",
            })
    pending = out_of_sync + missing
    if not rows:
        overall = "EMPTY"
    elif pending == 0 and legacy_alias == 0:
        overall = "SYNCED"
    elif pending == 0 and legacy_alias > 0:
        overall = "ALIAS_PRESENT"
    else:
        overall = "PENDING_SYNC"
    return {
        "ok": True,
        "overall_status": overall,
        "total": len(rows),
        "synced_count": synced,
        "legacy_alias_count": legacy_alias,
        "out_of_sync_count": out_of_sync,
        "missing_count": missing,
        "pending_count": pending,
        "agents": rows,
    }


def apply_agent_sync(
    source_dir: Path = DEFAULT_SOURCE_DIR,
    target_dir: Path = DEFAULT_TARGET_DIR,
) -> dict[str, Any]:
    """Explicitly atomically copy tracked repo agents/*.md to target_dir when requested via --apply."""
    if source_dir.resolve() == target_dir.resolve():
        raise ValueError("source_dir and target_dir must not resolve to the same directory")
    target_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for src in sorted(source_dir.glob("*.md")):
        if src.name.upper() == "README.MD" or src.is_symlink():
            continue
        dst = target_dir / src.name
        if dst.is_symlink():
            continue
        if not dst.is_file() or _sha256_file(src) != _sha256_file(dst):
            raw = src.read_bytes()
            fd, tmp_name = tempfile.mkstemp(prefix=f".{src.name}.", dir=str(target_dir))
            try:
                if hasattr(os, "fchmod"):
                    os.fchmod(fd, 0o644)
                with os.fdopen(fd, "wb") as fh:
                    fd = -1
                    fh.write(raw)
                os.replace(tmp_name, dst)
            except Exception:
                if fd >= 0:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            copied.append(src.name)
    report = check_agent_sync(source_dir, target_dir)
    report["copied"] = copied
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Check or apply SHA-256 parity for tracked agents/*.md.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Report SHA-256 parity (never mutates files, exits 0)")
    mode.add_argument("--apply", action="store_true", help="Explicitly sync repo agents/*.md to global agents dir")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--target-dir", type=Path, default=DEFAULT_TARGET_DIR)
    args = parser.parse_args()

    res = apply_agent_sync(args.source_dir, args.target_dir) if args.apply else check_agent_sync(args.source_dir, args.target_dir)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(
            f"Agent Sync Parity: {res['overall_status']} "
            f"({res['synced_count']}/{res['total']} synced, "
            f"{res['legacy_alias_count']} legacy_alias, "
            f"{res['out_of_sync_count']} out_of_sync, "
            f"{res['missing_count']} missing)"
        )
        for item in res["agents"]:
            alias_note = (
                f" alias_present={','.join(item['matched_legacy_files'])}"
                if item.get("alias_present")
                else ""
            )
            print(
                f"  - {item['file']:22s} {item['status']:12s} "
                f"repo={item['repo_sha256']} global={item['global_sha256'] or 'missing'}{alias_note}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
