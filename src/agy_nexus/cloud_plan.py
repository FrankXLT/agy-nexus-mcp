#!/usr/bin/env python3
"""agy_nexus.cloud_plan — Praxis `praxis_cloud_plan` (Carbon Cloud Wave & Symbol Architect).

Single-shot high-thinking Gemini 4 Carbon architecture planner on the user's Gemini API Budget
(zero IDE pool cost). Reads up to 12 workspace-scoped target files (rejecting path traversal,
symlinks, and sensitive files; skipping compiled bundles and binary files), extracts Polyglot
AST symbol outlines + bounded file snippets within a 120K-char prompt ceiling, and returns a
compact wave/symbol plan strictly under 6 KB. Without GEMINI_API_KEY it returns `UNCONFIGURED`.
"""
from __future__ import annotations

import contextlib
import errno
import json
import os
from pathlib import Path
import re
import stat
from typing import Any

from agy_nexus import gemini_budget as gb
from agy_nexus import gemini_spend_latch as gsl
from agy_nexus.cloud_review import _resolve_project_id, _usage_from_response, is_excluded_review_path
from agy_nexus.config import _compact_json
from agy_nexus.error_telemetry import classify_error_category, record_error_event
from agy_nexus.hygiene import is_sensitive_filename
from agy_nexus.polyglot_outline import build_polyglot_outline
from agy_nexus.praxis_review_bundle import _resolve_praxis_ws

MAX_TARGET_FILES = 12
MAX_FILE_BYTES = 120 * 1024
MAX_PROMPT_CHARS = 120_000
PLAN_WIRE_BYTES = 5_800
_BINARY_SAMPLE_BYTES = 4096
_DEFAULT_PLAN_MODEL = "gemini-4-carbon"

_SYSTEM_PROMPT = (
    "You are an elite software architect (Gemini 4 Carbon) producing an execution wave plan. "
    "Group work into cohesive waves (1-2 owned files per surgeon dispatch, <=500L/file, <=100L/function), "
    "preferring hydrogen-surgeon for everyday modules/tests/HTML/CSS and reserving neon-surgeon/argon-surgeon "
    "for intricate SVG/grid geometry or complex concurrency/state machines. Respond with JSON only: "
    '{"summary":"<=320 chars","waves":[{"wave":1,"surgeon_role":"hydrogen-surgeon",'
    '"owned_files":["path"],"target_symbols":["sym"],"invariants":["<=140 chars"],"steps_est":60}],'
    '"risks":["<=180 chars"],"workflow_impacts":["<=180 chars"]}'
)


def _error_payload(status: str, error: str = "", **extra: Any) -> str:
    body: dict[str, Any] = {"ok": False, "status": status, "waves": [], "risks": [], "workflow_impacts": [], "cost_usd": 0.0}
    if error:
        body["error"] = error[:200]
    body.update(extra)
    return _compact_json(body)


def _parse_target_files(target_files: list[str] | str) -> list[str]:
    """Parse list, JSON array string, or CSV target_files and enforce 1..MAX_TARGET_FILES."""
    if isinstance(target_files, (list, tuple)):
        raw_items = [str(x).strip() for x in target_files if x is not None and str(x).strip()]
    elif isinstance(target_files, str):
        s = target_files.strip()
        if not s:
            raw_items = []
        elif s.startswith("["):
            try:
                decoded = json.loads(s)
            except ValueError as exc:
                raise ValueError("target_files JSON array is malformed.") from exc
            if not isinstance(decoded, list):
                raise ValueError("target_files JSON value must be an array of paths.")
            raw_items = [str(x).strip() for x in decoded if x is not None and str(x).strip()]
        else:
            raw_items = [p.strip() for p in s.split(",") if p.strip()]
    else:
        raise ValueError("target_files must be a list of paths, JSON array string, or CSV string.")
    if not raw_items:
        raise ValueError("target_files must include at least 1 file path.")
    if len(raw_items) > MAX_TARGET_FILES:
        raise ValueError(f"target_files exceeds maximum of {MAX_TARGET_FILES} files ({len(raw_items)} provided).")
    return list(dict.fromkeys(raw_items))


def _rel_or_none(path: Path, base: Path) -> Path | None:
    try:
        return path.relative_to(base)
    except ValueError:
        return None


def _resolve_safe_target(ws_root: Path, ws_res: Path, raw_entry: str) -> tuple[str | None, Path | None, tuple[str, str] | None]:
    """Validate target path against traversal, root escape, symlinks, and sensitive names."""
    if "\x00" in raw_entry or not raw_entry.strip():
        return None, None, ("BAD_REQUEST", "Invalid empty or null-byte target path.")
    norm = raw_entry.strip().replace("\\", "/")
    if ".." in [seg for seg in norm.split("/") if seg]:
        return None, None, ("PATH_OUTSIDE_ROOT", f"Path traversal '..' rejected: {raw_entry}")
    cand = Path(raw_entry.strip()).expanduser()
    if cand.is_absolute():
        rel_obj = next((r for b in (ws_root, ws_res) if (r := _rel_or_none(cand, b)) is not None), None)
        if rel_obj is None:
            return None, None, ("PATH_OUTSIDE_ROOT", f"Target path outside workspace root: {raw_entry}")
        rel_parts = [pt for pt in rel_obj.parts if pt not in ("", ".")]
    else:
        rel_parts = [pt for pt in norm.split("/") if pt not in ("", ".")]
    if not rel_parts:
        return None, None, ("BAD_REQUEST", f"Target path points to workspace root: {raw_entry}")
    cur = ws_root
    for pt in rel_parts:
        if is_sensitive_filename(pt):
            return None, None, ("BAD_REQUEST", f"Sensitive filename rejected: {pt}")
        cur = cur / pt
        if cur.is_symlink():
            return None, None, ("BAD_REQUEST", f"Symlink rejected: {'/'.join(rel_parts)}")
    return "/".join(rel_parts), cur, None


def _read_file_context(ws_res: Path, rel: str, fpath: Path) -> tuple[dict[str, Any] | None, str | None, tuple[str, str] | None]:
    """Safely read up to MAX_FILE_BYTES via O_NOFOLLOW and gather Polyglot outline + bounded snippet."""
    if is_excluded_review_path(rel):
        return None, rel, None
    try:
        if not fpath.resolve().is_relative_to(ws_res):
            return None, None, ("PATH_OUTSIDE_ROOT", f"Resolved path escaped workspace root: {rel}")
        fd = os.open(str(fpath), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        return (None, None, ("BAD_REQUEST", f"Symlink rejected: {rel}")) if getattr(exc, "errno", 0) == errno.ELOOP else (None, rel, None)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return None, rel, None
        with os.fdopen(fd, "rb") as fh:
            raw_bytes = fh.read(MAX_FILE_BYTES + 1)
    except OSError:
        return None, rel, None
    if b"\x00" in raw_bytes[:_BINARY_SAMPLE_BYTES]:
        return None, rel, None
    bounded = raw_bytes[:MAX_FILE_BYTES]
    text = bounded.decode("utf-8", errors="replace")
    outline = build_polyglot_outline(fpath, full_text=text, ws_root=ws_res, max_chars=2400, include_callers=False, raw_bytes=bounded)
    return {
        "path": rel,
        "outline": str(outline.get("formatted_outline") or f"# Outline: {rel}"),
        "snippet": text,
        "file_truncated": len(raw_bytes) > MAX_FILE_BYTES,
    }, None, None


def _build_plan_prompt(goal: str, contexts: list[dict[str, Any]], skipped: list[str]) -> tuple[str, bool]:
    """Build combined prompt <= MAX_PROMPT_CHARS, prioritizing Polyglot outlines before file snippets."""
    truncated = any(bool(c.get("file_truncated")) for c in contexts)
    sections = [f"GOAL:\n{goal}"]
    if skipped:
        sections.append("SKIPPED FILES (compiled/binary/missing):\n" + "\n".join(f"- {s}" for s in skipped[:24]))
    header = "\n\n".join(sections) + "\n\nPOLYGLOT SYMBOL OUTLINES:\n"
    outlines, used = [], len(header)
    for ctx in contexts:
        block = f"=== {ctx['path']} ===\n{ctx['outline']}\n"
        if used + len(block) > MAX_PROMPT_CHARS:
            if (avail := max(0, MAX_PROMPT_CHARS - used)) > 32:
                outlines.append(block[:avail])
            truncated = True
            break
        outlines.append(block)
        used += len(block)
    prompt = header + "\n".join(outlines)
    rem, snip_hdr = MAX_PROMPT_CHARS - len(prompt), "\n\nFILE SNIPPETS:\n"
    if contexts and rem > len(snip_hdr) + 64:
        prompt += snip_hdr
        rem -= len(snip_hdr)
        per_file, snips = max(1, rem // len(contexts)), []
        for idx, ctx in enumerate(contexts):
            share, prefix = max(per_file, rem // (len(contexts) - idx)), f"--- {ctx['path']} ---\n"
            if share <= len(prefix) + 8:
                truncated = True
                continue
            body_cap, snip = share - len(prefix) - 1, ctx["snippet"]
            if len(snip) > body_cap:
                snip, truncated = snip[:body_cap], True
            entry = prefix + snip + "\n"
            snips.append(entry)
            rem -= len(entry)
        prompt += "".join(snips)
    elif contexts:
        truncated = True
    if len(prompt) > MAX_PROMPT_CHARS:
        prompt, truncated = prompt[:MAX_PROMPT_CHARS], True
    return prompt, truncated


def _post_generate(model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Delegate generateContent HTTPS request to cloud_http (lazy import for parallel-wave safety)."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", model_id):
        raise ValueError("Invalid cloud plan model id.")
    from agy_nexus.cloud_http import post_gemini_generate
    return post_gemini_generate(model_id, payload)


def _safe_int(val: Any, default: int, lo: int, hi: int) -> int:
    if isinstance(val, bool):
        return default
    try:
        return max(lo, min(hi, int(val)))
    except (TypeError, ValueError):
        return default


def parse_plan_response(resp: dict[str, Any]) -> dict[str, Any]:
    """Extract and clamp Gemini 4 Carbon JSON plan into a bounded structure."""
    text = next(
        (t for cand in (resp.get("candidates") or [])
         if (t := "".join(str(p.get("text") or "") for p in ((cand.get("content") or {}).get("parts") or [])))),
        "",
    )
    try:
        raw = json.loads(text)
        raw = raw if isinstance(raw, dict) else {}
    except ValueError:
        raw = {"summary": text[:320] or "Empty or non-JSON model response.", "waves": [], "risks": [], "workflow_impacts": []}
    waves = [
        {
            "wave": _safe_int(w.get("wave"), idx, 1, 32),
            "surgeon_role": str(w.get("surgeon_role") or "hydrogen-surgeon").strip()[:48],
            "owned_files": [str(x).strip()[:160] for x in (w.get("owned_files") or [])[:12] if str(x).strip()],
            "target_symbols": [str(x).strip()[:120] for x in (w.get("target_symbols") or [])[:12] if str(x).strip()],
            "invariants": [str(x).strip()[:160] for x in (w.get("invariants") or [])[:8] if str(x).strip()],
            "steps_est": _safe_int(w.get("steps_est"), 60, 1, 250),
        }
        for idx, w in enumerate((raw.get("waves") or [])[:8], 1) if isinstance(w, dict)
    ]
    return {
        "waves": waves,
        "risks": [str(x).strip()[:200] for x in (raw.get("risks") or [])[:8] if str(x).strip()],
        "workflow_impacts": [str(x).strip()[:200] for x in (raw.get("workflow_impacts") or [])[:8] if str(x).strip()],
        "summary": str(raw.get("summary") or "").strip()[:360],
    }


def _shrink_plan_to_wire(out: dict[str, Any]) -> str:
    wire = _compact_json(out)
    for key in ("workflow_impacts", "risks", "waves", "skipped_files"):
        while len(wire.encode("utf-8")) > PLAN_WIRE_BYTES and out.get(key):
            out[key].pop()
            if key == "waves":
                out["plan_truncated"] = True
            wire = _compact_json(out)
        if key == "risks" and len(wire.encode("utf-8")) > PLAN_WIRE_BYTES and len(str(out.get("summary") or "")) > 140:
            out["summary"] = str(out["summary"])[:140]
            wire = _compact_json(out)
    return wire


def run_cloud_plan(goal: str, workspace: str = "", target_files: list[str] | str = "") -> str:
    """Execute Gemini 4 Carbon high-thinking wave/symbol architecture plan (< 6 KB)."""
    if not gb.is_configured():
        return _error_payload("UNCONFIGURED", budget_state="Not Configured", hint="GEMINI_API_KEY is not set; plan locally with Polyglot/argon-architect.")
    clean_goal = goal.strip() if isinstance(goal, str) else ""
    if not clean_goal:
        return _error_payload("BAD_REQUEST", "goal must be a non-empty string.")
    err_bg = gb._ledger_path().parent
    try:
        ws_root, parsed_targets = _resolve_praxis_ws(workspace), _parse_target_files(target_files)
    except ValueError as exc:
        record_error_event("api_cloud_plan", "auth_budget_offline", detail=str(exc), bg_dir=err_bg)
        return _error_payload("BAD_REQUEST", str(exc))

    ws_res, contexts, skipped = ws_root.resolve(), [], []
    for raw_entry in parsed_targets:
        rel, fpath, err = _resolve_safe_target(ws_root, ws_res, raw_entry)
        if err:
            return _error_payload(err[0], err[1])
        assert rel is not None and fpath is not None
        ctx, skip_rel, read_err = _read_file_context(ws_res, rel, fpath)
        if read_err:
            return _error_payload(read_err[0], read_err[1])
        if skip_rel:
            skipped.append(skip_rel)
        elif ctx is not None:
            contexts.append(ctx)

    prompt, prompt_truncated = _build_plan_prompt(clean_goal, contexts, skipped)
    gate = gb.acquire_start_gate()
    if not gate.get("ok"):
        extra: dict[str, Any] = {"low_windows": gate.get("low_windows", [])}
        if gate.get("spend_cap_reached"):
            extra.update({
                "reason": "SPEND_CAP_REACHED",
                "budget_state": "Cap Reached",
                "spend_cap_reached": True,
                "reset_time": gate.get("reset_time", ""),
            })
        return _error_payload("BUDGET_LOW", **extra)
    hold_id, settled = str(gate["hold_id"]), False
    model_id = (os.getenv("AGY_CLOUD_PLAN_MODEL") or os.getenv("AGY_CLOUD_REVIEW_MODEL_CARBON") or _DEFAULT_PLAN_MODEL).strip()
    payload = {
        "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "thinkingConfig": {"thinkingLevel": "HIGH"}},
    }
    try:
        resp = _post_generate(model_id, payload)
        if not isinstance(resp, dict):
            raise ValueError("Invalid non-object generateContent response.")
        micros = gb.settle_spend(
            hold_id,
            model_key="carbon",
            usage=_usage_from_response(resp),
            kind="api_cloud_plan",
            project_id=_resolve_project_id(ws_root),
            workspace=str(ws_root),
        )
        settled = True
    except Exception as exc:
        code, detail, latched = gb.handle_api_http_error(
            exc, source="api_cloud_plan", model_key="carbon", kind="api_cloud_plan", bg_dir=err_bg,
        )
        safe_detail = gsl.redact_error_detail(detail or f"{type(exc).__name__}: {exc}")
        if not latched:
            record_error_event(
                "api_cloud_plan", classify_error_category(code, safe_detail),
                model_key="carbon", status_code=code, detail=safe_detail, bg_dir=err_bg,
            )
        err_extra = {"reason": "SPEND_CAP_REACHED", "budget_state": "Cap Reached", "spend_cap_reached": True} if latched else {}
        return _error_payload("API_ERROR", f"{type(exc).__name__} {code}".strip(), **err_extra)
    finally:
        if not settled:
            with contextlib.suppress(Exception):
                gb.release_hold(hold_id)
    return _shrink_plan_to_wire({
        "ok": True, "status": "PLANNED", "model": "carbon", "files_analyzed": len(contexts),
        "skipped_files": skipped, "prompt_truncated": prompt_truncated,
        **parse_plan_response(resp), "cost_usd": round(micros / gb.MICROS, 4),
    })
