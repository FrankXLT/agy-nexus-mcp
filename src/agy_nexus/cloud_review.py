#!/usr/bin/env python3
"""agy_nexus.cloud_review — Praxis `praxis_cloud_review` (API Code Review, WF-11).

Single-shot diff + Polyglot symbol review sent to the Google Gemini API on the user's Gemini API Budget
(zero Gemini IDE Pool / Partner IDE Pool cost). Builds a dedicated internal prompt up to ~120K tokens
(full git diff hunks + touched symbol outlines, safely under the 200K-token price tier), makes one HTTPS
request, and returns a compact structured verdict under 4 KB. Without GEMINI_API_KEY it returns
`UNCONFIGURED` and never errors.
"""
from __future__ import annotations

import concurrent.futures
import contextlib
import http.client
import json
import os
from pathlib import Path
import re
from typing import Any
import urllib.error
import urllib.request

from agy_nexus import config as cfg
from agy_nexus import gemini_budget as gb
from agy_nexus import gemini_spend_latch as gsl
from agy_nexus.config import _compact_json
from agy_nexus.error_telemetry import classify_error_category, record_error_event
from agy_nexus.praxis_review_bundle import (
    _build_untracked_diffs,
    _collect_git_diff,
    _outline_touched_files,
    _parse_unified_diff,
    _resolve_praxis_ws,
    _run_git,
    _validate_base_ref,
)

API_HOST = "https://generativelanguage.googleapis.com"
DEFAULT_MODELS = {"hydrogen": "gemini-4-hydrogen", "carbon": "gemini-4-carbon"}
THINKING_LEVELS = {"hydrogen": "MEDIUM", "carbon": "HIGH"}
MAX_PROMPT_TOKENS = 120_000
CHARS_PER_TOKEN = 4
MAX_PROMPT_CHARS = MAX_PROMPT_TOKENS * CHARS_PER_TOKEN
VERDICT_WIRE_BYTES = 4_000
REQUEST_TIMEOUT_S = 140
_SECURITY_PATH_RE = re.compile(r"(auth|secret|token|crypto|passphrase|deadbolt|middleware|security|bridge_security|lane_guard)", re.I)
_COMPILED_DOCS_RE = re.compile(r"(?:^|/)docs/(?:(?:demo|build|assets)/.*|.*\.(?:html|js|css|map))$", re.I)
_COMPILED_DIST_RE = re.compile(r"(?:(?:^|/)web/v9/dist/.*|(?:^|/)dist/.*\.min\.(?:js|css)(?:\.map)?$|.*\.min\.(?:js|css)(?:\.map)?$)", re.I)
_LOCKFILE_NAMES = frozenset({
    "uv.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "cargo.lock", "poetry.lock", "composer.lock", "gemfile.lock",
})
_DIFF_SPLIT_RE = re.compile(r"(?m)(?=^diff --git )")
_VERDICTS = ("APPROVE", "APPROVE_WITH_NOTES", "REQUEST_CHANGES")
_VERDICT_RANK = {v: i for i, v in enumerate(_VERDICTS)}
_SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}
_SYSTEM_PROMPT = (
    "You are an adversarial senior code reviewer. Review the unified diff and touched symbol outlines. "
    "Report only real defects: correctness, race conditions, resource leaks, security, contract breaks, and "
    "modularity (<=500 line files, <=100 line functions). Respond with JSON only: "
    '{"verdict":"APPROVE|APPROVE_WITH_NOTES|REQUEST_CHANGES","summary":"<=300 chars",'
    '"findings":[{"severity":"high|medium|low","file":"path","lines":"Lstart-Lend","issue":"<=200 chars","fix":"<=160 chars"}]}'
)


def is_excluded_review_path(rel_path: str) -> bool:
    """True for compiled docs/web dist HTML/JS/CSS bundles, synced web/index.html, and lockfiles."""
    norm = (rel_path or "").strip().replace("\\", "/").lstrip("./")
    if not norm:
        return False
    base = norm.rsplit("/", 1)[-1].lower()
    return (
        (base in _LOCKFILE_NAMES)
        or norm == "web/index.html"
        or norm.startswith("build/gh-pages/")
        or bool(_COMPILED_DOCS_RE.search(norm))
        or bool(_COMPILED_DIST_RE.search(norm))
    )


def filter_review_diff(diff_text: str) -> tuple[str, list[str]]:
    """Strip diff bodies for compiled docs showcase bundles & lockfiles, returning (kept_diff, 1-line summaries)."""
    if not diff_text.strip():
        return diff_text, []
    kept: list[str] = []
    omitted: list[str] = []
    for sec in _DIFF_SPLIT_RE.split(diff_text):
        if not sec.strip():
            continue
        parsed, _a, _b, _c = _parse_unified_diff(sec)
        if parsed and is_excluded_review_path(parsed[0]["path"]):
            p = parsed[0]
            omitted.append(f"- {p['path']} (+{p.get('additions', 0)}/-{p.get('deletions', 0)}, compiled/lockfile body omitted)")
        else:
            kept.append(sec)
    return "".join(kept), omitted


def _resolve_model_id(model_key: str) -> str:
    env_var = "AGY_CLOUD_REVIEW_MODEL_CARBON" if model_key == "carbon" else "AGY_CLOUD_REVIEW_MODEL_HYDROGEN"
    return os.getenv(env_var, DEFAULT_MODELS[model_key]).strip()


def select_review_model(paths: list[str], release_closeout: bool = False) -> tuple[str, str]:
    """Default Gemini 4 Hydrogen; escalate to Gemini 4 Carbon on security boundaries or release closeout."""
    key = "carbon" if (release_closeout or any(_SECURITY_PATH_RE.search(p) for p in paths)) else "hydrogen"
    return key, _resolve_model_id(key)


def build_review_prompt(diff_text: str, touched: list[dict[str, Any]], omitted_summaries: list[str] | None = None) -> tuple[str, bool]:
    """Compose diff + symbol outlines; truncates to MAX_PROMPT_CHARS and reports whether truncation happened."""
    outline_lines: list[str] = []
    for t in touched:
        syms = ", ".join(
            f"{s.get('name')}[{s.get('start_line')}-{s.get('end_line')}]" for s in (t.get("touched_symbols") or [])[:12]
        )
        outline_lines.append(f"- {t['path']} ({t.get('status')}, +{t.get('additions')}/-{t.get('deletions')}): {syms or 'n/a'}")
    outline_block = "TOUCHED SYMBOLS:\n" + "\n".join(outline_lines[:200]) + "\n\n"
    if omitted_summaries:
        outline_block += "OMITTED GENERATED / LOCKFILES:\n" + "\n".join(omitted_summaries[:100]) + "\n\n"
    budget = MAX_PROMPT_CHARS - len(outline_block)
    truncated = len(diff_text) > budget
    body = diff_text[: max(0, budget)]
    return outline_block + "UNIFIED DIFF:\n" + body, truncated


def _post_generate(model_id: str, prompt: str) -> dict[str, Any]:
    """One HTTPS generateContent request. Raises urllib/OSError/ValueError on failure."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", model_id):
        raise ValueError("Invalid review model id.")
    payload = {
        "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingLevel": THINKING_LEVELS["carbon" if "carbon" in model_id else "hydrogen"]},
        },
    }
    from agy_nexus.gemini_key import read_gemini_api_key

    api_key = read_gemini_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not configured.")
    req = urllib.request.Request(
        f"{API_HOST}/v1beta/models/{model_id}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:  # noqa: S310 (fixed https host)
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        gsl.extract_http_error_detail(exc, api_key=api_key)
        raise


def _usage_from_response(resp: dict[str, Any]) -> dict[str, int]:
    um = resp.get("usageMetadata") or {}
    return {
        "prompt_tokens": int(um.get("promptTokenCount") or 0),
        "cached_tokens": int(um.get("cachedContentTokenCount") or 0),
        "output_tokens": int(um.get("candidatesTokenCount") or 0),
        "thinking_tokens": int(um.get("thoughtsTokenCount") or 0),
    }


def parse_verdict(resp: dict[str, Any]) -> dict[str, Any]:
    """Extract and clamp the model verdict JSON to a compact structure."""
    text = ""
    for cand in resp.get("candidates") or []:
        text = "".join(str(p.get("text") or "") for p in ((cand.get("content") or {}).get("parts") or []))
        if text:
            break
    try:
        raw = json.loads(text)
    except ValueError:
        raw = {"verdict": "APPROVE_WITH_NOTES", "summary": text[:300] or "Empty model response.", "findings": []}
    verdict = str(raw.get("verdict") or "APPROVE_WITH_NOTES").upper()
    findings = []
    for f in (raw.get("findings") or [])[:12]:
        if isinstance(f, dict):
            findings.append({k: str(f.get(k) or "")[:200] for k in ("severity", "file", "lines", "issue", "fix")})
    return {"verdict": verdict if verdict in _VERDICTS else "APPROVE_WITH_NOTES",
            "summary": str(raw.get("summary") or "")[:300], "findings": findings}


def _shrink_to_wire(out: dict[str, Any]) -> str:
    wire = _compact_json(out)
    while len(wire.encode("utf-8")) > VERDICT_WIRE_BYTES and out.get("findings"):
        out["findings"].pop()
        out["findings_truncated"] = True
        wire = _compact_json(out)
    return wire


def _merge_verdicts(primary: dict[str, Any], secondary: dict[str, Any]) -> dict[str, Any]:
    """Merge Carbon (primary) + Hydrogen (secondary) verdicts: stricter verdict, deduped highest-severity findings."""
    verdict = max(
        (str(primary.get("verdict") or "APPROVE_WITH_NOTES"), str(secondary.get("verdict") or "APPROVE_WITH_NOTES")),
        key=lambda v: _VERDICT_RANK.get(v, 1),
    )
    p_sum = str(primary.get("summary") or "").strip()
    s_sum = str(secondary.get("summary") or "").strip()
    if p_sum == s_sum:
        summary = p_sum[:300]
    elif p_sum and s_sum:
        summary = f"Carbon: {p_sum} | Hydrogen: {s_sum}"[:300]
    else:
        summary = (p_sum or s_sum)[:300]

    dedup: dict[tuple[str, str, str], dict[str, str]] = {}
    for f in [*(primary.get("findings") or []), *(secondary.get("findings") or [])]:
        if not isinstance(f, dict):
            continue
        sev = str(f.get("severity") or "").strip().lower()
        key = (
            str(f.get("file") or "").strip().lower(),
            str(f.get("lines") or "").strip().lower(),
            re.sub(r"\s+", " ", str(f.get("issue") or "").strip().lower()),
        )
        cur = dedup.get(key)
        if cur is None or _SEVERITY_RANK.get(sev, 0) > _SEVERITY_RANK.get(str(cur.get("severity") or "").strip().lower(), 0):
            dedup[key] = dict(f)
    findings = sorted(
        dedup.values(),
        key=lambda f: _SEVERITY_RANK.get(str(f.get("severity") or "").strip().lower(), 0),
        reverse=True,
    )
    return {"verdict": verdict, "summary": summary, "findings": findings}


def _worktree_repo_name(ws_path: Path) -> str:
    """Extract repository/folder name from a workspace or git worktree path."""
    raw = str(ws_path or "").strip().rstrip("/")
    if not raw:
        return ""
    try:
        res = Path(raw).resolve()
    except OSError:
        res = Path(raw)
    wt_root = cfg.AGY_DATA_DIR / "worktrees"
    with contextlib.suppress(OSError, ValueError):
        wt_res = wt_root.resolve()
        if res.is_relative_to(wt_res) and (rel_parts := res.relative_to(wt_res).parts):
            return rel_parts[0]
    git_file = ws_path / ".git"
    if git_file.is_file():
        with contextlib.suppress(OSError):
            head = git_file.read_text(encoding="utf-8", errors="replace").strip()
            if head.startswith("gitdir:"):
                gitdir = Path(head.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = (git_file.parent / gitdir).resolve()
                parts = gitdir.parts
                if ".git" in parts and "worktrees" in parts and (gi := parts.index(".git")) > 0:
                    return parts[gi - 1]
    if ".worktrees" in res.parts and (wi := res.parts.index(".worktrees")) > 0:
        return res.parts[wi - 1]
    from agy_nexus.telemetry_scanner import normalize_workspace_name

    norm = normalize_workspace_name(raw)
    return "" if norm == "unassigned" else norm


def _resolve_project_id(ws_root: Path | str | None) -> str:
    """Best-effort canonical project_id resolution from workspace path, worktree parent, or projects/*.json."""
    if not ws_root:
        return ""
    ws_path = Path(ws_root)
    if not (ws_str := str(ws_path).rstrip("/")):
        return ""
    try:
        ws_res = ws_path.resolve()
        ws_res_str = str(ws_res).rstrip("/")
    except OSError:
        ws_res, ws_res_str = ws_path, ws_str

    repo_name = _worktree_repo_name(ws_path)
    try:
        from agy_nexus.stats_series import load_projects_meta
        from agy_nexus.telemetry_scanner import normalize_workspace_name

        projects_map = load_projects_meta(cfg.AGY_CONFIG_DIR)
    except Exception:
        projects_map = {}

    if projects_map:
        for pid, info in projects_map.items():
            for raw_p in info.get("workspace_paths") or []:
                if not (p_str := str(raw_p).rstrip("/")):
                    continue
                if ws_str == p_str or ws_res_str == p_str:
                    return pid
                with contextlib.suppress(OSError, ValueError):
                    p_res = Path(p_str).resolve()
                    if ws_res == p_res or ws_res.is_relative_to(p_res):
                        return pid
        if repo_name:
            for pid, info in projects_map.items():
                for raw_p in info.get("workspace_paths") or []:
                    if (p_str := str(raw_p).rstrip("/")) and (
                        Path(p_str).name == repo_name or normalize_workspace_name(p_str) == repo_name
                    ):
                        return pid
            for pid, info in projects_map.items():
                if str(info.get("name") or "").strip().lower() == repo_name.lower():
                    return pid

    return f"ws:{repo_name}" if repo_name else (f"ws:{ws_path.name}" if ws_path.name else "")


def _run_model_pass(
    model_key: str,
    model_id: str,
    prompt: str,
    err_bg: Any,
    project_id: str = "",
    workspace: str = "",
) -> tuple[bool, dict[str, Any]]:
    """Run one gated generateContent pass, releasing the hold cleanly on any failure."""
    gate = gb.acquire_start_gate()
    if not gate.get("ok"):
        out: dict[str, Any] = {
            "ok": False, "status": gate.get("status"), "low_windows": gate.get("low_windows", []),
            "hint": "Gemini API Budget headroom below $1; use the standard local review.",
        }
        if gate.get("spend_cap_reached"):
            out.update({
                "reason": "SPEND_CAP_REACHED",
                "budget_state": "Cap Reached",
                "spend_cap_reached": True,
                "reset_time": gate.get("reset_time", ""),
                "hint": "Gemini API spend cap reached; route immediately to Gemini IDE Pool.",
            })
        return False, out
    hold_id, settled = str(gate["hold_id"]), False
    try:
        resp = _post_generate(model_id, prompt)
        if not isinstance(resp, dict):
            raise ValueError("Invalid non-object generateContent response.")
        micros = gb.settle_spend(
            hold_id,
            model_key=model_key,
            usage=_usage_from_response(resp),
            project_id=project_id,
            workspace=workspace,
        )
        settled = True
        return True, {"micros": micros, "verdict": parse_verdict(resp)}
    except Exception as exc:
        code, detail, latched = gb.handle_api_http_error(
            exc, source="api_code_review", model_key=model_key, kind="api_code_review", bg_dir=err_bg,
        )
        safe_detail = gsl.redact_error_detail(detail or f"{type(exc).__name__}: {exc}")
        if not latched:
            cat = classify_error_category(code, safe_detail)
            record_error_event("api_code_review", cat, model_key=model_key, status_code=code, detail=safe_detail, bg_dir=err_bg)
        err_out: dict[str, Any] = {"ok": False, "status": "API_ERROR", "error": f"{type(exc).__name__} {code}".strip()}
        if latched:
            err_out.update({
                "spend_cap_reached": True,
                "budget_state": "Cap Reached",
                "status_code": code,
                "detail": safe_detail[:180],
            })
        return False, err_out
    finally:
        if not settled:
            try:
                gb.release_hold(hold_id)
            except Exception:
                pass


def run_cloud_review(workspace: str = "", base_ref: str = "", release_closeout: bool = False,
                     include_untracked: bool = True) -> str:
    """Execute API Code Review (single pass or dual Carbon+Hydrogen on security paths) -> compact verdict (<4 KB)."""
    if not gb.is_configured():
        return _compact_json({
            "ok": False, "status": "UNCONFIGURED", "budget_state": "Not Configured",
            "hint": "GEMINI_API_KEY is not set; use the standard local review (praxis_review_bundle + sentinels).",
        })
    err_bg = gb._ledger_path().parent
    try:
        ws_root = _resolve_praxis_ws(workspace)
        clean_ref = _validate_base_ref(base_ref)
    except ValueError as exc:
        record_error_event("api_code_review", "auth_budget_offline", detail=str(exc), bg_dir=err_bg)
        return _compact_json({"ok": False, "status": "BAD_REQUEST", "error": str(exc)[:200]})
    if _run_git(ws_root, ["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        record_error_event("api_code_review", "auth_budget_offline", detail="NOT_A_GIT_REPO", bg_dir=err_bg)
        return _compact_json({"ok": False, "status": "NOT_A_GIT_REPO"})
    diff_text, diff_err = _collect_git_diff(ws_root, clean_ref)
    if diff_err:
        record_error_event("api_code_review", "timeout_stream_drop", detail=diff_err, bg_dir=err_bg)
        return _compact_json({"ok": False, "status": "DIFF_ERROR", "error": diff_err})
    if include_untracked and not clean_ref:
        blocks, _w, _inc, _skip = _build_untracked_diffs(ws_root)
        diff_text += "".join(blocks)
    if not diff_text.strip():
        return _compact_json({"ok": True, "status": "NO_CHANGES", "verdict": "APPROVE", "summary": "No diff to review."})
    kept_diff, omitted = filter_review_diff(diff_text)
    if not kept_diff.strip():
        return _compact_json({
            "ok": True, "status": "NO_REVIEWABLE_SOURCE_CHANGES", "verdict": "APPROVE",
            "summary": "Only compiled docs/showcase bundles or lockfiles changed; omitted from diff body.",
            "omitted_files": len(omitted),
        })
    parsed, _a, _b, _c = _parse_unified_diff(kept_diff)
    touched, _warns = _outline_touched_files(ws_root, parsed)
    paths = [t["path"] for t in touched]
    security_touched = any(_SECURITY_PATH_RE.search(p) for p in paths)
    prompt, truncated = build_review_prompt(kept_diff, touched, omitted_summaries=omitted)
    ws_str, project_id = str(ws_root), _resolve_project_id(ws_root)
    base_out: dict[str, Any] = {
        "ok": True, "status": "REVIEWED", "prompt_truncated": truncated,
        "files": len(touched), "omitted_files": len(omitted),
    }

    if not security_touched:
        model_key, model_id = select_review_model(paths, release_closeout)
        ok, res = _run_model_pass(model_key, model_id, prompt, err_bg, project_id=project_id, workspace=ws_str)
        if not ok:
            return _compact_json(res)
        return _shrink_to_wire({
            **base_out, "model": model_key, "review_mode": "single_cloud_api",
            "models_used": [model_key], "cost_usd": round(res["micros"] / gb.MICROS, 4), **res["verdict"],
        })

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fut_c = pool.submit(_run_model_pass, "carbon", _resolve_model_id("carbon"), prompt, err_bg, project_id=project_id, workspace=ws_str)
        fut_h = pool.submit(_run_model_pass, "hydrogen", _resolve_model_id("hydrogen"), prompt, err_bg, project_id=project_id, workspace=ws_str)
        ok_c, res_c = fut_c.result()
        ok_h, res_h = fut_h.result()
    if ok_c and ok_h:
        merged = _merge_verdicts(res_c["verdict"], res_h["verdict"])
        total_cost = round((res_c["micros"] + res_h["micros"]) / gb.MICROS, 4)
        return _shrink_to_wire({
            **base_out, "model": "carbon", "review_mode": "dual_cloud_api",
            "models_used": ["carbon", "hydrogen"], "cost_usd": total_cost, **merged,
        })
    if ok_c or ok_h:
        win_key, win_res, lose_res = ("carbon", res_c, res_h) if ok_c else ("hydrogen", res_h, res_c)
        cap_meta = (
            {"spend_cap_reached": True, "budget_state": lose_res.get("budget_state", "Cap Reached")}
            if lose_res.get("spend_cap_reached") else {}
        )
        return _shrink_to_wire({
            **base_out, "model": win_key, "review_mode": "single_cloud_api_partial",
            "models_used": [win_key], "cost_usd": round(win_res["micros"] / gb.MICROS, 4),
            **cap_meta, **win_res["verdict"],
        })
    return _compact_json(res_h if res_h.get("spend_cap_reached") and not res_c.get("spend_cap_reached") else res_c)
