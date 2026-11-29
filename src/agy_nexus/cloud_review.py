#!/usr/bin/env python3
"""agy_nexus.cloud_review — Praxis `praxis_cloud_review` (API Code Review, WF-11).

Single-shot diff + Polyglot symbol review sent to the Google Gemini API on the user's Gemini API Budget
(zero Gemini IDE Pool / Partner IDE Pool cost). Builds a dedicated internal prompt up to ~120K tokens
(full git diff hunks + touched symbol outlines, safely under the 200K-token price tier), makes one HTTPS
request, and returns a compact structured verdict under 4 KB. Without GEMINI_API_KEY it returns
`UNCONFIGURED` and never errors.
"""
from __future__ import annotations

import http.client
import json
import os
import re
from typing import Any
import urllib.error
import urllib.request

from agy_nexus import gemini_budget as gb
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
REQUEST_TIMEOUT_S = 240
_SECURITY_PATH_RE = re.compile(r"(auth|secret|token|crypto|passphrase|deadbolt|middleware|security|bridge_security|lane_guard)", re.I)
_COMPILED_DOCS_RE = re.compile(r"(?:^|/)docs/(?:(?:demo|build|assets)/.*|.*\.(?:html|js|css|map))$", re.I)
_LOCKFILE_NAMES = frozenset({
    "uv.lock", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "cargo.lock", "poetry.lock", "composer.lock", "gemfile.lock",
})
_DIFF_SPLIT_RE = re.compile(r"(?m)(?=^diff --git )")
_VERDICTS = ("APPROVE", "APPROVE_WITH_NOTES", "REQUEST_CHANGES")
_SYSTEM_PROMPT = (
    "You are an adversarial senior code reviewer. Review the unified diff and touched symbol outlines. "
    "Report only real defects: correctness, race conditions, resource leaks, security, contract breaks, and "
    "modularity (<=500 line files, <=100 line functions). Respond with JSON only: "
    '{"verdict":"APPROVE|APPROVE_WITH_NOTES|REQUEST_CHANGES","summary":"<=300 chars",'
    '"findings":[{"severity":"high|medium|low","file":"path","lines":"Lstart-Lend","issue":"<=200 chars","fix":"<=160 chars"}]}'
)


def is_excluded_review_path(rel_path: str) -> bool:
    """True for compiled docs showcase HTML/JS/CSS bundles and package lockfiles."""
    norm = (rel_path or "").strip().replace("\\", "/").lstrip("./")
    if not norm:
        return False
    base = norm.rsplit("/", 1)[-1].lower()
    return (base in _LOCKFILE_NAMES) or bool(_COMPILED_DOCS_RE.search(norm)) or norm.startswith("build/gh-pages/")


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


def select_review_model(paths: list[str], release_closeout: bool = False) -> tuple[str, str]:
    """Default Gemini 4 Hydrogen; escalate to Gemini 4 Carbon on security boundaries or release closeout."""
    if release_closeout or any(_SECURITY_PATH_RE.search(p) for p in paths):
        return "carbon", os.getenv("AGY_CLOUD_REVIEW_MODEL_CARBON", DEFAULT_MODELS["carbon"]).strip()
    return "hydrogen", os.getenv("AGY_CLOUD_REVIEW_MODEL_HYDROGEN", DEFAULT_MODELS["hydrogen"]).strip()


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
    req = urllib.request.Request(
        f"{API_HOST}/v1beta/models/{model_id}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"].strip()},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:  # noqa: S310 (fixed https host)
        return json.loads(resp.read().decode("utf-8", errors="replace"))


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


def run_cloud_review(workspace: str = "", base_ref: str = "", release_closeout: bool = False,
                     include_untracked: bool = True) -> str:
    """Execute API Code Review: gate -> single request -> settle spend -> compact verdict (<4 KB)."""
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
    model_key, model_id = select_review_model([t["path"] for t in touched], release_closeout)
    prompt, truncated = build_review_prompt(kept_diff, touched, omitted_summaries=omitted)

    gate = gb.acquire_start_gate()
    if not gate.get("ok"):
        return _compact_json({"ok": False, "status": gate.get("status"), "low_windows": gate.get("low_windows", []),
                              "hint": "Gemini API Budget headroom below $1; use the standard local review."})
    hold_id = str(gate["hold_id"])
    try:
        resp = _post_generate(model_id, prompt)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
        gb.release_hold(hold_id)
        code = getattr(exc, "code", "")
        cat = classify_error_category(code, str(exc))
        record_error_event("api_code_review", cat, model_key=model_key, status_code=code, detail=str(exc), bg_dir=err_bg)
        return _compact_json({"ok": False, "status": "API_ERROR", "error": f"{type(exc).__name__} {code}".strip()})
    micros = gb.settle_spend(hold_id, model_key=model_key, usage=_usage_from_response(resp))
    out: dict[str, Any] = {
        "ok": True, "status": "REVIEWED", "model": model_key, "cost_usd": round(micros / gb.MICROS, 4),
        "prompt_truncated": truncated, "files": len(touched), "omitted_files": len(omitted), **parse_verdict(resp),
    }
    return _shrink_to_wire(out)
