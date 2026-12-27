#!/usr/bin/env python3
"""Cohesive showcase depersonalization helpers for api_digest, error_probe_split, and demo_notices."""
from __future__ import annotations

import contextlib, copy, hashlib, re, sqlite3, subprocess
from pathlib import Path
from typing import Any, Iterator

try:
    from agy_nexus.digest_evidence import humanize_telemetry_identifiers as _humanize_telemetry_identifiers
except ImportError:  # pragma: no cover - standalone script import fallback
    _humanize_telemetry_identifiers = None

_WS_PATH_RE = re.compile(r"(/agentic_workspace/(?:projects|workbooks|configuration)/)([A-Za-z0-9._-]+)")
_WT_PATH_RE = re.compile(r"(?:/(?:home|Users)/[A-Za-z0-9._-]+)?/?\.gemini/antigravity/worktrees/([A-Za-z0-9._-]+)(?:/([A-Za-z0-9._-]+))?")
_MCP_TOOL_RE = re.compile(r"\bmcp__([A-Za-z0-9._-]+)__")
_MCP_FULL_TOOL_RE = re.compile(r"\bmcp__[A-Za-z0-9._-]+__[A-Za-z0-9._-]+\b")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_HEX8_RE = re.compile(r"^[0-9a-f]{8}$", re.I)
_SHORT_ID_TEXT_RE = re.compile(r"(#?)\b([0-9a-f]{8})\b(?!-[0-9a-f]{4}-)", re.I)
_DEFAULT_SALT = b"agy-nexus-v323-public-showcase"
_TEXT_FIELDS = ("rework_takeaway", "error_takeaway", "mcp_takeaway", "change_highlight", "global_summary", "rework_verdict", "top_error_pattern", "idle_mcp_summary", "idle_note")
_SESSION_UUID_KEYS = frozenset({"conv_id", "conversation_id", "session_id", "latest_session_id", "top_session_id", "claimed_by_conversation_id", "target_conversation_id", "rollover_from"})
_FALLBACK_TELEMETRY_MAP = {"unused_mcps": "unused MCPs", "active_run_errors": "active-run errors", "active_run_error_count": "active-run errors", "startup_probes": "startup probes", "startup_probe_count": "startup probes", "failed_tool_steps": "failed tool steps", "timeout_stream_drop": "stream drops", "provider_overload_5xx": "provider overload 5xx", "low_cache_sessions": "low-cache sessions", "module_label": "module", "session_short_id": "session ID"}
_FALLBACK_HUMANIZE_RE = re.compile(r"(?i:https?|file)://[^\s<>\"'`)\]]+|\[[A-Z0-9_]+\]|(?:[A-Za-z]:)?[/\\]?(?:[A-Za-z0-9_.~<>-]+[/\\])+[A-Za-z0-9_.<>-]+|[A-Za-z0-9][A-Za-z0-9_.-]*\.(?i:py|js|jsx|ts|tsx|css|scss|less|html|htm|md|json|jsonl|yml|yaml|toml|txt|sh|bash|sql|cjs|mjs|xml|svg|png|jpg|jpeg|webp|log|ini|cfg|conf|lock|env|rs|go|rb|java|c|h|cpp|hpp|pyi|vue|svelte)\b|(?<![A-Za-z0-9_])([A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+)(?![A-Za-z0-9_])")

def _get_short_id_map(dp: Any, short_id_map: dict[str, str] | None = None) -> dict[str, str]:
    if short_id_map is not None: return short_id_map
    if dp is None: return {}
    smap = getattr(dp, "_short_id_map", None)
    if not isinstance(smap, dict):
        smap = {}
        try: dp._short_id_map = smap
        except AttributeError: pass
    return smap

def _get_aliased_shorts(dp: Any) -> set[str]:
    if dp is None: return set()
    aset = getattr(dp, "_aliased_short_ids", None)
    if not isinstance(aset, set):
        aset = set()
        try: dp._aliased_short_ids = aset
        except AttributeError: pass
    return aset

def register_uuid_short_id(raw_uuid: str, dp: Any, short_id_map: dict[str, str] | None = None) -> str:
    """Alias a full 36-char UUID via dp.uuid_alias and register raw[:8] -> alias[:8] in short_id_map."""
    raw = str(raw_uuid or "").strip()
    if not raw or dp is None: return raw
    if not _UUID_RE.fullmatch(raw): return str(dp.uuid_alias(raw))
    low, smap, aset = raw.lower(), _get_short_id_map(dp, short_id_map), _get_aliased_shorts(dp)
    if isinstance((au := getattr(dp, "_aliased_uuids", None)), set) and low in au:
        aset.add(low[:8])
        return low
    aliased = str(dp.uuid_alias(raw)).lower()
    if (raw8 := low[:8]) not in aset: smap.setdefault(raw8, aliased[:8])
    aset.add(aliased[:8])
    return aliased

def alias_short_id(short8: str, dp: Any = None, short_id_map: dict[str, str] | None = None, *, salt: bytes = _DEFAULT_SALT) -> str:
    """Deterministically alias an 8-hex session short ID via short_id_map or deterministic hash fallback."""
    raw = str(short8 or "").strip()
    if not raw: return ""
    low, smap, aset = raw.lower(), _get_short_id_map(dp, short_id_map), _get_aliased_shorts(dp)
    if low in aset or (low not in smap and any(v == low for v in smap.values())): return low
    if low in smap: aset.add(smap[low]); return smap[low]
    if _HEX8_RE.fullmatch(low):
        alias = str(dp.sha_alias(f"short8:{low}"))[:8].lower() if (dp is not None and hasattr(dp, "sha_alias")) else hashlib.sha256(salt + f"short8:{low}".encode("utf-8")).hexdigest()[:8].lower()
        smap[low] = alias
        aset.add(alias)
        return alias
    return str(dp.scrub_text(raw)) if (dp is not None and hasattr(dp, "scrub_text")) else raw

def _scan_dir_uuids(path: Any, dp: Any, smap: dict[str, str], *, suffix: str = "") -> None:
    if not path: return
    try:
        p = Path(path)
        if not p.is_dir(): return
        for entry in p.iterdir():
            cand = entry.stem if suffix else entry.name
            if (not suffix or entry.suffix == suffix) and _UUID_RE.fullmatch(cand):
                register_uuid_short_id(cand, dp, smap)
    except OSError: pass

def collect_short_id_map(payload: Any, dp: Any, *, brain_dir: Any = None, db_file: Any = None, data_dir: Any = None, short_id_map: dict[str, str] | None = None) -> dict[str, str]:
    """Pre-register every known real session UUID from brain, SQLite, conversations, and payload into short_id_map."""
    smap = _get_short_id_map(dp, short_id_map)
    _scan_dir_uuids(brain_dir, dp, smap)
    if data_dir: _scan_dir_uuids(Path(data_dir) / "conversations", dp, smap, suffix=".pb")
    if db_file:
        try:
            dbp = Path(db_file)
            if dbp.is_file() and not dbp.is_symlink():
                with contextlib.closing(sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)) as con:
                    for (cid,) in con.execute("SELECT conversation_id FROM conversation_summaries"):
                        if cid and _UUID_RE.fullmatch(str(cid).strip()): register_uuid_short_id(str(cid), dp, smap)
        except Exception: pass
    stack = [payload]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if isinstance(v, str) and k in _SESSION_UUID_KEYS and _UUID_RE.fullmatch(v.strip()):
                    register_uuid_short_id(v, dp, smap)
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(cur, list):
            stack.extend(x for x in cur if isinstance(x, (dict, list)))
    return smap

def scrub_short_ids_in_text(text: str, short_id_map: dict[str, str], dp: Any = None) -> str:
    """Replace exact known 8-hex session short IDs (including #short8 prefixes) in text."""
    if not text or not short_id_map: return text
    aset = _get_aliased_shorts(dp)
    def _rep(m: re.Match[str]) -> str:
        low = m.group(2).lower()
        return m.group(0) if (low in aset or low not in short_id_map) else f"{m.group(1)}{short_id_map[low]}"
    return _SHORT_ID_TEXT_RE.sub(_rep, text)

def scrub_digest_telemetry_terms(text: str) -> str:
    """Humanize snake_case telemetry identifiers in digest prose while keeping paths, filenames, and mcp__ tool names."""
    raw = str(text or "")
    if not raw or "_" not in raw: return raw
    fn = _humanize_telemetry_identifiers or (lambda t: _FALLBACK_HUMANIZE_RE.sub(lambda m: (_FALLBACK_TELEMETRY_MAP.get(m.group(1).lower()) or m.group(1).replace("_", " ")) if m.group(1) else m.group(0), t))
    if "mcp__" not in raw: return str(fn(raw))
    parts, pos = [], 0
    for m in _MCP_FULL_TOOL_RE.finditer(raw):
        if m.start() > pos: parts.append(str(fn(raw[pos:m.start()])))
        parts.append(m.group(0)); pos = m.end()
    if pos < len(raw): parts.append(str(fn(raw[pos:])))
    return "".join(parts)

def _alias_wt_match(m: re.Match[str], dp: Any) -> str:
    if hasattr(dp, "alias_workspace_path"): return str(dp.alias_workspace_path(m.group(0)))
    return f"/home/dev/.gemini/antigravity/worktrees/{dp.alias_repo(m.group(1))}" + ("/worktree" if m.group(2) else "")

def _scrub_str(val: str, dp: Any, scrub_dyn_ws_fn: Any, alias_mcp_fn: Any = None, short_id_map: dict[str, str] | None = None) -> str:
    """Scrub workspace/worktree paths, private tokens, UUIDs, short IDs, MCP aliases, and dynamic workspace aliases from text."""
    s = _WS_PATH_RE.sub(lambda m: m.group(1) + dp.alias_repo(m.group(2)), _WT_PATH_RE.sub(lambda m: _alias_wt_match(m, dp), val))
    s = re.sub(r"ghcr\.io/v2/[^/\s\"'\\]+/", "ghcr.io/v2/example-org/", s, flags=re.I)
    if alias_mcp_fn is not None: s = _MCP_TOOL_RE.sub(lambda m: f"mcp__{_alias_mcp(alias_mcp_fn, m.group(1), dp)}__", s)
    out = str(scrub_dyn_ws_fn(dp.scrub_text(s), dp))
    if isinstance(mcp_map := getattr(dp, "_mcp_aliases", None), dict) and mcp_map:
        for raw_s, rep_s in sorted(mcp_map.items(), key=lambda kv: len(str(kv[0])), reverse=True):
            if raw_s: out = re.sub(rf"(?<![A-Za-z0-9_-]){re.escape(str(raw_s))}(?![A-Za-z0-9_-])", str(rep_s), out, flags=re.I)
    smap = _get_short_id_map(dp, short_id_map)
    return scrub_short_ids_in_text(out, smap, dp) if smap else out

def _alias_mcp(alias_mcp_fn: Any, raw_name: Any, dp: Any) -> str:
    """Invoke alias_mcp_fn supporting either (name, dp) or single-arg (name) callables."""
    txt = str(raw_name or "")
    try: return str(alias_mcp_fn(txt, dp))
    except TypeError: return str(alias_mcp_fn(txt))

def _scrub_hotspot(item: dict[str, Any], dp: Any, scrub_dyn_ws_fn: Any, short_id_map: dict[str, str] | None = None) -> dict[str, Any]:
    """Depersonalize a hotspot or low_cache_sessions row in place."""
    raw_pid, raw_pname = str(item.get("project_id") or ""), str(item.get("project_name") or "")
    if "project_id" in item: item["project_id"] = dp.uuid_alias(raw_pid)
    aliased_pname = dp.alias_project_name(raw_pid, raw_pname, raw_pname)
    if "project_name" in item: item["project_name"] = aliased_pname
    rev_slug = next((k for k, v in getattr(dp, "_SLUG_DISPLAY", {}).items() if v == aliased_pname), "")
    slug = rev_slug or (dp.alias_repo(raw_pname or aliased_pname) if (raw_pname or aliased_pname) else "")
    aliased_sid = register_uuid_short_id(raw_sid, dp, short_id_map) if (raw_sid := str(item.get("session_id") or "")) else ""
    if "session_id" in item: item["session_id"] = aliased_sid
    if aliased_sid: item["session_short_id"] = aliased_sid[:8]
    elif item.get("session_short_id"): item["session_short_id"] = alias_short_id(str(item["session_short_id"]), dp, short_id_map)
    if "session_title" in item: item["session_title"] = dp.alias_title(str(item.get("session_title") or ""), slug, aliased_sid or str(item.get("session_short_id") or ""))
    for mk in ("module", "module_label"):
        if isinstance(item.get(mk), str): item[mk] = _scrub_str(item[mk], dp, scrub_dyn_ws_fn, short_id_map=short_id_map)
    return item

def _scrub_probe_sample(sample: dict[str, Any], dp: Any, scrub_dyn_ws_fn: Any, alias_mcp_fn: Any = None, short_id_map: dict[str, str] | None = None) -> dict[str, Any]:
    """Depersonalize an active_samples / active_run_errors sample dict in place."""
    raw_pid, raw_slug = str(sample.get("project_id") or ""), str(sample.get("repo_slug") or "")
    if "project_id" in sample and raw_pid: sample["project_id"] = dp.uuid_alias(raw_pid)
    if "repo_slug" in sample and raw_slug: sample["repo_slug"] = dp.alias_repo(raw_slug)
    slug = str(sample.get("repo_slug") or "")
    if "project_name" in sample and sample.get("project_name"):
        sample["project_name"] = dp.alias_project_name(raw_pid, str(sample["project_name"]), slug)
    cid_val = ""
    for ck in ("conv_id", "session_id", "conversation_id"):
        if sample.get(ck): sample[ck] = register_uuid_short_id(str(sample[ck]), dp, short_id_map); cid_val = cid_val or sample[ck]
    for sk in ("session_short_id", "short_id"):
        if sk in sample:
            if cid_val: sample[sk] = cid_val[:8]
            elif sample.get(sk): sample[sk] = alias_short_id(str(sample[sk]), dp, short_id_map)
    for wk in ("workspace_path", "workspace"):
        if isinstance(sample.get(wk), str) and sample[wk]: sample[wk] = dp.alias_workspace_path(sample[wk], slug)
    if alias_mcp_fn is not None:
        for sk in ("server", "mcp_server"):
            if isinstance(sample.get(sk), str) and sample[sk]: sample[sk] = _alias_mcp(alias_mcp_fn, sample[sk], dp)
    raw_title = str(sample.get("title") or sample.get("session_title") or "")
    new_title = dp.alias_title(raw_title, slug, cid_val or str(sample.get("session_short_id") or "")) if raw_title else ""
    for tk in ("title", "session_title"):
        if tk in sample and sample.get(tk): sample[tk] = new_title
    for dk in ("detail", "message", "module", "module_label"):
        if isinstance(sample.get(dk), str):
            txt = sample[dk].replace(raw_title, new_title) if (raw_title and dk in ("detail", "message")) else sample[dk]
            sample[dk] = _scrub_str(txt, dp, scrub_dyn_ws_fn, alias_mcp_fn, short_id_map)
    return sample

def _scrub_digest_prose(val: str, dp: Any, scrub_dyn_ws_fn: Any, alias_mcp_fn: Any, short_id_map: dict[str, str] | None) -> str:
    return scrub_digest_telemetry_terms(_scrub_str(val, dp, scrub_dyn_ws_fn, alias_mcp_fn, short_id_map))

def _scrub_insight_val(val: Any, dp: Any, alias_mcp_fn: Any, scrub_dyn_ws_fn: Any, key: str = "", short_id_map: dict[str, str] | None = None, *, humanize_prose: bool = False) -> Any:
    if isinstance(val, str):
        if alias_mcp_fn is not None and key in ("server", "mcp_server"): return _alias_mcp(alias_mcp_fn, val, dp)
        if key in ("project_id", "session_id", "conv_id", "conversation_id"): return register_uuid_short_id(val, dp, short_id_map) if key != "project_id" else dp.uuid_alias(val)
        if key in ("session_short_id", "short_id"): return alias_short_id(val, dp, short_id_map)
        return _scrub_digest_prose(val, dp, scrub_dyn_ws_fn, alias_mcp_fn, short_id_map) if (humanize_prose and key not in ("evaluated_at", "timestamp", "period")) else _scrub_str(val, dp, scrub_dyn_ws_fn, alias_mcp_fn, short_id_map)
    if isinstance(val, list): return [_alias_mcp(alias_mcp_fn, x, dp) if (alias_mcp_fn is not None and key == "idle_mcps" and isinstance(x, str)) else _scrub_insight_val(x, dp, alias_mcp_fn, scrub_dyn_ws_fn, short_id_map=short_id_map, humanize_prose=humanize_prose) for x in val]
    return {k: _scrub_insight_val(v, dp, alias_mcp_fn, scrub_dyn_ws_fn, k, short_id_map=short_id_map, humanize_prose=humanize_prose) for k, v in val.items()} if isinstance(val, dict) else val

def depersonalize_api_digest(ad: Any, dp: Any, alias_mcp_fn: Any, scrub_dyn_ws_fn: Any, *, short_id_map: dict[str, str] | None = None, scrub_val_fn: Any = None) -> Any:
    """Depersonalize api_digest hotspots, MCP lists, takeaways, project_insights, scoped_summaries, and error_probe_split."""
    if not isinstance(ad, dict): return ad
    out = copy.deepcopy(ad)
    out.pop("api_key", None)
    smap = collect_short_id_map(out, dp, short_id_map=short_id_map)
    for pk in ("project_id", "last_scope_project_id"):
        if out.get(pk): out[pk] = dp.uuid_alias(str(out[pk]))
    for lk in ("hotspots", "global_hotspots", "low_cache_sessions", "rework_hotspots"):
        if isinstance(out.get(lk), list): out[lk] = [_scrub_hotspot(r, dp, scrub_dyn_ws_fn, smap) if isinstance(r, dict) else r for r in out[lk]]
    if isinstance(out.get("hotspots_by_project"), dict):
        out["hotspots_by_project"] = {dp.uuid_alias(str(pid)): ([_scrub_hotspot(r, dp, scrub_dyn_ws_fn, smap) if isinstance(r, dict) else r for r in rows] if isinstance(rows, list) else rows) for pid, rows in out["hotspots_by_project"].items()}
    if isinstance(out.get("unused_mcps"), list):
        for r in out["unused_mcps"]:
            if isinstance(r, dict) and isinstance(r.get("server"), str): r["server"] = _alias_mcp(alias_mcp_fn, r["server"], dp)
    if isinstance(out.get("idle_mcps"), list):
        out["idle_mcps"] = [_alias_mcp(alias_mcp_fn, s, dp) if isinstance(s, str) else s for s in out["idle_mcps"]]
    if isinstance((eps := out.get("error_probe_split")), dict) and isinstance(eps.get("active_samples"), list):
        eps["active_samples"] = [_scrub_probe_sample(s, dp, scrub_dyn_ws_fn, alias_mcp_fn, smap) if isinstance(s, dict) else (_scrub_str(s, dp, scrub_dyn_ws_fn, alias_mcp_fn, smap) if isinstance(s, str) else s) for s in eps["active_samples"]]
    for fk in _TEXT_FIELDS:
        if isinstance(out.get(fk), str): out[fk] = _scrub_digest_prose(out[fk], dp, scrub_dyn_ws_fn, alias_mcp_fn, smap)
    if isinstance(out.get("project_insights"), dict):
        out["project_insights"] = {dp.uuid_alias(str(pid)): _scrub_insight_val(pdata, dp, alias_mcp_fn, scrub_dyn_ws_fn, short_id_map=smap, humanize_prose=True) for pid, pdata in out["project_insights"].items()}
    if isinstance(out.get("scoped_summaries"), dict):
        ss_out: dict[str, Any] = {}
        for sk, sdata in out["scoped_summaries"].items():
            sk_s = str(sk)
            if "|" in sk_s:
                raw_pid, rest = sk_s.split("|", 1)
                new_sk = f"{dp.uuid_alias(raw_pid) if raw_pid else ''}|{rest}"
            else:
                new_sk = str(dp.scrub_text(sk_s))
            ss_out[new_sk] = _scrub_insight_val(sdata, dp, alias_mcp_fn, scrub_dyn_ws_fn, short_id_map=smap, humanize_prose=True)
        out["scoped_summaries"] = ss_out
    return scrub_val_fn(out, dp) if scrub_val_fn is not None else out

def depersonalize_error_summary_probes(es: Any, dp: Any, scrub_dyn_ws_fn: Any, *, short_id_map: dict[str, str] | None = None) -> Any:
    """Scrub active_run_errors samples inside an error_summary dict."""
    if not isinstance(es, dict) or not isinstance(es.get("active_run_errors"), dict): return es
    out = copy.deepcopy(es)
    smap = collect_short_id_map(out, dp, short_id_map=short_id_map)
    if isinstance((are := out["active_run_errors"]).get("samples"), list):
        are["samples"] = [_scrub_probe_sample(s, dp, scrub_dyn_ws_fn, short_id_map=smap) if isinstance(s, dict) else s for s in are["samples"]]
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
    """Return a 1-element depersonalized sample build_status notice list."""
    ver = str(version_str or "").strip().lstrip("v") or "5.6.1"
    return [{"frame_v": 1, "id": "ntc_demo_build", "event": "build_status", "severity": "info", "title": "Overwatch Studio Ready", "body": f"Synced v{ver} demo telemetry, factual Efficiency tiles, and scoped ledger.", "url": "/web#analytics", "dismissed": False, "data": {"trigger_source": "demo"}}]


_PERSONAL_UUID_HASHES_12: frozenset[str] = frozenset({
    "7c8ebbddeec7", "ba60509a2ddb", "c1b89ab27da4", "0d46f372b8dc", "99579e2ece05", "597c9cf08f03", "18a8043000b0",
})
_PERSONAL_REPO_HASHES_12: frozenset[str] = frozenset({
    "7bc9ba82f9d5", "b69a2bdcf5ff", "d396a96031bc", "64901a58c808", "b0f87c4ded5e", "d16752ece09b",
})
_PERSONAL_HOST_HASH_12: str = "a88c0e9641a6"
_PERSONAL_UUID_SCAN_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f])", re.I)
_PERSONAL_SPAN_SCAN_RE = re.compile(r"[a-z0-9_.-]{6,}", re.I)
_HOST_BOUNDARY_PREV_RE = re.compile(r"[a-z0-9._-]", re.I)
_ALLOWED_HOST_SUFFIX_RE = re.compile(r"/agy-nexus-mcp(?![A-Za-z0-9_-])", re.I)
_HYGIENE_SKIP_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff2", ".db", ".sqlite"})
_HYGIENE_FALLBACK_DIRS = ("src", "web", "scripts", "docs", "agents", "skills", "tests")
_HYGIENE_MAX_BYTES = 2 * 1024 * 1024


def _sha12(raw: str) -> str:
    return hashlib.sha256(raw.lower().encode("utf-8")).hexdigest()[:12]


def _iter_delim_windows(text: str, start: int, end: int, sep: str, max_len: int = 160) -> Iterator[tuple[int, int]]:
    parts: list[tuple[int, int]] = []
    pos = start
    while pos < end:
        nxt = text.find(sep, pos, end)
        if nxt == -1:
            parts.append((pos, end))
            break
        if pos < nxt:
            parts.append((pos, nxt))
        pos = nxt + 1
    for i, (s, _) in enumerate(parts):
        for j in range(i, len(parts)):
            e = parts[j][1]
            if e - s > max_len:
                break
            yield s, e


def find_personal_identifier_leaks(text: str) -> list[str]:
    """Scan text for hashed personal UUIDs, repo slugs, or bare/prefixed personal Pages hosts."""
    if not text:
        return []
    seen: set[str] = set()
    leaks: list[str] = []
    sha_seen: set[str] = set()
    host_hit = False

    def _add(code: str) -> None:
        if code not in seen:
            seen.add(code)
            leaks.append(code)

    def _check_tok(tok: str) -> bool:
        nonlocal host_hit
        tl = tok.lower()
        if tl in sha_seen:
            return False
        sha_seen.add(tl)
        h12 = _sha12(tl)
        if h12 in _PERSONAL_REPO_HASHES_12:
            _add(f"banned_personal_repo:{h12}")
        if h12 == _PERSONAL_HOST_HASH_12:
            host_hit = True
            return True
        return False

    for raw_u in set(_PERSONAL_UUID_SCAN_RE.findall(text)):
        h12 = _sha12(raw_u)
        if h12 in _PERSONAL_UUID_HASHES_12:
            _add(f"banned_personal_uuid:{h12}")

    host_cands: set[str] = set()
    for span in set(_PERSONAL_SPAN_SCAN_RE.findall(text)):
        if "." not in span and "-" not in span and "_" not in span:
            if _check_tok(span):
                host_cands.add(span.lower())
            continue
        pos, span_end = 0, len(span)
        while pos < span_end:
            nxt = span.find("_", pos, span_end)
            c_end = span_end if nxt == -1 else nxt
            if pos < c_end:
                seen_sub: set[tuple[int, int]] = set()
                for ds, de in _iter_delim_windows(span, pos, c_end, "."):
                    for ss, se in _iter_delim_windows(span, ds, de, "-"):
                        if se - ss >= 6 and (ss, se) not in seen_sub:
                            seen_sub.add((ss, se))
                            if _check_tok(span[ss:se]):
                                host_cands.add(span[ss:se].lower())
                if "-" in span[pos:c_end] and "." in span[pos:c_end]:
                    for ss, se in _iter_delim_windows(span, pos, c_end, "-"):
                        if se - ss >= 6 and (ss, se) not in seen_sub:
                            seen_sub.add((ss, se))
                            if _check_tok(span[ss:se]):
                                host_cands.add(span[ss:se].lower())
            pos = (c_end + 1) if nxt != -1 else span_end

    if host_hit:
        host_code = f"banned_personal_host:{_PERSONAL_HOST_HASH_12}"
        for sm in _PERSONAL_SPAN_SCAN_RE.finditer(text):
            if host_code in seen: break
            if not any(h in text[sm.start():sm.end()].lower() for h in host_cands): continue
            pos, span_end = sm.start(), sm.end()
            while pos < span_end and host_code not in seen:
                nxt = text.find("_", pos, span_end)
                c_end = span_end if nxt == -1 else nxt
                if pos < c_end:
                    seen_sub = set()
                    for ds, de in _iter_delim_windows(text, pos, c_end, "."):
                        for ss, se in _iter_delim_windows(text, ds, de, "-"):
                            if se - ss >= 6 and (ss, se) not in seen_sub and text[ss:se].lower() in host_cands:
                                seen_sub.add((ss, se))
                                prev_ok = ss == 0 or not _HOST_BOUNDARY_PREV_RE.match(text[ss - 1])
                                if not (prev_ok and _ALLOWED_HOST_SUFFIX_RE.match(text, se)): _add(host_code)
                    if "-" in text[pos:c_end] and "." in text[pos:c_end]:
                        for ss, se in _iter_delim_windows(text, pos, c_end, "-"):
                            if se - ss >= 6 and (ss, se) not in seen_sub and text[ss:se].lower() in host_cands:
                                seen_sub.add((ss, se))
                                prev_ok = ss == 0 or not _HOST_BOUNDARY_PREV_RE.match(text[ss - 1])
                                if not (prev_ok and _ALLOWED_HOST_SUFFIX_RE.match(text, se)): _add(host_code)
                pos = (c_end + 1) if nxt != -1 else span_end
    return leaks


def scan_repo_source_hygiene(repo_root: Path) -> list[str]:
    """Check git-tracked (or fallback workspace) text files for leaked personal UUIDs, repo slugs, or bare hosts."""
    rel_paths: list[str] = []
    try:
        proc = subprocess.run(["git", "-C", str(repo_root), "ls-files"], capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            rel_paths = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    except OSError:
        pass
    if not rel_paths:
        for sub in _HYGIENE_FALLBACK_DIRS:
            base = repo_root / sub
            if base.is_dir():
                rel_paths.extend(p.relative_to(repo_root).as_posix() for p in base.rglob("*") if p.is_file())
    findings: list[str] = []
    for rel in sorted(set(rel_paths)):
        fp = repo_root / rel
        if not fp.is_file() or fp.is_symlink() or fp.suffix.lower() in _HYGIENE_SKIP_EXTS:
            continue
        try:
            if fp.stat().st_size > _HYGIENE_MAX_BYTES:
                continue
            txt = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        findings.extend(f"{rel}: {leak}" for leak in find_personal_identifier_leaks(txt))
    return sorted(findings)

