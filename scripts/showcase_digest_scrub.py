#!/usr/bin/env python3
"""Cohesive showcase depersonalization helpers for api_digest, error_probe_split, and demo_notices."""
from __future__ import annotations

import copy, re
from typing import Any

_WS_PATH_RE = re.compile(r"(/agentic_workspace/(?:projects|workbooks|configuration)/)([A-Za-z0-9._-]+)")
_WT_PATH_RE = re.compile(r"(?:/(?:home|Users)/[A-Za-z0-9._-]+)?/?\.gemini/antigravity/worktrees/([A-Za-z0-9._-]+)(?:/([A-Za-z0-9._-]+))?")
_MCP_TOOL_RE = re.compile(r"\bmcp__([A-Za-z0-9._-]+)__")
_TEXT_FIELDS = ("rework_takeaway", "error_takeaway", "mcp_takeaway", "change_highlight", "rework_verdict", "top_error_pattern", "idle_mcp_summary", "idle_note")

def _alias_wt_match(m: re.Match[str], dp: Any) -> str:
    if hasattr(dp, "alias_workspace_path"): return str(dp.alias_workspace_path(m.group(0)))
    return f"/home/dev/.gemini/antigravity/worktrees/{dp.alias_repo(m.group(1))}" + ("/worktree" if m.group(2) else "")

def _scrub_str(val: str, dp: Any, scrub_dyn_ws_fn: Any, alias_mcp_fn: Any = None) -> str:
    """Scrub workspace/worktree paths, private tokens, UUIDs, MCP aliases, and dynamic workspace aliases from text."""
    s = _WS_PATH_RE.sub(lambda m: m.group(1) + dp.alias_repo(m.group(2)), _WT_PATH_RE.sub(lambda m: _alias_wt_match(m, dp), val))
    if alias_mcp_fn is not None: s = _MCP_TOOL_RE.sub(lambda m: f"mcp__{_alias_mcp(alias_mcp_fn, m.group(1), dp)}__", s)
    out = str(scrub_dyn_ws_fn(dp.scrub_text(s), dp))
    if isinstance(mcp_map := getattr(dp, "_mcp_aliases", None), dict) and mcp_map:
        for raw_s, rep_s in sorted(mcp_map.items(), key=lambda kv: len(str(kv[0])), reverse=True):
            if raw_s: out = re.sub(rf"(?<![A-Za-z0-9_-]){re.escape(str(raw_s))}(?![A-Za-z0-9_-])", str(rep_s), out, flags=re.I)
    return out

def _alias_mcp(alias_mcp_fn: Any, raw_name: Any, dp: Any) -> str:
    """Invoke alias_mcp_fn supporting either (name, dp) or single-arg (name) callables."""
    txt = str(raw_name or "")
    try: return str(alias_mcp_fn(txt, dp))
    except TypeError: return str(alias_mcp_fn(txt))

def _scrub_hotspot(item: dict[str, Any], dp: Any, scrub_dyn_ws_fn: Any) -> dict[str, Any]:
    """Depersonalize a hotspot or low_cache_sessions row in place."""
    raw_pid, raw_pname = str(item.get("project_id") or ""), str(item.get("project_name") or "")
    if "project_id" in item: item["project_id"] = dp.uuid_alias(raw_pid)
    aliased_pname = dp.alias_project_name(raw_pid, raw_pname, raw_pname)
    if "project_name" in item: item["project_name"] = aliased_pname
    rev_slug = next((k for k, v in getattr(dp, "_SLUG_DISPLAY", {}).items() if v == aliased_pname), "")
    slug = rev_slug or (dp.alias_repo(raw_pname or aliased_pname) if (raw_pname or aliased_pname) else "")
    aliased_sid = dp.uuid_alias(raw_sid) if (raw_sid := str(item.get("session_id") or "")) else ""
    if "session_id" in item: item["session_id"] = aliased_sid
    if "session_short_id" in item or aliased_sid: item["session_short_id"] = aliased_sid[:8]
    if "session_title" in item: item["session_title"] = dp.alias_title(str(item.get("session_title") or ""), slug, aliased_sid)
    for mk in ("module", "module_label"):
        if isinstance(item.get(mk), str): item[mk] = _scrub_str(item[mk], dp, scrub_dyn_ws_fn)
    return item

def _scrub_probe_sample(sample: dict[str, Any], dp: Any, scrub_dyn_ws_fn: Any, alias_mcp_fn: Any = None) -> dict[str, Any]:
    """Depersonalize an active_samples / active_run_errors sample dict in place."""
    raw_pid, raw_slug = str(sample.get("project_id") or ""), str(sample.get("repo_slug") or "")
    if "project_id" in sample and raw_pid: sample["project_id"] = dp.uuid_alias(raw_pid)
    if "repo_slug" in sample and raw_slug: sample["repo_slug"] = dp.alias_repo(raw_slug)
    slug = str(sample.get("repo_slug") or "")
    if "project_name" in sample and sample.get("project_name"):
        sample["project_name"] = dp.alias_project_name(raw_pid, str(sample["project_name"]), slug)
    cid_val = ""
    for ck in ("conv_id", "session_id", "conversation_id"):
        if sample.get(ck): sample[ck] = dp.uuid_alias(str(sample[ck])); cid_val = cid_val or sample[ck]
    if "session_short_id" in sample and cid_val: sample["session_short_id"] = cid_val[:8]
    for wk in ("workspace_path", "workspace"):
        if isinstance(sample.get(wk), str) and sample[wk]: sample[wk] = dp.alias_workspace_path(sample[wk], slug)
    if alias_mcp_fn is not None:
        for sk in ("server", "mcp_server"):
            if isinstance(sample.get(sk), str) and sample[sk]: sample[sk] = _alias_mcp(alias_mcp_fn, sample[sk], dp)
    raw_title = str(sample.get("title") or sample.get("session_title") or "")
    new_title = dp.alias_title(raw_title, slug, cid_val) if raw_title else ""
    for tk in ("title", "session_title"):
        if tk in sample and sample.get(tk): sample[tk] = new_title
    for dk in ("detail", "message", "module", "module_label"):
        if isinstance(sample.get(dk), str):
            txt = sample[dk].replace(raw_title, new_title) if (raw_title and dk in ("detail", "message")) else sample[dk]
            sample[dk] = _scrub_str(txt, dp, scrub_dyn_ws_fn, alias_mcp_fn)
    return sample

def _scrub_insight_val(val: Any, dp: Any, alias_mcp_fn: Any, scrub_dyn_ws_fn: Any, key: str = "") -> Any:
    if isinstance(val, str): return _alias_mcp(alias_mcp_fn, val, dp) if (alias_mcp_fn is not None and key in ("server", "mcp_server")) else _scrub_str(val, dp, scrub_dyn_ws_fn, alias_mcp_fn)
    if isinstance(val, list): return [_alias_mcp(alias_mcp_fn, x, dp) if (alias_mcp_fn is not None and key == "idle_mcps" and isinstance(x, str)) else _scrub_insight_val(x, dp, alias_mcp_fn, scrub_dyn_ws_fn) for x in val]
    return {k: _scrub_insight_val(v, dp, alias_mcp_fn, scrub_dyn_ws_fn, k) for k, v in val.items()} if isinstance(val, dict) else val

def depersonalize_api_digest(ad: Any, dp: Any, alias_mcp_fn: Any, scrub_dyn_ws_fn: Any) -> Any:
    """Depersonalize api_digest hotspots, MCP lists, takeaways, project_insights, and error_probe_split."""
    if not isinstance(ad, dict): return ad
    out = copy.deepcopy(ad)
    for pk in ("project_id", "last_scope_project_id"):
        if out.get(pk): out[pk] = dp.uuid_alias(str(out[pk]))
    for lk in ("hotspots", "global_hotspots", "low_cache_sessions"):
        if isinstance(out.get(lk), list): out[lk] = [_scrub_hotspot(r, dp, scrub_dyn_ws_fn) if isinstance(r, dict) else r for r in out[lk]]
    if isinstance(out.get("hotspots_by_project"), dict):
        out["hotspots_by_project"] = {dp.uuid_alias(str(pid)): ([_scrub_hotspot(r, dp, scrub_dyn_ws_fn) if isinstance(r, dict) else r for r in rows] if isinstance(rows, list) else rows) for pid, rows in out["hotspots_by_project"].items()}
    if isinstance(out.get("unused_mcps"), list):
        for r in out["unused_mcps"]:
            if isinstance(r, dict) and isinstance(r.get("server"), str): r["server"] = _alias_mcp(alias_mcp_fn, r["server"], dp)
    if isinstance(out.get("idle_mcps"), list):
        out["idle_mcps"] = [_alias_mcp(alias_mcp_fn, s, dp) if isinstance(s, str) else s for s in out["idle_mcps"]]
    for fk in _TEXT_FIELDS:
        if isinstance(out.get(fk), str): out[fk] = _scrub_str(out[fk], dp, scrub_dyn_ws_fn, alias_mcp_fn)
    if isinstance(out.get("project_insights"), dict):
        out["project_insights"] = {dp.uuid_alias(str(pid)): _scrub_insight_val(pdata, dp, alias_mcp_fn, scrub_dyn_ws_fn) for pid, pdata in out["project_insights"].items()}
    if isinstance((eps := out.get("error_probe_split")), dict) and isinstance(eps.get("active_samples"), list):
        eps["active_samples"] = [_scrub_probe_sample(s, dp, scrub_dyn_ws_fn, alias_mcp_fn) if isinstance(s, dict) else (_scrub_str(s, dp, scrub_dyn_ws_fn, alias_mcp_fn) if isinstance(s, str) else s) for s in eps["active_samples"]]
    return out

def depersonalize_error_summary_probes(es: Any, dp: Any, scrub_dyn_ws_fn: Any) -> Any:
    """Scrub active_run_errors samples inside an error_summary dict."""
    if not isinstance(es, dict) or not isinstance(es.get("active_run_errors"), dict): return es
    out = copy.deepcopy(es)
    if isinstance((are := out["active_run_errors"]).get("samples"), list):
        are["samples"] = [_scrub_probe_sample(s, dp, scrub_dyn_ws_fn) if isinstance(s, dict) else s for s in are["samples"]]
    return out

def _clean_ra_hid(val: Any, dp: Any) -> str:
    """Return an aliased handoff_id or empty string, never emitting '<handoff_id>'."""
    raw = str(val or "").strip()
    return "" if (not raw or raw == "<handoff_id>") else str(dp.alias_handoff_id(raw))

def _scrub_ra_text(text: str, dp: Any, scrub_dyn_ws_fn: Any, scrub_val_fn: Any, replacements: tuple[tuple[str, str], ...] = (), aliased_hid: str = "") -> str:
    """Scrub run_advisor text/cards by replacing raw identifiers first, then applying dp/dyn/val scrubbers."""
    s = str(text or "")
    for raw_s, rep_s in sorted(replacements, key=lambda kv: len(kv[0]), reverse=True):
        if raw_s and raw_s != "<handoff_id>" and raw_s != rep_s:
            s = s.replace(raw_s, rep_s)
    if not aliased_hid:
        s = s.replace("Run handoff <handoff_id>", "Open a New IDE Chat").replace("<handoff_id>", "")
    return str(scrub_val_fn(scrub_dyn_ws_fn(dp.scrub_text(s), dp), dp))

def _scrub_ra_holder(holder: dict[str, Any], raw_holder: dict[str, Any] | None, dp: Any, scrub_dyn_ws_fn: Any, scrub_val_fn: Any, *, is_setup: bool = False) -> tuple[str, str, str, str, str]:
    """Scrub a run_advisor root or recommended_setup dict in place; return (raw_pname, aliased_pname, raw_slug, aliased_slug, aliased_hid)."""
    for wk in ("mcp_schema_warning", "schema_warning"):
        holder.pop(wk, None)
    src = raw_holder if isinstance(raw_holder, dict) else holder
    raw_pid, raw_slug = str(src.get("project_id") or "").strip(), str(src.get("repo_slug") or "").strip()
    raw_pname, raw_hid = str(src.get("project_name") or "").strip(), str(src.get("handoff_id") or "").strip()
    aliased_pid = dp.uuid_alias(raw_pid) if raw_pid else ""
    aliased_slug = dp.alias_repo(raw_slug) if raw_slug else (dp.alias_repo(raw_pname) if raw_pname else "")
    aliased_pname = dp.alias_project_name(raw_pid, raw_pname, aliased_slug) if (raw_pname or raw_pid or raw_slug) else ""
    aliased_hid = _clean_ra_hid(raw_hid, dp)
    if "project_id" in holder: holder["project_id"] = aliased_pid
    if "repo_slug" in holder: holder["repo_slug"] = aliased_slug if raw_slug else ""
    if "project_name" in holder: holder["project_name"] = aliased_pname
    if "handoff_id" in holder: holder["handoff_id"] = aliased_hid
    if "wave_label" in holder: holder["wave_label"] = "Wave" if str(src.get("wave_label") or "").strip() else ""
    if is_setup or "paste_prompt" in holder:
        if aliased_hid:
            holder["paste_prompt"] = f"Run handoff {aliased_hid}"
        elif "paste_prompt" in holder:
            pp = _scrub_ra_text(str(src.get("paste_prompt") or ""), dp, scrub_dyn_ws_fn, scrub_val_fn, ((raw_pname, aliased_pname), (raw_slug, aliased_slug)), "")
            holder["paste_prompt"] = pp or "Open a New IDE Chat"
    return raw_pname, aliased_pname, raw_slug, aliased_slug, aliased_hid

def depersonalize_run_advisor(raw_ra: Any, dp: Any, scrub_dyn_ws_fn: Any, scrub_val_fn: Any) -> dict[str, Any] | None:
    """Depersonalize run_advisor, recommended_setup, launch_card, and every launch_candidates entry."""
    if not isinstance(raw_ra, dict): return None
    out = scrub_val_fn(copy.deepcopy(raw_ra), dp)
    raw_setup = raw_ra.get("recommended_setup") if isinstance(raw_ra.get("recommended_setup"), dict) else None
    raw_pname, aliased_pname, raw_slug, aliased_slug, aliased_hid = _scrub_ra_holder(out, raw_ra, dp, scrub_dyn_ws_fn, scrub_val_fn)
    if isinstance((out_setup := out.get("recommended_setup")), dict):
        s_rp, s_ap, s_rs, s_as, s_ah = _scrub_ra_holder(out_setup, raw_setup, dp, scrub_dyn_ws_fn, scrub_val_fn, is_setup=True)
        raw_pname, aliased_pname, raw_slug, aliased_slug, aliased_hid = raw_pname or s_rp, aliased_pname or s_ap, raw_slug or s_rs, aliased_slug or s_as, aliased_hid or s_ah
    raw_cands = raw_ra.get("launch_candidates") if isinstance(raw_ra.get("launch_candidates"), list) else []
    top_raw_title = str(raw_cands[0].get("title") or "") if raw_cands and isinstance(raw_cands[0], dict) else ""
    top_hid = _clean_ra_hid(raw_cands[0].get("handoff_id"), dp) if raw_cands and isinstance(raw_cands[0], dict) else aliased_hid
    top_alias_title = dp.alias_title(top_raw_title, aliased_slug or "scratch-prototypes", top_hid) if top_raw_title else ""
    if isinstance(out.get("launch_card"), str):
        raw_hid_top = str((raw_setup or raw_ra).get("handoff_id") or "")
        reps = ((raw_hid_top, aliased_hid), (raw_pname, aliased_pname), (raw_slug, aliased_slug), (top_raw_title, top_alias_title))
        out["launch_card"] = _scrub_ra_text(str(raw_ra.get("launch_card") or out["launch_card"]), dp, scrub_dyn_ws_fn, scrub_val_fn, reps, aliased_hid)
    if isinstance(out.get("launch_candidates"), list):
        for idx, cand in enumerate(out["launch_candidates"]):
            if not isinstance(cand, dict): continue
            raw_c = raw_cands[idx] if idx < len(raw_cands) and isinstance(raw_cands[idx], dict) else cand
            for wk in ("mcp_schema_warning", "schema_warning"): cand.pop(wk, None)
            c_pid, c_slug = str(raw_c.get("project_id") or "").strip(), str(raw_c.get("repo_slug") or "").strip()
            c_pname, c_hid = str(raw_c.get("project_name") or "").strip(), str(raw_c.get("handoff_id") or "").strip()
            c_title, c_wave = str(raw_c.get("title") or "").strip(), str(raw_c.get("wave_label") or "").strip()
            a_pid = dp.uuid_alias(c_pid) if c_pid else ""
            a_slug = dp.alias_repo(c_slug) if c_slug else (dp.alias_repo(c_pname) if c_pname else "")
            a_pname = dp.alias_project_name(c_pid, c_pname, a_slug) if (c_pname or c_pid or c_slug) else ""
            a_hid = _clean_ra_hid(c_hid, dp)
            a_title = dp.alias_title(c_title, a_slug or "scratch-prototypes", a_hid)
            cand["project_id"], cand["repo_slug"], cand["project_name"], cand["handoff_id"] = a_pid, a_slug, a_pname, a_hid
            cand["title"], cand["wave_label"] = a_title, ("Wave" if c_wave else "")
            if isinstance((c_setup := cand.get("recommended_setup")), dict):
                for wk in ("mcp_schema_warning", "schema_warning"): c_setup.pop(wk, None)
                c_setup["project_id"], c_setup["project_name"], c_setup["handoff_id"] = a_pid, a_pname, a_hid
                c_setup["paste_prompt"] = f"Run handoff {a_hid}" if a_hid else "Open a New IDE Chat"
                if "wave_label" in c_setup: c_setup["wave_label"] = cand["wave_label"]
                if "repo_slug" in c_setup: c_setup["repo_slug"] = a_slug
            if isinstance(cand.get("launch_card"), str):
                c_reps = ((c_hid, a_hid), (c_pname, a_pname), (c_slug, a_slug), (c_title, a_title))
                cand["launch_card"] = _scrub_ra_text(str(raw_c.get("launch_card") or cand["launch_card"]), dp, scrub_dyn_ws_fn, scrub_val_fn, c_reps, a_hid)
    return out

def build_demo_notices(version_str: str = "") -> list[dict[str, Any]]:
    """Return a 1-element depersonalized sample telemetry_refresh notice list."""
    _ = version_str
    return [{"frame_v": 1, "id": "ntc_demo_refresh", "event": "telemetry_refresh", "severity": "info", "title": "Analytics & KPI Insights Updated", "body": "Synced scoped hotspots, active-run errors, and unused MCP overhead across active windows.", "url": "/web#analytics", "dismissed": False, "data": {"trigger_source": "scheduled", "focus_target": "v9EfficiencyCard"}}]
