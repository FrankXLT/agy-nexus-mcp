#!/usr/bin/env python3
"""agy_nexus.delta_slices — Delta Transcript Slicing, 64-Line Unicode Terminal Sanitizer, and Git Tree Hashing."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from agy_nexus.config import get_umbrella_roots

# ANSI OSC (\x1b]...BEL or ST), DCS/SOS/PM/APC (\x1b[PX^_]...ST), CSI (\x1b[...final), and short ESC sequences
_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ANSI_DCS_RE = re.compile(r"\x1b[PX^_][^\x1b]*(?:\x1b\\)")
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b(?:[\x20-\x2f]+[\x30-\x7e]|[@-Z\\-_])")
# Strip C0 control bytes (0x00-0x1f) except \t (0x09) and \n (0x0a), plus DEL (0x7f).
# Preserves all valid UTF-8 Unicode (box-drawing, carets, emojis, CJK, math symbols).
_C0_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _collapse_cr_frames(line: str) -> str:
    """Resolve carriage-return progress overwrite frames on a single line."""
    if "\r" not in line:
        return line
    parts = line.split("\r")
    if parts[-1]:
        return parts[-1]
    return next((part for part in reversed(parts) if part), "")


def sanitize_terminal_output(text: str, max_lines: int = 64) -> str:
    """Strip ANSI CSI/OSC sequences, CR progress frames, and C0 controls while preserving UTF-8 and <= max_lines."""
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    cleaned = text.replace("\r\n", "\n")
    cleaned = _ANSI_OSC_RE.sub("", cleaned)
    cleaned = _ANSI_DCS_RE.sub("", cleaned)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    cleaned = "\n".join(_collapse_cr_frames(line) for line in cleaned.split("\n"))
    cleaned = _C0_CONTROL_RE.sub("", cleaned)
    if max_lines <= 0:
        return ""
    lines = cleaned.splitlines()
    if len(lines) <= max_lines:
        return "\n".join(lines)
    if max_lines == 1:
        return lines[-1]
    if max_lines == 2:
        return f"{lines[0]}\n{lines[-1]}"
    if max_lines == 64:
        head_n, tail_n = 24, 39
    else:
        head_n = min(max_lines - 2, max(1, (max_lines - 1) * 24 // 63))
        tail_n = (max_lines - 1) - head_n
    omitted = len(lines) - head_n - tail_n
    tail_slice = lines[-tail_n:] if tail_n > 0 else []
    return "\n".join([*lines[:head_n], f"... [{omitted} terminal lines omitted] ...", *tail_slice])


def _entry_step_index(entry: dict[str, Any], fallback_idx: int) -> int:
    """Extract integer step_index from a transcript JSONL entry, or fall back to sequential index."""
    raw_si = entry.get("step_index")
    if isinstance(raw_si, int) and not isinstance(raw_si, bool):
        return raw_si
    if isinstance(raw_si, str) and raw_si.strip().lstrip("-").isdigit():
        try:
            return int(raw_si.strip())
        except ValueError:
            pass
    return fallback_idx


def _extract_tool_summary(entry: dict[str, Any]) -> list[str]:
    """Return compact list of tool call names/actions from a transcript entry."""
    tc_raw = entry.get("tool_calls", [])
    if not isinstance(tc_raw, list):
        return []
    return [
        str(tc.get("name") or tc.get("toolAction") or "call")
        for tc in tc_raw[:6]
        if isinstance(tc, dict)
    ]


def _extract_error_text(entry: dict[str, Any]) -> str:
    """Normalize string or dict error fields from a transcript step."""
    err = entry.get("error")
    if isinstance(err, dict):
        return str(err.get("message") or err.get("error") or "")
    return str(err or "")


def _format_delta_turn(entry: dict[str, Any], step_idx: int, delta_mode: bool) -> tuple[dict[str, Any] | None, str]:
    """Convert a parsed transcript entry into a sanitized turn dict and optional assistant text."""
    etype = str(entry.get("type") or entry.get("role") or "")
    created_at = entry.get("created_at", "")
    if etype in ("USER_INPUT", "user"):
        content = sanitize_terminal_output(str(entry.get("content") or entry.get("text") or ""), max_lines=64)
        return {"step_index": step_idx, "type": "USER_INPUT", "created_at": created_at, "content": content[:500]}, ""
    if etype in ("PLANNER_RESPONSE", "assistant", "model"):
        content = sanitize_terminal_output(str(entry.get("content") or entry.get("text") or "").strip(), max_lines=64)
        thinking = sanitize_terminal_output(str(entry.get("thinking") or "").strip(), max_lines=64)
        tool_summary = _extract_tool_summary(entry)
        if not (content or thinking or tool_summary):
            return None, ""
        turn_obj: dict[str, Any] = {"step_index": step_idx, "type": "PLANNER_RESPONSE", "created_at": created_at}
        if content:
            turn_obj["content"] = content[:650]
        elif thinking:
            turn_obj["thinking_preview"] = thinking[:250]
        if tool_summary:
            turn_obj["tool_calls"] = tool_summary
        return turn_obj, content
    if not delta_mode:
        return None, ""
    raw_parts = [
        str(entry.get(k) or "") for k in ("output", "stdout", "content", "text")
        if entry.get(k)
    ]
    stderr_txt = str(entry.get("stderr") or "")
    if stderr_txt:
        raw_parts.append(stderr_txt)
    err_txt = _extract_error_text(entry)
    if err_txt and err_txt not in raw_parts:
        raw_parts.append(err_txt)
    sanitized = sanitize_terminal_output("\n".join(raw_parts).strip(), max_lines=64)
    tool_summary = _extract_tool_summary(entry)
    status = str(entry.get("status") or "")
    if not (sanitized or tool_summary or status):
        return None, ""
    turn_obj = {"step_index": step_idx, "type": etype or "EVENT", "created_at": created_at}
    if status:
        turn_obj["status"] = status
    if sanitized:
        turn_obj["content"] = sanitized[:650]
    if tool_summary:
        turn_obj["tool_calls"] = tool_summary
    return turn_obj, ""


def extract_transcript_delta(
    transcript_path: Path | None, last_seen_step: int = -1, turns_cap: int = 12,
) -> dict[str, Any]:
    """Compute latest_step and extract sanitized transcript turns (all steps or step_index > last_seen_step)."""
    delta_mode = last_seen_step >= 0
    empty_result: dict[str, Any] = {
        "delta_mode": delta_mode, "last_seen_step": last_seen_step, "latest_step": -1,
        "new_steps_count": 0, "recent_turns": [], "raw_latest_assistant": "", "error": "",
    }
    if not transcript_path or not transcript_path.is_file():
        return empty_result
    parsed_entries: list[tuple[int, dict[str, Any]]] = []
    latest_step = -1
    try:
        for line in transcript_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except Exception:
                continue
            if not isinstance(entry, dict):
                continue
            fallback_idx = (latest_step + 1) if latest_step >= 0 else 0
            step_idx = _entry_step_index(entry, fallback_idx)
            latest_step = max(latest_step, step_idx)
            parsed_entries.append((step_idx, entry))
    except Exception as exc:
        empty_result["error"] = f"Failed reading transcript: {exc}"
        return empty_result
    selected = [(si, e) for si, e in parsed_entries if si > last_seen_step] if delta_mode else parsed_entries
    recent_turns: list[dict[str, Any]] = []
    raw_latest_assistant = ""
    for step_idx, entry in selected:
        turn_obj, assistant_txt = _format_delta_turn(entry, step_idx, delta_mode)
        if assistant_txt:
            raw_latest_assistant = assistant_txt
        if turn_obj is not None:
            recent_turns.append(turn_obj)
    capped_turns = recent_turns[-max(1, turns_cap):] if turns_cap > 0 else []
    return {
        "delta_mode": delta_mode,
        "last_seen_step": last_seen_step,
        "latest_step": latest_step,
        "new_steps_count": len(selected),
        "recent_turns": capped_turns,
        "raw_latest_assistant": raw_latest_assistant,
        "error": "",
    }


def compute_git_tree_hash(ws_path: Path | None, timeout_s: float = 3.0) -> str:
    """Compute deterministic short SHA-256 hash of HEAD + git status --porcelain + git diff, or '' if unavailable."""
    if not ws_path or not isinstance(ws_path, Path) or not ws_path.is_dir():
        return ""
    try:
        if ws_path.resolve() in get_umbrella_roots():
            return ""
        base_cmd = ["git", "-c", "safe.directory=*"]
        status_proc = subprocess.run(
            [*base_cmd, "status", "--porcelain"],
            cwd=str(ws_path), capture_output=True, text=True, timeout=timeout_s, check=False,
        )
        if status_proc.returncode != 0:
            return ""
        head_proc = subprocess.run(
            [*base_cmd, "rev-parse", "HEAD"],
            cwd=str(ws_path), capture_output=True, text=True, timeout=timeout_s, check=False,
        )
        diff_proc = subprocess.run(
            [*base_cmd, "diff"],
            cwd=str(ws_path), capture_output=True, text=True, timeout=timeout_s, check=False,
        )
        head_val = head_proc.stdout.strip() if head_proc.returncode == 0 else "UNBORN"
        combined = f"HEAD:{head_val}\nSTATUS:{status_proc.stdout}\nDIFF:{diff_proc.stdout}"
        return hashlib.sha256(combined.encode("utf-8", errors="replace")).hexdigest()[:16]
    except (subprocess.TimeoutExpired, OSError, Exception):
        return ""
