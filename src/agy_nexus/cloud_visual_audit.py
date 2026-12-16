#!/usr/bin/env python3
"""agy_nexus.cloud_visual_audit — Multimodal Gemini 4 Hydrogen visual screenshot auditor.

Validates 1-6 PNG/WebP screenshots strictly within the active workspace or AGY_BRAIN_DIR
(blocking traversal, symlinks, sensitive filenames, and >8 MB total payloads), enforces the
Gemini API Budget start gate, runs one `generateContent` pass via `cloud_http`, settles spend,
and returns a compact JSON verdict strictly under 4 KB.
"""
from __future__ import annotations

import base64
import contextlib
import errno
import json
import os
from pathlib import Path
import stat
from typing import Any

import agy_nexus.config as cfg
from agy_nexus import cloud_http, gemini_budget as gb, gemini_spend_latch as gsl
from agy_nexus.config import _compact_json
from agy_nexus.error_telemetry import classify_error_category, record_error_event
from agy_nexus.handoff_queue_store import extract_worktree_repo_segment
from agy_nexus.hygiene import is_sensitive_filename
from agy_nexus.praxis_review_bundle import _resolve_praxis_ws

MAX_IMAGES = 6
MAX_TOTAL_IMAGE_BYTES = 8 * 1024 * 1024
AUDIT_WIRE_BYTES = 3900
DEFAULT_VISUAL_MODEL = "gemini-4-hydrogen"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_VERDICTS = ("PASS", "WARN", "FAIL")
_SEVERITIES = ("high", "medium", "low")
_SYSTEM_PROMPT = (
    "You are a senior UI/UX visual QA reviewer. Inspect the provided screenshots for visual defects: "
    "text/element clipping, overlapping components, low contrast/legibility issues, and unwanted or "
    "broken scrollbars. Respond with JSON only: "
    '{"verdict":"PASS|WARN|FAIL","summary":"<=260 chars",'
    '"issues":[{"image":"filename_or_label","severity":"high|medium|low",'
    '"region":"<=80 chars","summary":"<=180 chars","fix_hint":"<=160 chars"}]}'
)


class _AuditError(ValueError):
    """Input or security validation failure carrying a structured wire status code."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status


def _err_json(status: str, message: str, **extra: Any) -> str:
    body: dict[str, Any] = {"ok": False, "status": status, "verdict": status, "issues": [], "cost_usd": 0.0, "error": str(message)[:200]}
    body.update(extra)
    return _compact_json(body)


def _resolve_visual_model_id() -> str:
    return (os.getenv("AGY_CLOUD_VISUAL_AUDIT_MODEL") or os.getenv("AGY_CLOUD_REVIEW_MODEL_HYDROGEN") or DEFAULT_VISUAL_MODEL).strip()


def _parse_image_paths(image_paths: list[str] | str) -> list[str]:
    if isinstance(image_paths, str):
        raw = image_paths.strip()
        if raw.startswith("["):
            try:
                loaded = json.loads(raw)
            except ValueError as exc:
                raise _AuditError("BAD_REQUEST", "Invalid JSON array in image_paths.") from exc
            if not isinstance(loaded, list):
                raise _AuditError("BAD_REQUEST", "image_paths JSON must be a list of paths.")
            seq = loaded
        else:
            seq = [part for part in raw.split(",")] if raw else []
    elif isinstance(image_paths, (list, tuple)):
        seq = list(image_paths)
    else:
        raise _AuditError("BAD_REQUEST", "image_paths must be a list of strings or string.")
    items = [str(x).strip() for x in seq if str(x).strip()]
    if not items or len(items) > MAX_IMAGES:
        raise _AuditError("BAD_REQUEST", f"Expected 1 to {MAX_IMAGES} images, got {len(items)}.")
    return items


def _resolve_brain_root() -> Path | None:
    blocked = {Path("/").resolve(), Path.home().resolve()}
    try:
        cand_brain = Path(os.getenv("AGY_BRAIN_DIR") or str(cfg.AGY_BRAIN_DIR)).expanduser().resolve()
        if cand_brain not in blocked and cand_brain.is_dir():
            return cand_brain
    except OSError:
        return None
    return None


def _resolve_best_effort_project_id(ws_str: str) -> str:
    """Resolve canonical project_id for a workspace path, falling back to worktree/repo slug."""
    clean_ws = str(ws_str or "").strip().rstrip("/")
    if not clean_ws:
        return ""
    with contextlib.suppress(Exception):
        from agy_nexus.sessions import resolve_canonical_project_for_workspace

        canon_pid, _ = resolve_canonical_project_for_workspace(clean_ws)
        if canon_pid:
            return canon_pid
    if wt_seg := extract_worktree_repo_segment(clean_ws):
        return wt_seg
    name = Path(clean_ws).name
    return name if name and not name.startswith(".") else ""


def _resolve_allowed_roots(workspace: str) -> list[Path]:
    brain_root = _resolve_brain_root()
    ws_root: Path | None = None
    try:
        ws_root = _resolve_praxis_ws(workspace)
    except ValueError as exc:
        if (workspace or "").strip() or brain_root is None:
            raise _AuditError("BAD_REQUEST", str(exc)) from exc
    roots = [r for r in (ws_root, brain_root) if r is not None]
    if not roots:
        raise _AuditError("BAD_REQUEST", "No valid workspace or brain directory available.")
    return roots


def _verify_no_symlinks_in_root(cand: Path, root: Path) -> None:
    if cand.is_symlink():
        raise _AuditError("SECURITY_VIOLATION", f"Symlink rejected: {cand.name}")
    if cand.is_relative_to(root):
        cur = root
        for part in cand.relative_to(root).parts:
            cur = cur / part
            if cur.is_symlink():
                raise _AuditError("SECURITY_VIOLATION", f"Symlink component rejected: {part}")
        return
    cur = cand
    while cur.parent != cur:
        if cur.is_symlink():
            raise _AuditError("SECURITY_VIOLATION", f"Symlink component rejected: {cur.name}")
        try:
            if cur.resolve() == root:
                return
        except OSError as exc:
            raise _AuditError("BAD_REQUEST", f"Unable to inspect path: {exc}") from exc
        cur = cur.parent


def _resolve_candidate_path(raw_path: str, roots: list[Path]) -> tuple[Path, Path]:
    if ".." in raw_path.replace("\\", "/").split("/"):
        raise _AuditError("SECURITY_VIOLATION", f"Path traversal rejected: {raw_path}")
    exp = Path(raw_path).expanduser()
    if ".." in exp.parts:
        raise _AuditError("SECURITY_VIOLATION", f"Path traversal rejected: {raw_path}")
    if exp.is_absolute():
        cands = [(exp, r) for r in roots]
    else:
        cands = [(r / exp, r) for r in roots if (r / exp).is_symlink() or (r / exp).exists()]
        if not cands:
            raise _AuditError("BAD_REQUEST", f"Image file not found: {raw_path}")
    for cand, root in cands:
        if cand.is_symlink():
            raise _AuditError("SECURITY_VIOLATION", f"Symlink rejected: {cand.name}")
        try:
            resolved = cand.resolve()
        except OSError as exc:
            raise _AuditError("BAD_REQUEST", f"Invalid image path: {exc}") from exc
        if resolved != root and resolved.is_relative_to(root):
            _verify_no_symlinks_in_root(cand, root)
            return cand, root
    raise _AuditError("SECURITY_VIOLATION", f"Image path outside allowed roots: {raw_path}")


def _detect_image_mime(raw_bytes: bytes) -> str:
    if raw_bytes.startswith(_PNG_MAGIC):
        return "image/png"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    raise _AuditError("BAD_REQUEST", "Invalid image format; only PNG and WebP are supported.")


def _load_validated_images(raw_paths: list[str], roots: list[Path]) -> list[dict[str, str]]:
    loaded: list[dict[str, str]] = []
    total_bytes = 0
    for raw_p in raw_paths:
        target, root = _resolve_candidate_path(raw_p, roots)
        rel_parts = target.relative_to(root).parts if target.is_relative_to(root) else (target.name,)
        if is_sensitive_filename(target.name) or any(is_sensitive_filename(pt) for pt in rel_parts):
            raise _AuditError("SECURITY_VIOLATION", f"Sensitive filename rejected: {target.name}")
        try:
            fd = os.open(str(target), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise _AuditError("SECURITY_VIOLATION", f"Symlink rejected: {target.name}") from exc
            raise _AuditError("BAD_REQUEST", f"Cannot open image {target.name}: {exc.strerror or exc}") from exc
        fh = None
        try:
            fh = os.fdopen(fd, "rb")
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
                raise _AuditError("BAD_REQUEST", f"Empty or non-regular image file: {target.name}")
            if total_bytes + st.st_size > MAX_TOTAL_IMAGE_BYTES:
                raise _AuditError("BAD_REQUEST", "Combined image payload exceeds 8 MB limit.")
            raw_bytes = fh.read(MAX_TOTAL_IMAGE_BYTES + 1)
        finally:
            if fh is not None:
                fh.close()
            else:
                with contextlib.suppress(OSError):
                    os.close(fd)
        total_bytes += len(raw_bytes)
        if total_bytes > MAX_TOTAL_IMAGE_BYTES:
            raise _AuditError("BAD_REQUEST", "Combined image payload exceeds 8 MB limit.")
        loaded.append({"name": target.name, "mime_type": _detect_image_mime(raw_bytes), "b64": base64.b64encode(raw_bytes).decode("ascii")})
    return loaded


def _build_audit_payload(images: list[dict[str, str]], focus: str) -> dict[str, Any]:
    labels = ", ".join(f"{idx + 1}: {img['name']}" for idx, img in enumerate(images))
    prompt = f"Audit {len(images)} screenshot(s) ({labels}) for clipping, overlap, contrast, and unwanted scrollbars."
    if clean_focus := (focus or "").strip()[:400]:
        prompt += f"\nFocus: {clean_focus}"
    parts: list[dict[str, Any]] = [{"text": prompt}, *({"inlineData": {"mimeType": img["mime_type"], "data": img["b64"]}} for img in images)]
    return {
        "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "thinkingConfig": {"thinkingLevel": "MEDIUM"}},
    }


def _post_generate(model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Send one `generateContent` request via `cloud_http` (kept patchable for unit tests)."""
    return cloud_http.post_gemini_generate(model_id, payload)


def _usage_from_response(resp: dict[str, Any]) -> dict[str, int]:
    um = resp.get("usageMetadata") or {}
    return {k: int(um.get(src) or 0) for k, src in (
        ("prompt_tokens", "promptTokenCount"), ("cached_tokens", "cachedContentTokenCount"),
        ("output_tokens", "candidatesTokenCount"), ("thinking_tokens", "thoughtsTokenCount"),
    )}


def _parse_audit_verdict(resp: dict[str, Any]) -> dict[str, Any]:
    text = next(
        (t for cand in (resp.get("candidates") or [])
         if (t := "".join(str(p.get("text") or "") for p in ((cand.get("content") or {}).get("parts") or [])))),
        "",
    )
    try:
        raw = json.loads(text)
    except ValueError:
        raw = {"verdict": "WARN", "summary": text[:260] or "Empty model response.", "issues": []}
    if not isinstance(raw, dict):
        raw = {"verdict": "WARN", "summary": str(raw)[:260], "issues": []}
    verdict = str(raw.get("verdict") or "WARN").strip().upper()
    issues: list[dict[str, str]] = []
    for item in (raw.get("issues") or [])[:16]:
        if isinstance(item, dict):
            sev = str(item.get("severity") or "medium").strip().lower()
            issues.append({
                "image": str(item.get("image") or "")[:120], "severity": sev if sev in _SEVERITIES else "medium",
                "region": str(item.get("region") or "")[:80], "summary": str(item.get("summary") or "")[:180],
                "fix_hint": str(item.get("fix_hint") or "")[:160],
            })
    return {"verdict": verdict if verdict in _VERDICTS else "WARN", "summary": str(raw.get("summary") or "")[:260], "issues": issues}


def _shrink_to_wire(out: dict[str, Any]) -> str:
    wire = _compact_json(out)
    while len(wire.encode("utf-8")) > AUDIT_WIRE_BYTES and out.get("issues"):
        out["issues"].pop()
        out["issues_truncated"] = True
        wire = _compact_json(out)
    for key, lim in (("summary", 120), ("images", 2)):
        if len(wire.encode("utf-8")) > AUDIT_WIRE_BYTES and key in out:
            out[key] = out[key][:lim]
            wire = _compact_json(out)
    return wire


def run_visual_audit(image_paths: list[str] | str, workspace: str = "", focus: str = "") -> str:
    """Audit 1-6 PNG/WebP screenshots with Gemini 4 Hydrogen and return a compact JSON verdict (<4 KB)."""
    if not gb.is_configured():
        return _compact_json({
            "ok": False, "status": "UNCONFIGURED", "verdict": "UNCONFIGURED", "budget_state": "Not Configured",
            "issues": [], "cost_usd": 0.0, "hint": "GEMINI_API_KEY is not set; inspect screenshots directly.",
        })
    err_bg = gb._ledger_path().parent
    try:
        roots = _resolve_allowed_roots(workspace)
        images = _load_validated_images(_parse_image_paths(image_paths), roots)
    except _AuditError as exc:
        cat = "auth_budget_offline" if exc.status == "SECURITY_VIOLATION" else "canceled_interrupted"
        record_error_event("api_visual_audit", cat, status_code=exc.status, detail=str(exc), bg_dir=err_bg)
        return _err_json(exc.status, str(exc))

    brain_root = _resolve_brain_root()
    ws_str = ""
    if roots:
        first_root = roots[0]
        if (workspace or "").strip() or (brain_root is None or first_root != brain_root):
            ws_str = str(first_root)
    pid = _resolve_best_effort_project_id(ws_str)

    gate = gb.acquire_start_gate()
    if not gate.get("ok"):
        out: dict[str, Any] = {
            "ok": False, "status": "BUDGET_LOW", "verdict": "BUDGET_LOW",
            "low_windows": gate.get("low_windows", []), "issues": [], "cost_usd": 0.0,
        }
        if gate.get("spend_cap_reached"):
            out.update({
                "reason": "SPEND_CAP_REACHED",
                "budget_state": "Cap Reached",
                "spend_cap_reached": True,
                "reset_time": gate.get("reset_time", ""),
            })
        return _compact_json(out)
    hold_id, settled = str(gate["hold_id"]), False
    try:
        resp = _post_generate(_resolve_visual_model_id(), _build_audit_payload(images, focus))
        if not isinstance(resp, dict):
            raise ValueError("Invalid non-object generateContent response.")
        micros = gb.settle_spend(
            hold_id, model_key="hydrogen", usage=_usage_from_response(resp),
            project_id=pid, workspace=ws_str,
        )
        settled = True
        return _shrink_to_wire({
            "ok": True, "status": "AUDITED", "model": "hydrogen",
            "images": [img["name"] for img in images], "cost_usd": round(micros / gb.MICROS, 4),
            **_parse_audit_verdict(resp),
        })
    except Exception as exc:
        code, detail, latched = gb.handle_api_http_error(
            exc, source="api_visual_audit", model_key="hydrogen", kind="api_visual_audit", bg_dir=err_bg,
        )
        safe_detail = gsl.redact_error_detail(detail or f"{type(exc).__name__}: {exc}")
        if not latched:
            record_error_event(
                "api_visual_audit", classify_error_category(code, safe_detail),
                model_key="hydrogen", status_code=code, detail=safe_detail, bg_dir=err_bg,
            )
        err_extra = {"reason": "SPEND_CAP_REACHED", "budget_state": "Cap Reached", "spend_cap_reached": True} if latched else {}
        return _err_json("API_ERROR", f"{type(exc).__name__} {code}".strip(), **err_extra)
    finally:
        if not settled:
            with contextlib.suppress(Exception):
                gb.release_hold(hold_id)
