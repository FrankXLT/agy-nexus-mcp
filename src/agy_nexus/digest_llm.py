#!/usr/bin/env python3
"""
agy_nexus.digest_llm — Gemini 4 Hydrogen Digest Schema, Scoped Prompt Builder & Safe JSON Parser.

Constructs structured responseSchema payloads, builds privacy-safe scoped evidence prompts
that avoid parroting KPI tiles, and word-safely sanitizes parsed takeaways.
"""
from __future__ import annotations

import json
import re
from typing import Any

from agy_nexus.digest_evidence import humanize_error_category, humanize_telemetry_identifiers, safe_module_label, trim_insight_copy
from agy_nexus.hygiene import scrub_nxl_tokens

DIGEST_MODEL_KEY = "hydrogen"
DIGEST_MODEL_ID = "gemini-4-hydrogen"
DIGEST_MODEL_LABEL = "Hydrogen 4"

MAX_REWORK_TAKEAWAY_CHARS = 140
MAX_TAKEAWAY_CHARS = 300
MAX_HIGHLIGHT_CHARS = 200
MAX_PROJECT_TAKEAWAY_CHARS = 280
MAX_PROJECT_INSIGHTS = 12
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def build_digest_generation_schema() -> dict[str, Any]:
    """Return Gemini API responseSchema JSON dict for structured digest takeaways."""
    proj_item = {
        "type": "object",
        "properties": {
            "project_id": {"type": "string"},
            "rework_takeaway": {"type": "string"},
            "error_takeaway": {"type": "string", "nullable": True},
            "mcp_takeaway": {"type": "string"},
        },
        "required": ["project_id", "rework_takeaway", "error_takeaway", "mcp_takeaway"],
    }
    return {
        "type": "object",
        "properties": {
            "rework_takeaway": {"type": "string"},
            "error_takeaway": {"type": "string", "nullable": True},
            "mcp_takeaway": {"type": "string"},
            "change_highlight": {"type": "string"},
            "project_insights": {"type": "array", "items": proj_item},
        },
        "required": ["rework_takeaway", "error_takeaway", "mcp_takeaway", "change_highlight", "project_insights"],
    }


def _compact_hotspot(row: dict[str, Any]) -> dict[str, Any]:
    raw_mod = str(row.get("module_label") or row.get("module") or "")
    return {
        "module_label": safe_module_label(raw_mod) or "workspace",
        "session_short_id": scrub_nxl_tokens(str(row.get("session_short_id") or row.get("session_id") or "")[:8]),
        "project_name": trim_insight_copy(str(row.get("project_name") or ""), 48),
        "edit_count": max(0, int(row.get("edit_count") or 0)),
        "failed_steps": max(0, int(row.get("failed_steps") or 0)),
    }


def _compact_low_cache(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "project_name": trim_insight_copy(str(row.get("project_name") or ""), 48),
        "session_short_id": scrub_nxl_tokens(str(row.get("session_short_id") or row.get("session_id") or "")[:8]),
        "cache_hit_pct": round(float(row.get("cache_hit_pct") or 0.0), 1),
        "uncached_tokens": max(0, int(row.get("uncached_tokens") or 0)),
        "cached_tokens": max(0, int(row.get("cached_tokens") or 0)),
    }


def _compact_prompt_evidence(evidence: dict[str, Any]) -> dict[str, Any]:
    ev = evidence if isinstance(evidence, dict) else {}
    rw = ev.get("rework_snapshot") if isinstance(ev.get("rework_snapshot"), dict) else {}
    eps = ev.get("error_probe_split") if isinstance(ev.get("error_probe_split"), dict) else {}
    hotspots = [_compact_hotspot(r) for r in (ev.get("hotspots") or ())[:8] if isinstance(r, dict)]
    low_cache = [_compact_low_cache(r) for r in (ev.get("low_cache_sessions") or ())[:6] if isinstance(r, dict)]
    unused_rows = [
        {"server": trim_insight_copy(str(r.get("server") or ""), 64), "scope": str(r.get("scope") or "global"), "schema_kb": round(float(r.get("schema_kb") or 0.0), 1), "tool_count": max(0, int(r.get("tool_count") or 0))}
        for r in (ev.get("unused_mcps") or ())[:12] if isinstance(r, dict) and r.get("server")
    ]
    if not unused_rows and ev.get("idle_mcps"):
        unused_rows = [{"server": trim_insight_copy(str(s), 64), "scope": "global", "schema_kb": 0.0, "tool_count": 0} for s in (ev.get("idle_mcps") or ())[:12] if s]
    proj_slices = {
        str(pid).strip()[:80]: {
            "project_name": trim_insight_copy(str(sl.get("project_name") or ""), 48),
            "rework_loops": max(0, int(sl.get("rework_loops") or 0)),
            "hotspots": [_compact_hotspot(h) for h in (sl.get("hotspots") or ())[:4] if isinstance(h, dict)],
            "low_cache_sessions": [_compact_low_cache(c) for c in (sl.get("low_cache_sessions") or ())[:3] if isinstance(c, dict)],
        }
        for pid, sl in list((ev.get("project_slices") or {}).items())[:MAX_PROJECT_INSIGHTS] if isinstance(sl, dict) and str(pid).strip()
    }
    raw_cats = eps.get("active_by_category") if isinstance(eps.get("active_by_category"), dict) else {}
    human_cats: dict[str, int] = {}
    for ck, cv in raw_cats.items():
        lbl = humanize_error_category(str(ck or ""))
        human_cats[lbl] = human_cats.get(lbl, 0) + max(0, int(cv or 0))
    return {
        "scope": {"project_id": str(ev.get("project_id") or ""), "period": str(ev.get("period") or "mtd"), "start_date": str(ev.get("start_date") or ""), "end_date": str(ev.get("end_date") or "")},
        "sessions_reviewed": max(0, int(ev.get("sessions_reviewed") or 0)),
        "rework_counts": {
            "total_edits": max(0, int(rw.get("edit_ops") or 0)), "rework_loops": max(0, int(rw.get("rework_loops") or 0)),
            "failed_tool_steps": max(0, int(rw.get("failed_tool_steps") or 0)), "sessions_with_edits": max(0, int(rw.get("sessions_with_edits") or 0)),
            "hotspot_clusters": len(hotspots), "low_cache_outliers": len(low_cache),
        },
        "hotspots": hotspots, "low_cache_sessions": low_cache,
        "active_run_errors": {
            "active_run_error_count": max(0, int(eps.get("active_run_error_count") or ev.get("error_events_count") or 0)),
            "startup_probes": max(0, int(eps.get("startup_probe_count") or 0)),
            "failed_tool_steps": max(0, int(eps.get("failed_tool_steps") or rw.get("failed_tool_steps") or 0)),
            "active_by_category": human_cats,
            "top_errors": [{"category": humanize_error_category(str(e.get("category") or "")), "count": int(e.get("count") or 0), "sample": trim_insight_copy(str(e.get("sample") or ""), 120)} for e in (ev.get("top_errors") or ())[:5] if isinstance(e, dict)],
        },
        "unused_mcps": {"unused_count": max(0, int(ev.get("unused_count") if ev.get("unused_count") is not None else len(unused_rows))), "unused_schema_kb": round(float(ev.get("unused_schema_kb") or 0.0), 1), "servers": unused_rows},
        "project_slices": proj_slices,
    }


def build_digest_prompt(evidence: dict[str, Any]) -> str:
    """Build a scoped, depersonalized Gemini prompt from deterministic digest evidence."""
    compact = _compact_prompt_evidence(evidence)
    return (
        "Analyze this scoped AI IDE telemetry evidence and return ONLY valid JSON matching the responseSchema.\n"
        "Strict rules:\n"
        "- Write plain, scannable human prose. NEVER emit snake-case or underscored variable names "
        "(only real code filenames with extensions like .py or .js may contain underscores).\n"
        "- Do NOT repeat headline KPI percentages, ratios, or raw KPI tile numbers already printed in UI tiles "
        "(First-Pass Clean %, Tool Success %, Edits/File, Read/Step, total edits, failed tool steps, "
        "low-cache session count, or total hotspots).\n"
        "- Keep the rework takeaway <= 140 chars, focusing on actionable root-cause diagnosis across edited "
        "modules and sessions without repeating raw tile counts.\n"
        "- Keep error and MCP takeaways <= 260 chars each and the highlight <= 180 chars, referencing observed "
        "file paths, short session IDs, <80% low-cache sessions, active-run errors vs startup probes, and "
        "0-call unused MCP servers with KB schema tax.\n"
        "- Set the error takeaway to null when active-run errors and failed tool steps are both 0 "
        "(ignore startup probe noise).\n"
        "- Populate the project insights field as a JSON array of objects (project id, rework takeaway, "
        "error takeaway, MCP takeaway) for each project in the scoped project breakdown.\n"
        "- Never include raw local home paths (/home/..., /Users/...) or secrets/tokens.\n"
        "Evidence: " + json.dumps(compact, separators=(",", ":"))
    )


def build_gemini_generate_payload(evidence: dict[str, Any]) -> dict[str, Any]:
    """Build the Gemini generateContent request payload with structured JSON schema."""
    return {
        "contents": [{"role": "user", "parts": [{"text": build_digest_prompt(evidence)}]}],
        "generationConfig": {
            "temperature": 0.2, "maxOutputTokens": 8192, "responseMimeType": "application/json",
            "responseSchema": build_digest_generation_schema(), "thinkingConfig": {"thinkingLevel": "LOW"},
        },
    }


def extract_gemini_text_and_usage(resp: dict[str, Any]) -> tuple[str, dict[str, int]]:
    """Extract candidate text and normalized token usage counters from a Gemini response dict."""
    cands = [c for c in (resp.get("candidates") or ()) if isinstance(c, dict)]
    parts = [p["text"] for c in cands if isinstance(c.get("content"), dict) for p in (c["content"].get("parts") or ()) if isinstance(p, dict) and isinstance(p.get("text"), str)]
    raw_txt = "\n".join(parts).strip()
    if not raw_txt:
        fin = str(cands[0].get("finishReason") or "empty") if cands else "no_candidates"
        raise ValueError(f"Empty Gemini digest output (finishReason={fin}).")
    um = resp.get("usageMetadata") if isinstance(resp.get("usageMetadata"), dict) else {}
    return raw_txt, {
        "prompt_tokens": max(0, int(um.get("promptTokenCount") or 0)),
        "cached_tokens": max(0, int(um.get("cachedContentTokenCount") or 0)),
        "output_tokens": max(0, int(um.get("candidatesTokenCount") or 0)),
        "thinking_tokens": max(0, int(um.get("thoughtsTokenCount") or 0)),
    }


def normalize_nullable_takeaway(raw: Any, max_chars: int = MAX_TAKEAWAY_CHARS) -> str | None:
    """Normalize nullable insight copy, humanizing telemetry tokens and collapsing empty/none/null strings to None."""
    if raw is None:
        return None
    s = trim_insight_copy(humanize_telemetry_identifiers(str(raw)), max_chars)
    return None if not s or s.lower() in ("none", "null") else s


def sanitize_project_insights(raw_proj: Any, max_chars: int = MAX_PROJECT_TAKEAWAY_CHARS) -> dict[str, dict[str, str | None]]:
    """Sanitize up to MAX_PROJECT_INSIGHTS project insight records from list or legacy dict input."""
    out: dict[str, dict[str, str | None]] = {}
    if isinstance(raw_proj, list):
        pairs = ((item.get("project_id"), item) for item in raw_proj if isinstance(item, dict))
    elif isinstance(raw_proj, dict):
        pairs = raw_proj.items()
    else:
        return out
    for raw_pid, item in pairs:
        if len(out) >= MAX_PROJECT_INSIGHTS:
            break
        if (pid := scrub_nxl_tokens(str(raw_pid or "")).strip()[:80]) and isinstance(item, dict):
            out[pid] = {
                "rework_takeaway": trim_insight_copy(humanize_telemetry_identifiers(str(item.get("rework_takeaway") or "")), max_chars),
                "error_takeaway": normalize_nullable_takeaway(item.get("error_takeaway"), max_chars),
                "mcp_takeaway": trim_insight_copy(humanize_telemetry_identifiers(str(item.get("mcp_takeaway") or "")), max_chars),
            }
    return out


def parse_digest_response(raw_text: str) -> dict[str, Any]:
    """Strip code fences, parse Gemini digest JSON, humanize telemetry identifiers, and word-safely sanitize all fields."""
    txt = str(raw_text or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        txt = _FENCE_RE.sub("", "\n".join(lines).strip()).strip()
    if not txt:
        raise ValueError("Empty Gemini digest response text.")
    if not isinstance(parsed := json.loads(txt), dict):
        raise ValueError("Gemini digest response must be a JSON object.")
    raw_rw = parsed.get("rework_takeaway") if parsed.get("rework_takeaway") is not None else parsed.get("rework_verdict")
    raw_err = parsed.get("error_takeaway") if "error_takeaway" in parsed else parsed.get("top_error_pattern")
    raw_mcp = parsed.get("mcp_takeaway") if parsed.get("mcp_takeaway") is not None else parsed.get("idle_mcp_summary")
    out: dict[str, Any] = {
        "rework_takeaway": trim_insight_copy(humanize_telemetry_identifiers(str(raw_rw or "")), MAX_REWORK_TAKEAWAY_CHARS),
        "error_takeaway": normalize_nullable_takeaway(raw_err, MAX_TAKEAWAY_CHARS),
        "mcp_takeaway": trim_insight_copy(humanize_telemetry_identifiers(str(raw_mcp or "")), MAX_TAKEAWAY_CHARS),
        "change_highlight": trim_insight_copy(humanize_telemetry_identifiers(str(parsed.get("change_highlight") or "")), MAX_HIGHLIGHT_CHARS),
        "project_insights": sanitize_project_insights(parsed.get("project_insights")),
    }
    if "global_summary" in parsed:
        gs = parsed.get("global_summary")
        out["global_summary"] = None if gs is None else trim_insight_copy(humanize_telemetry_identifiers(str(gs)), MAX_TAKEAWAY_CHARS)
    return out
