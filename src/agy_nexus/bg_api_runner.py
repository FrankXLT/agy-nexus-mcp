#!/usr/bin/env python3
"""agy_nexus.bg_api_runner — Bounded Host-Companion Background API Run executor.

Executes bounded `surgical`, `docs`, or `verify` tasks directly against the metered
two-window Gemini API Budget (`gemini-4-hydrogen` default, optional `gemini-4-carbon`),
enforcing clean git bounds, path/symlink/secret hygiene, <= 6 targets, <= 64 KB patches,
and atomic file replacement with 0600 job metadata persistence.
"""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any, Callable, Iterator
import urllib.request
import uuid

from agy_nexus import cloud_http, config as cfg, gemini_budget as gb, gemini_key, gemini_spend_latch as gsl, git_bounds, launcher_capability as lc
from agy_nexus.error_telemetry import classify_error_category, record_error_event
from agy_nexus.file_lock import safe_fchmod
from agy_nexus.handoff_queue_store import extract_worktree_repo_segment
from agy_nexus.hygiene import is_sensitive_filename, scrub_nxl_tokens

ALLOWED_TASK_KINDS = frozenset({"surgical", "docs", "verify"})
MODEL_IDS: dict[str, str] = {"hydrogen": "gemini-4-hydrogen", "carbon": "gemini-4-carbon"}
THINKING_LEVELS: dict[str, str] = {"hydrogen": "MEDIUM", "carbon": "HIGH"}
MAX_TARGET_FILES = 6
MAX_PATCH_BYTES = 65_536
MAX_FILE_READ_BYTES = 131_072
MAX_PROMPT_CHARS = 120_000
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,32}$")
_FORBIDDEN_OP_RE = re.compile(
    r"\b(?:git\s+push|publish|git\s+reset\s+--hard|git\s+clean\s+-[a-z]*f"
    r"|git\s+branch\s+-D|git\s+checkout\s+--|git\s+rebase|git\s+filter-branch|rm\s+-rf)\b",
    re.I,
)
_SYSTEM_PROMPT = (
    "You are a bounded background code assistant. Operate ONLY on the provided target files. "
    "Never suggest git push, publishing, or destructive git operations. Respond with JSON only: "
    '{"summary":"<=400 chars","edits":[{"path":"rel/path","old_text":"exact text","new_text":"replacement"}],'
    '"findings":["optional concise note"]}'
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_key_from_env_files() -> str:
    return gemini_key.read_key_from_env_files()


def _resolve_gemini_api_key() -> tuple[str, bool]:
    """Return (api_key, from_env) in memory only; never logs or persists the key."""
    return gemini_key.resolve_gemini_api_key()


@contextlib.contextmanager
def _in_memory_gemini_env(api_key: str, from_env: bool) -> Iterator[None]:
    """Temporarily expose GEMINI_API_KEY in-process for budget/HTTP helpers if loaded from secrets.env."""
    with gemini_key.in_memory_gemini_env(api_key, from_env):
        yield


def _resolve_model(raw_model: Any) -> tuple[str, str] | None:
    s = str(raw_model or "hydrogen").strip().lower()
    if s in ("", "hydrogen", "gemini-4-hydrogen"):
        return "hydrogen", (os.getenv("AGY_BG_API_MODEL_HYDROGEN") or MODEL_IDS["hydrogen"]).strip()
    if s in ("carbon", "gemini-4-carbon"):
        return "carbon", (os.getenv("AGY_BG_API_MODEL_CARBON") or MODEL_IDS["carbon"]).strip()
    return None


def _run_git(ws_root: Path, args: list[str], timeout: float = 5.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(ws_root), *args],
        capture_output=True, text=True, timeout=timeout, check=False,
    )


def _validate_target_path(ws_root: Path, raw_entry: str) -> tuple[str | None, Path | None, dict[str, Any] | None]:
    rel_raw = str(raw_entry or "").strip().replace("\\", "/")
    if not rel_raw or "\x00" in rel_raw:
        return None, None, {"ok": False, "status": "BAD_REQUEST", "error": "Empty or invalid target file path."}
    p_rel = Path(rel_raw)
    if p_rel.is_absolute() or rel_raw.startswith("/") or ".." in p_rel.parts:
        return None, None, {"ok": False, "status": "PATH_FORBIDDEN", "error": f"Path traversal or absolute path blocked: {rel_raw!r}"}
    parts = [pt for pt in p_rel.parts if pt not in ("", ".")]
    if not parts or ".git" in parts:
        return None, None, {"ok": False, "status": "PATH_FORBIDDEN", "error": f"Forbidden target path: {rel_raw!r}"}
    for pt in parts:
        if is_sensitive_filename(pt):
            return None, None, {"ok": False, "status": "SENSITIVE_FILE", "error": f"Sensitive target file blocked: {rel_raw!r}"}
    cur = ws_root
    for pt in parts:
        cur = cur / pt
        if cur.is_symlink():
            return None, None, {"ok": False, "status": "SYMLINK_FORBIDDEN", "error": f"Symlink target blocked: {rel_raw!r}"}
    try:
        resolved = cur.resolve()
    except OSError as exc:
        return None, None, {"ok": False, "status": "BAD_REQUEST", "error": f"Unresolvable target {rel_raw!r}: {exc}"}
    if not resolved.is_relative_to(ws_root) or resolved == ws_root:
        return None, None, {"ok": False, "status": "PATH_FORBIDDEN", "error": f"Target escapes workspace: {rel_raw!r}"}
    if is_sensitive_filename(resolved.name):
        return None, None, {"ok": False, "status": "SENSITIVE_FILE", "error": f"Sensitive target file blocked: {rel_raw!r}"}
    if resolved.exists() and not resolved.is_file():
        return None, None, {"ok": False, "status": "BAD_REQUEST", "error": f"Target is not a regular file: {rel_raw!r}"}
    return "/".join(parts), resolved, None


def _parse_target_list(raw_targets: Any) -> tuple[list[str], dict[str, Any] | None]:
    if raw_targets is None or raw_targets == "":
        items: list[str] = []
    elif isinstance(raw_targets, str):
        items = [x.strip() for x in raw_targets.split(",") if x.strip()]
    elif isinstance(raw_targets, list):
        items = [str(x).strip() for x in raw_targets if str(x).strip()]
    else:
        return [], {"ok": False, "status": "BAD_REQUEST", "error": "target_files must be a list or comma-separated string."}
    if len(items) > MAX_TARGET_FILES:
        return [], {"ok": False, "status": "TARGET_LIMIT_EXCEEDED", "error": f"Too many target files ({len(items)} > {MAX_TARGET_FILES})."}
    return items, None


def _validate_targets(ws_root: Path, raw_targets: Any) -> tuple[list[str], list[Path], dict[str, Any] | None]:
    items, parse_err = _parse_target_list(raw_targets)
    if parse_err:
        return [], [], parse_err
    rels: list[str] = []
    paths: list[Path] = []
    seen: set[str] = set()
    for item in items:
        rel, fpath, err = _validate_target_path(ws_root, item)
        if err:
            return [], [], err
        assert rel is not None and fpath is not None
        if rel not in seen:
            seen.add(rel)
            rels.append(rel)
            paths.append(fpath)
    return rels, paths, None


def _validate_request_bounds(payload: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Validate bounded task_kind, forbidden ops, prompt, model, workspace_path, and target count."""
    if not isinstance(payload, dict):
        return None, {"ok": False, "status": "BAD_REQUEST", "error": "Payload must be a JSON object."}
    task_kind = str(payload.get("task_kind") or "").strip().lower()
    if task_kind not in ALLOWED_TASK_KINDS:
        return None, {"ok": False, "status": "INELIGIBLE", "error": f"Unsupported task_kind {task_kind!r}; expected surgical, docs, or verify."}
    if payload.get("allow_chained_publish") or payload.get("publish") or payload.get("push"):
        return None, {"ok": False, "status": "FORBIDDEN_OP", "error": "git push and publish operations are strictly forbidden."}
    prompt = str(payload.get("prompt") or payload.get("notes") or payload.get("goal") or payload.get("instruction") or "").strip()
    if not prompt or len(prompt) > MAX_PROMPT_CHARS:
        return None, {"ok": False, "status": "BAD_REQUEST", "error": "prompt must be a non-empty string within bounds."}
    if _FORBIDDEN_OP_RE.search(prompt):
        return None, {"ok": False, "status": "FORBIDDEN_OP", "error": "Prompt requests forbidden git push, publish, or destructive git action."}
    model_pair = _resolve_model(payload.get("model") or payload.get("model_key"))
    if model_pair is None:
        return None, {"ok": False, "status": "BAD_REQUEST", "error": "Unsupported model; use gemini-4-hydrogen or gemini-4-carbon."}
    ws_raw = str(payload.get("workspace_path") or payload.get("workspace") or "").strip()
    if not ws_raw:
        return None, {"ok": False, "status": "BAD_REQUEST", "error": "workspace_path is required."}
    targets, tgt_err = _parse_target_list(payload.get("target_files"))
    if tgt_err:
        return None, tgt_err
    return {"task_kind": task_kind, "prompt": prompt, "model_pair": model_pair, "ws_raw": ws_raw, "targets": targets}, None


def _preflight_request(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    base, err = _validate_request_bounds(payload)
    if err or base is None:
        return None, err
    task_kind, prompt, model_pair, ws_raw = base["task_kind"], base["prompt"], base["model_pair"], base["ws_raw"]
    ws_cand = Path(ws_raw).expanduser()
    if ws_cand.is_symlink() or not ws_cand.is_dir():
        return None, {"ok": False, "status": "BAD_REQUEST", "error": f"Invalid workspace directory: {ws_raw!r}"}
    ws_root = ws_cand.resolve()
    if _run_git(ws_root, ["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return None, {"ok": False, "status": "NOT_A_GIT_REPO", "error": "workspace_path must be inside a git repository."}
    allow_dirty = bool(payload.get("allow_dirty", False))
    st_proc = _run_git(ws_root, ["status", "--porcelain"])
    if st_proc.returncode != 0:
        return None, {"ok": False, "status": "GIT_ERROR", "error": st_proc.stderr.strip() or "git status failed."}
    if st_proc.stdout.strip() and not allow_dirty:
        return None, {"ok": False, "status": "DIRTY_WORKTREE", "error": "Git working tree is dirty; pass allow_dirty=True to override."}
    rels, paths, tgt_err = _validate_targets(ws_root, payload.get("target_files"))
    if tgt_err:
        return None, tgt_err
    raw_cap = payload.get("max_patch_bytes")
    try:
        max_patch = MAX_PATCH_BYTES if raw_cap is None else max(1, min(MAX_PATCH_BYTES, int(raw_cap)))
    except (TypeError, ValueError):
        return None, {"ok": False, "status": "BAD_REQUEST", "error": "max_patch_bytes must be an integer."}
    head_before = git_bounds.capture_head_sha(str(ws_root))
    bounds_before = git_bounds.compute_authored_git_bounds(str(ws_root), head_sha_before=head_before, head_sha_after=head_before)
    return {
        "task_kind": task_kind, "prompt": prompt, "model_key": model_pair[0], "model_id": model_pair[1],
        "ws_root": ws_root, "rel_targets": rels, "target_paths": paths, "max_patch_bytes": max_patch,
        "head_before": head_before, "bounds_before": bounds_before,
        "quota_info": payload.get("quota_info") if isinstance(payload.get("quota_info"), dict) else None,
    }, None


def _build_api_payload(ctx: dict[str, Any]) -> dict[str, Any]:
    blocks: list[str] = [f"TASK_KIND: {ctx['task_kind']}", f"INSTRUCTION:\n{ctx['prompt']}", f"ALLOWED_TARGETS: {ctx['rel_targets']}"]
    for rel, fpath in zip(ctx["rel_targets"], ctx["target_paths"]):
        blocks.append(f"--- FILE: {rel} ---\n{fpath.read_bytes()[:MAX_FILE_READ_BYTES].decode('utf-8', errors='replace')}" if fpath.is_file() else f"--- FILE (new): {rel} ---")
    return {
        "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": "\n\n".join(blocks)[:MAX_PROMPT_CHARS]}]}],
        "generationConfig": {"responseMimeType": "application/json", "thinkingConfig": {"thinkingLevel": THINKING_LEVELS[ctx["model_key"]]}},
    }


def _usage_from_response(resp: dict[str, Any]) -> dict[str, int]:
    um = resp.get("usageMetadata") or {}
    return {"prompt_tokens": int(um.get("promptTokenCount") or 0), "cached_tokens": int(um.get("cachedContentTokenCount") or 0), "output_tokens": int(um.get("candidatesTokenCount") or 0), "thinking_tokens": int(um.get("thoughtsTokenCount") or 0)}


def _parse_model_output(resp: dict[str, Any]) -> tuple[str, list[dict[str, str]], list[str]]:
    text = next((t for cand in (resp.get("candidates") or []) if (t := "".join(str(p.get("text") or "") for p in ((cand.get("content") or {}).get("parts") or [])))), "")
    try:
        parsed = json.loads(text) if text.strip() else {}
    except ValueError:
        return text.strip()[:400], [], []
    if not isinstance(parsed, dict):
        return str(parsed)[:400], [], []
    summary = str(parsed.get("summary") or "")[:400]
    findings = [str(x)[:240] for x in (parsed.get("findings") or [])[:12] if str(x).strip()]
    edits = [{"path": str(it.get("path") or "").strip().replace("\\", "/"), "old_text": str(it.get("old_text") or ""), "new_text": str(it.get("new_text") or "")} for it in (parsed.get("edits") or []) if isinstance(it, dict)]
    return summary, edits, findings


def _atomic_write_file(fpath: Path, text: str, mode: int, *, dir_mode: int | None = None) -> None:
    """Atomically write `text` to `fpath` with explicit permissions, refusing symlinks."""
    if fpath.is_symlink():
        raise OSError(errno.ELOOP, f"Refusing to write symlink target: {fpath.name}")
    fpath.parent.mkdir(parents=True, exist_ok=True, **({"mode": dir_mode} if dir_mode is not None else {}))
    fd, tmp = tempfile.mkstemp(prefix=f".{fpath.name}.", suffix=".tmp", dir=str(fpath.parent))
    closed = False
    try:
        safe_fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            closed = True
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, fpath)
    finally:
        if not closed:
            with contextlib.suppress(OSError):
                os.close(fd)
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def _validate_and_apply_edits(
    ws_root: Path, rel_targets: list[str], edits: list[dict[str, str]], max_patch_bytes: int,
) -> tuple[list[str], int, dict[str, Any] | None]:
    allowed = set(rel_targets)
    staged: dict[str, str] = {}
    patch_bytes = 0
    for edit in edits:
        rel, fpath, err = _validate_target_path(ws_root, edit["path"])
        if err:
            return [], patch_bytes, {"ok": False, "status": "EDIT_REJECTED", "error": err["error"]}
        assert rel is not None and fpath is not None
        if rel not in allowed:
            return [], patch_bytes, {"ok": False, "status": "EDIT_REJECTED", "error": f"Edit target {rel!r} not in allowed target_files."}
        old_t, new_t = edit["old_text"], edit["new_text"]
        patch_bytes += len(old_t.encode("utf-8")) + len(new_t.encode("utf-8"))
        if patch_bytes > max_patch_bytes:
            return [], patch_bytes, {"ok": False, "status": "PATCH_TOO_LARGE", "error": f"Patch size {patch_bytes} exceeds cap {max_patch_bytes} bytes."}
        cur_text = staged[rel] if rel in staged else (fpath.read_text(encoding="utf-8") if fpath.exists() else "")
        if not old_t:
            if cur_text:
                return [], patch_bytes, {"ok": False, "status": "EDIT_REJECTED", "error": f"Empty old_text rejected for non-empty file {rel!r}."}
            staged[rel] = new_t
        else:
            cnt = cur_text.count(old_t)
            if cnt != 1:
                return [], patch_bytes, {"ok": False, "status": "EDIT_REJECTED", "error": f"old_text matched {cnt} times in {rel!r} (expected 1)."}
            staged[rel] = cur_text.replace(old_t, new_t, 1)
    applied: list[str] = []
    for rel, content in staged.items():
        fpath = ws_root / rel
        mode = fpath.stat().st_mode & 0o777 if fpath.exists() else 0o644
        _atomic_write_file(fpath, content, mode)
        applied.append(rel)
    return applied, patch_bytes, None


def _write_job_metadata_600(bg_dir: Path, job_id: str, data: dict[str, Any]) -> Path:
    meta_path = bg_dir / f"bg-api-{job_id}.json"
    _atomic_write_file(meta_path, json.dumps(scrub_nxl_tokens(data), indent=2), 0o600, dir_mode=0o700)
    return meta_path


def _resolve_job_id(payload: dict[str, Any]) -> str:
    raw = str(payload.get("job_id") or "").strip() if isinstance(payload, dict) else ""
    return raw if _JOB_ID_RE.fullmatch(raw) else uuid.uuid4().hex[:12]


def _attach_scope_fields(dest: dict[str, Any], payload: Any) -> None:
    if isinstance(payload, dict):
        for opt_k in ("project_id", "handoff_id", "wave_label"):
            if val := str(payload.get(opt_k) or "").strip():
                dest[opt_k] = val


def _resolve_spend_project_id(payload: Any, ws_str: str) -> str:
    """Resolve explicit project_id, canonical workspace project, or worktree/repo slug."""
    if isinstance(payload, dict) and (explicit := str(payload.get("project_id") or "").strip()):
        return explicit
    clean_ws = str(ws_str or "").strip().rstrip("/")
    if not clean_ws:
        return ""
    hint = str(payload.get("project_name") or "").strip() if isinstance(payload, dict) else ""
    with contextlib.suppress(Exception):
        from agy_nexus.sessions import resolve_canonical_project_for_workspace

        canon_pid, _ = resolve_canonical_project_for_workspace(clean_ws, hint)
        if canon_pid:
            return canon_pid
    if wt_seg := extract_worktree_repo_segment(clean_ws):
        return wt_seg
    name = Path(clean_ws).name
    return name if name and not name.startswith(".") else ""


def _persist_early_failure(
    eff_bg: Path, job_id: str, created_at: str, payload: Any, err_res: dict[str, Any],
) -> dict[str, Any]:
    """Persist terminal failure metadata if an explicit job_id or queued file exists."""
    raw_jid = str(payload.get("job_id") or "").strip() if isinstance(payload, dict) else ""
    if not (_JOB_ID_RE.fullmatch(raw_jid) or (eff_bg / f"bg-api-{job_id}.json").is_file()):
        return err_res
    ws_raw = str(payload.get("workspace_path") or payload.get("workspace") or "").strip() if isinstance(payload, dict) else ""
    record: dict[str, Any] = {**err_res, "job_id": job_id, "workspace_path": ws_raw, "created_at": created_at, "finished_at": _utc_now_iso()}
    if isinstance(payload, dict) and (tk := str(payload.get("task_kind") or "").strip().lower()):
        record["task_kind"] = tk
    _attach_scope_fields(record, payload)
    record["metadata_path"] = str(_write_job_metadata_600(eff_bg, job_id, record))
    return record


def execute_background_api_run(
    payload: dict[str, Any],
    *,
    post_fn: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    bg_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute a bounded `surgical`, `docs`, or `verify` task on the metered Gemini API Budget."""
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR)
    job_id = _resolve_job_id(payload)
    created_at = (str(payload.get("created_at") or "").strip() if isinstance(payload, dict) else "") or _utc_now_iso()
    api_key, from_env = _resolve_gemini_api_key()
    if not api_key:
        return _persist_early_failure(eff_bg, job_id, created_at, payload, {"ok": False, "status": "UNCONFIGURED", "budget_state": "Not Configured", "error": "GEMINI_API_KEY is not configured."})
    ctx, pre_err = _preflight_request(payload)
    if pre_err or ctx is None:
        return _persist_early_failure(eff_bg, job_id, created_at, payload, pre_err or {"ok": False, "status": "BAD_REQUEST", "error": "Invalid request."})

    caller = post_fn or cloud_http.post_gemini_generate
    with _in_memory_gemini_env(api_key, from_env):
        gate = gb.acquire_start_gate(quota_info=ctx["quota_info"], bg_dir=eff_bg)
        if not gate.get("ok"):
            cap = bool(gate.get("spend_cap_reached"))
            gate_err: dict[str, Any] = {
                "ok": False, "status": str(gate.get("status") or "BUDGET_LOW"),
                "low_windows": gate.get("low_windows", []), "windows": gate.get("windows", {}),
                "error": "Gemini API monthly spend cap reached; route to Gemini IDE Pool." if cap else "Gemini API Budget headroom below $1.00 or unconfigured.",
            }
            if cap:
                gate_err.update({"spend_cap_reached": True, "budget_state": str(gate.get("budget_state") or "Cap Reached"), "reason": str(gate.get("reason") or "SPEND_CAP_REACHED")})
            return _persist_early_failure(eff_bg, job_id, created_at, payload, gate_err)
        hold_id, settled, micros = str(gate["hold_id"]), False, 0
        usage: dict[str, int] = {"prompt_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "thinking_tokens": 0}
        summary, findings, applied_files, patch_bytes = "", [], [], 0
        status, ok, err_msg, latched = "COMPLETED", True, "", False
        try:
            resp = caller(ctx["model_id"], _build_api_payload(ctx))
            if not isinstance(resp, dict):
                raise ValueError("Invalid non-object generateContent response.")
            usage = _usage_from_response(resp)
            ws_raw = str(payload.get("workspace_path") or payload.get("workspace") or "").strip() if isinstance(payload, dict) else ""
            ws_str = str(ctx.get("ws_root") or ws_raw or "")
            pid = _resolve_spend_project_id(payload, ws_str)
            micros = int(gb.settle_spend(
                hold_id, model_key=ctx["model_key"], usage=usage,
                kind=f"bg_api_{ctx['task_kind']}", bg_dir=eff_bg,
                project_id=pid, workspace=ws_str,
            ))
            settled = True
            summary, edits, findings = _parse_model_output(resp)
            if ctx["task_kind"] in ("surgical", "docs") and edits:
                applied_files, patch_bytes, edit_err = _validate_and_apply_edits(ctx["ws_root"], ctx["rel_targets"], edits, ctx["max_patch_bytes"])
                if edit_err:
                    ok, status, err_msg = False, str(edit_err["status"]), str(edit_err["error"])
        except Exception as exc:
            code, detail, latched = gb.handle_api_http_error(exc, source="bg_api_run", model_key=ctx["model_key"], kind=f"bg_api_{ctx['task_kind']}", bg_dir=eff_bg, api_key=api_key)
            raw_err = gsl.redact_error_detail(detail or f"{type(exc).__name__}: {exc}", api_key=api_key)[:240]
            ok, status, err_msg = False, "API_ERROR", raw_err
            if not latched:
                with contextlib.suppress(Exception):
                    record_error_event("bg_api_run", classify_error_category(code, raw_err), model_key=ctx["model_key"], status_code=code, detail=raw_err, bg_dir=eff_bg)
        finally:
            if not settled:
                with contextlib.suppress(Exception):
                    gb.release_hold(hold_id, bg_dir=eff_bg)

    head_after = git_bounds.capture_head_sha(str(ctx["ws_root"]))
    bounds_after = git_bounds.compute_authored_git_bounds(str(ctx["ws_root"]), head_sha_before=ctx["head_before"], head_sha_after=head_after)
    result: dict[str, Any] = {
        "ok": ok, "job_id": job_id, "status": status, "task_kind": ctx["task_kind"],
        "model_key": ctx["model_key"], "model_id": ctx["model_id"], "workspace_path": str(ctx["ws_root"]),
        "target_files": ctx["rel_targets"], "applied_files": applied_files, "patch_bytes": patch_bytes,
        "summary": summary, "findings": findings, "usage": usage,
        "cost_micros": micros, "cost_usd": round(micros / gb.MICROS, 6),
        "git_bounds_before": ctx["bounds_before"], "git_bounds_after": bounds_after,
        "created_at": created_at, "finished_at": _utc_now_iso(),
    }
    _attach_scope_fields(result, payload)
    if err_msg:
        result["error"] = err_msg
    if latched:
        result["spend_cap_reached"] = True
    result["metadata_path"] = str(_write_job_metadata_600(eff_bg, job_id, result))
    return result


def dispatch_background_api_run(
    payload: dict[str, Any], *, bg_dir: str | Path | None = None,
    post_bridge_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None, timeout: float = 30.0,
) -> dict[str, Any]:
    """Validate launcher capability and Gemini API Budget headroom, then POST background_api_run to host bridge."""
    if not lc.launcher_api_capable():
        return {"ok": False, "status": "LAUNCHER_CAPABILITY_MISSING", "error": "Agy Launcher /health does not advertise 'background_api_run' capability."}
    base, err = _validate_request_bounds(payload)
    if err or base is None:
        return err or {"ok": False, "status": "BAD_REQUEST", "error": "Invalid request."}
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR)
    q_info = payload.get("quota_info") if isinstance(payload.get("quota_info"), dict) else None
    api_key, from_env = _resolve_gemini_api_key()
    with (_in_memory_gemini_env(api_key, from_env) if api_key else contextlib.nullcontext()):
        budget = gb.get_budget_status(quota_info=q_info, bg_dir=eff_bg)
    if not budget.get("configured"):
        return {"ok": False, "status": "UNCONFIGURED", "budget_state": "Not Configured", "error": "GEMINI_API_KEY is not configured."}
    if budget.get("spend_cap_reached"):
        return {"ok": False, "status": "BUDGET_LOW", "reason": "SPEND_CAP_REACHED", "budget_state": "Cap Reached", "spend_cap_reached": True, "low_windows": ["5h", "7d"], "windows": budget.get("windows", {}), "error": "Gemini API monthly spend cap reached; route to Gemini IDE Pool."}
    if low := [n for n, w in (budget.get("windows") or {}).items() if isinstance(w, dict) and not w.get("headroom_ok")]:
        return {"ok": False, "status": "BUDGET_LOW", "low_windows": low, "windows": budget.get("windows", {}), "error": "Gemini API Budget headroom below $1.00."}
    bridge_body: dict[str, Any] = {
        "action": "background_api_run", "task_kind": base["task_kind"], "model": str(payload.get("model") or "hydrogen").strip(),
        "prompt": base["prompt"], "workspace_path": base["ws_raw"], "target_files": base["targets"],
        "async": bool(payload.get("async", True)), "allow_dirty": bool(payload.get("allow_dirty", False)),
    }
    for opt_k in ("job_id", "handoff_id", "project_id", "project_name", "wave_label", "max_patch_bytes", "quota_info"):
        if payload.get(opt_k) not in (None, ""):
            bridge_body[opt_k] = payload[opt_k]
    bridge_body = scrub_nxl_tokens(bridge_body)
    try:
        if post_bridge_fn is not None:
            resp = post_bridge_fn(bridge_body)
        else:
            req = urllib.request.Request(cfg.AGY_HOST_BRIDGE_URL, data=json.dumps(bridge_body).encode("utf-8"), headers=cfg.get_host_bridge_headers(), method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
                resp = json.loads(r.read(1_048_576).decode("utf-8", errors="replace"))
        return scrub_nxl_tokens(resp) if isinstance(resp, dict) else {"ok": False, "status": "BRIDGE_ERROR", "error": "Invalid non-object response from agy-host-bridge."}
    except Exception as exc:
        return {"ok": False, "status": "BRIDGE_ERROR", "error": scrub_nxl_tokens(f"Failed reaching agy-host-bridge: {exc}")}


def collect_background_api_jobs(bg_dir: str | Path | None = None, limit: int = 25) -> list[dict[str, Any]]:
    """Load recent `bg-api-*.json` metadata files newest-first, skipping symlinks or corrupt JSON."""
    eff_bg = Path(bg_dir).expanduser() if bg_dir is not None else Path(cfg.AGY_BG_DIR)
    if not eff_bg.is_dir():
        return []
    cap = max(1, min(int(limit or 25), 100))
    cands = sorted((p for p in eff_bg.glob("bg-api-*.json") if not p.is_symlink() and p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    jobs: list[dict[str, Any]] = []
    for p in cands[:cap]:
        with contextlib.suppress(OSError, ValueError):
            if isinstance(data := json.loads(p.read_text(encoding="utf-8")), dict):
                jobs.append(scrub_nxl_tokens(data))
    return jobs


post_background_api_run, list_background_api_jobs = dispatch_background_api_run, collect_background_api_jobs
