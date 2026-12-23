#!/usr/bin/env python3
"""agy_nexus.git_attribution — 3-Tier Git Commit Attribution & Branch/Session Effort Rollups."""
from __future__ import annotations

from collections import deque
import copy, json, re
from pathlib import Path
from typing import Any

from agy_nexus.config import AGY_BG_DIR, AGY_BRAIN_DIR
from agy_nexus.git_topology import _author_initials, run_git_readonly
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.media_discovery import parse_iso_epoch
from agy_nexus.model_pricing import classify_model_key, get_model_specs_map
from agy_nexus.sessions import load_active_job_cids, normalize_session_run_state

ROLLOVER_SEAM_STEPS = 700
_TRAILER_VAL_RE = re.compile(r"\A[A-Za-z0-9_.:-]{4,80}\Z")
_SHA_HEX_RE = re.compile(r"\A[0-9a-f]{7,40}\Z")
_SHA8_RE = re.compile(r"\A[0-9a-f]{8,40}\Z")

def extract_git_trailers(raw_trailer_block: str) -> dict[str, str]:
    """Parse git %(trailers:unfold,separator=%x1c) block for Agy-Session and Agy-Handoff."""
    if not isinstance(raw_trailer_block, str) or not raw_trailer_block: return {}
    out: dict[str, str] = {}
    for line in re.split(r"[\x1c\n]", raw_trailer_block):
        if ":" not in line: continue
        k_raw, _, v_raw = line.partition(":")
        k_clean, v_clean = k_raw.strip(" ").lower(), v_raw.strip(" ")
        if k_clean == "agy-session" and _TRAILER_VAL_RE.fullmatch(v_clean): out["agy_session"] = v_clean
        elif k_clean == "agy-handoff" and _TRAILER_VAL_RE.fullmatch(v_clean): out["agy_handoff"] = v_clean
    return out

def _iter_pos_items(src: Any) -> list[tuple[str, float]]:
    if not isinstance(src, dict) or not src: return []
    out: list[tuple[str, float]] = []
    for k, v in src.items():
        if isinstance(v, bool): continue
        try: fv = float(v or 0.0)
        except (TypeError, ValueError): continue
        if fv > 0.0: out.append((str(k), fv))
    return out

def resolve_dominant_model(
    model_counts: dict[str, int | float] | None = None, model_tokens: dict[str, int | float] | None = None,
    model_cost_micros: dict[str, int | float] | None = None, fallback: str = "",
) -> tuple[str, str]:
    """Return (canonical_model_key, human_label) for the dominant model across usage maps."""
    specs = get_model_specs_map()
    for src in (model_cost_micros, model_tokens, model_counts):
        agg: dict[str, float] = {}
        for raw_k, fv in _iter_pos_items(src):
            mk = classify_model_key(raw_k)
            agg[mk] = agg.get(mk, 0.0) + fv
        if agg:
            best = max(agg.items(), key=lambda kv: (kv[1], kv[0]))[0]
            return best, str((specs.get(best) or {}).get("label") or best)
    if fb := str(fallback or "").strip():
        mk = classify_model_key(fb)
        return mk, str((specs.get(mk) or {}).get("label") or mk)
    return "", ""

def compute_quota_pool_split(
    model_cost_micros: dict[str, int | float] | None, model_tokens: dict[str, int | float] | None = None,
    model_counts: dict[str, int | float] | None = None, direct_api_micros: int = 0,
) -> dict[str, float]:
    """Resolve Google vs Partner vs Direct API percentage split summing cleanly to 100.0."""
    specs = get_model_specs_map()
    buckets, chosen_idx = {"google": 0.0, "partner": 0.0, "api": 0.0}, -1
    for idx, src in enumerate((model_cost_micros, model_tokens, model_counts)):
        tmp = {"google": 0.0, "partner": 0.0, "api": 0.0}
        for raw_k, fv in _iter_pos_items(src):
            low = raw_k.strip().lower()
            if low in ("api", "direct_api"): tmp["api"] += fv
            else:
                pk = str((specs.get(classify_model_key(raw_k)) or {}).get("pool_key") or "google").strip().lower()
                tmp["google" if pk == "google" else ("api" if pk in ("api", "direct_api") else "partner")] += fv
        if sum(tmp.values()) > 0.0: buckets, chosen_idx = tmp, idx; break
    if chosen_idx in (-1, 0): buckets["api"] += max(0.0, float(direct_api_micros or 0))
    vals = [buckets["google"], buckets["partner"], buckets["api"]]
    if (tot := sum(vals)) <= 0.0: return {"google_pct": 0.0, "partner_pct": 0.0, "api_pct": 0.0}
    pcts = [round((v / tot) * 100.0, 1) for v in vals]
    if abs(diff := round(100.0 - sum(pcts), 1)) >= 0.05:
        imax = max((i for i in range(3) if vals[i] > 0.0), key=lambda i: (vals[i], -i))
        pcts[imax] = round(max(0.0, pcts[imax] + diff), 1)
    return {"google_pct": pcts[0], "partner_pct": pcts[1], "api_pct": pcts[2]}

def _resolve_inputs(ledger_ctx: dict[str, Any] | None, handoffs: list[dict[str, Any]] | None, brain_dir: Path | None) -> tuple[Path, dict[str, Any], list[dict[str, Any]]]:
    eff_brain = brain_dir or AGY_BRAIN_DIR
    if ledger_ctx is not None:
        eff_ctx = dict(ledger_ctx)
    else:
        cc: dict[str, Any] = {}; cl: dict[str, Any] = {}
        try:
            from agy_nexus.telemetry_scanner import scan_transcript_stats
            cc = scan_transcript_stats(eff_brain, AGY_BG_DIR)
        except Exception: pass
        try:
            from agy_nexus.cost_ledger import load_cost_ledger
            cl = load_cost_ledger(AGY_BG_DIR)
        except Exception: pass
        eff_ctx = {"conv_cache": cc, "db_convs": {}, "retired_cids": set(), "tree_bundle": {}, "cost_ledger": cl}
    if eff_ctx.get("active_job_cids") is None:
        eff_ctx["active_job_cids"] = load_active_job_cids()
    if handoffs is not None:
        eff_ho = list(handoffs)
    else:
        try:
            from agy_nexus.handoff_queue_store import _read_index_unlocked
            eff_ho = list((_read_index_unlocked(AGY_BG_DIR) or {}).get("tickets") or [])
        except Exception: eff_ho = []
    return eff_brain, eff_ctx, eff_ho

def _scan_retired_manifests(brain_dir: Path) -> tuple[set[str], dict[str, str], list[tuple[str, str]]]:
    """Scan brain_dir/*/RETIRED.json safely (no symlinks/traversal) and map final_commit_sha -> cid."""
    retired_cids: set[str] = set(); exact_map: dict[str, str] = {}; prefix_list: list[tuple[str, str]] = []
    try:
        if not brain_dir.exists() or brain_dir.is_symlink() or not brain_dir.is_dir(): return retired_cids, exact_map, prefix_list
        base = brain_dir.resolve()
        for entry in sorted(brain_dir.iterdir(), key=lambda p: p.name):
            cid, target = entry.name, entry / "RETIRED.json"
            if cid in (".", "..") or any(ch in cid for ch in ("/", "\\", "\x00")) or entry.is_symlink() or not entry.is_dir() or target.is_symlink() or not target.is_file(): continue
            try:
                if not target.resolve().is_relative_to(base): continue
                data = json.loads(target.read_text(encoding="utf-8", errors="replace"))
            except Exception: continue
            if not isinstance(data, dict): continue
            eff_cid = str(data.get("conversation_id") or cid).strip() or cid
            retired_cids.add(eff_cid)
            if _SHA8_RE.fullmatch(sha := str(data.get("final_commit_sha") or "").strip().lower()):
                if len(sha) == 40: exact_map.setdefault(sha, eff_cid)
                prefix_list.append((sha, eff_cid))
    except OSError: pass
    return retired_cids, exact_map, prefix_list

def _tree_session_lookup(tree_bundle: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {cid: s for p in (tree_bundle.get("projects") or ()) if isinstance(p, dict) for s in (p.get("sessions") or ()) if isinstance(s, dict) and (cid := str(s.get("conversation_id") or "").strip())}

def _safe_float(val: Any) -> float:
    try: return 0.0 if isinstance(val, bool) or val is None or val == "" else float(val)
    except (TypeError, ValueError): return 0.0

def _coerce_cascade_status(raw: Any, *, is_running: bool = False, not_fully_idle: bool = False, killed: bool = False) -> str:
    if killed: return "KILLED"
    st = str(raw or "").strip().upper()
    if st.startswith("CASCADE_RUN_STATUS_"): st = st.removeprefix("CASCADE_RUN_STATUS_") or "IDLE"
    return ("RUNNING" if (is_running or not_fully_idle) else "IDLE") if not st else st

def _normalize_raw_run_state(
    cid: str, tree_sess: dict[str, Any], db_meta: dict[str, Any], cdata: dict[str, Any],
    *, retired_cids: set[str], active_job_cids: set[str], now_ts: float | None = None,
) -> tuple[str, bool, bool, float, bool]:
    """Normalize session run state via active jobs, activity age, and CASCADE_RUN_STATUS_* mapping while preserving RETIRED."""
    ts_st, db_st = str(tree_sess.get("status") or "").strip().upper(), str(db_meta.get("status") or "").strip().upper()
    is_ret = bool(cid in retired_cids or tree_sess.get("is_retired") or db_meta.get("is_retired") or ts_st in ("RETIRED", "CASCADE_RUN_STATUS_RETIRED") or db_st in ("RETIRED", "CASCADE_RUN_STATUS_RETIRED"))
    last_ts = _safe_float(tree_sess.get("last_updated_ts")) or _safe_float(db_meta.get("last_updated_ts")) or parse_iso_epoch(str(tree_sess.get("last_updated") or db_meta.get("last_modified") or "")) or _safe_float(cdata.get("mtime"))
    has_job = cid in active_job_cids
    if is_ret: return "RETIRED", False, True, last_ts, has_job
    if db_meta.get("killed") or tree_sess.get("killed") or ts_st in ("KILLED", "CASCADE_RUN_STATUS_KILLED") or db_st in ("KILLED", "CASCADE_RUN_STATUS_KILLED"): return "KILLED", False, False, last_ts, has_job
    if has_job: return "RUNNING", True, False, last_ts, True
    if ts_st or tree_sess.get("is_running") or tree_sess.get("not_fully_idle"): cand = _coerce_cascade_status(ts_st, is_running=bool(tree_sess.get("is_running")), not_fully_idle=bool(tree_sess.get("not_fully_idle")))
    else: cand = _coerce_cascade_status(db_st, not_fully_idle=bool(db_meta.get("not_fully_idle"))) if db_meta else "IDLE"
    norm_st, is_run = normalize_session_run_state(cand, is_retired=False, last_ts=last_ts, has_active_job=False, now_ts=now_ts)
    return norm_st, is_run, False, last_ts, False

def _extract_session_raw_stats(cid: str, ledger_ctx: dict[str, Any], tree_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    conv_cache, db_convs, cl_raw = ledger_ctx.get("conv_cache") or {}, ledger_ctx.get("db_convs") or {}, ledger_ctx.get("cost_ledger") or {}
    cost_convs = cl_raw.get("conversations") if isinstance(cl_raw.get("conversations"), dict) else cl_raw
    cdata = conv_cache.get(cid) if isinstance(conv_cache.get(cid), dict) else {}
    db_meta = db_convs.get(cid) if isinstance(db_convs.get(cid), dict) else {}
    tree_sess, cl_entry = tree_map.get(cid) or {}, cost_convs.get(cid) if isinstance(cost_convs.get(cid), dict) else {}
    cl_steps = cl_tokens = cl_u = cl_c = 0; cl_mc: dict[str, int] = {}; cl_mt: dict[str, int] = {}; cl_mm: dict[str, int] = {}
    for dmap in (cl_entry.get("by_date_model") or {}).values():
        for mk, mv in (dmap.items() if isinstance(dmap, dict) else ()):
            if not isinstance(mv, dict): continue
            st, tk, cm = int(mv.get("steps") or 0), int(mv.get("tokens") or 0), int(mv.get("cost_usd_micros") or 0)
            cl_steps += st; cl_tokens += tk; cl_u += int(mv.get("uncached_input_tokens") or 0); cl_c += int(mv.get("cached_input_tokens") or 0)
            cl_mc[mk], cl_mt[mk], cl_mm[mk] = cl_mc.get(mk, 0) + st, cl_mt.get(mk, 0) + tk, cl_mm.get(mk, 0) + cm
    sum_d = lambda m: sum(int(v or 0) for v in m.values() if not isinstance(v, bool)) if isinstance(m, dict) else 0
    ts = cdata.get("token_breakdown") if isinstance(cdata.get("token_breakdown"), (list, tuple)) else []
    u_in, c_in, out_t = (int(ts[0] or 0), int(ts[1] or 0), int(ts[2] or 0) if len(ts) >= 3 else 0) if len(ts) >= 2 else (cl_u, cl_c, 0)
    api_map, active_raw = ledger_ctx.get("direct_api_by_conv") or {}, ledger_ctx.get("active_job_cids")
    active_jobs = load_active_job_cids() if active_raw is None else set(active_raw)
    norm_st, is_run, is_ret, last_ts, has_job = _normalize_raw_run_state(cid, tree_sess, db_meta, cdata, retired_cids=set(ledger_ctx.get("retired_cids") or ()), active_job_cids=active_jobs, now_ts=ledger_ctx.get("now_ts"))
    return {
        "steps": sum_d(cdata.get("day_steps")) or int(db_meta.get("step_count") or tree_sess.get("step_count") or cl_steps or 0),
        "tool_calls": sum_d(cdata.get("day_tools")), "tokens": sum_d(cdata.get("day_tokens")) or ((u_in + c_in + out_t) if ts else cl_tokens),
        "uncached_in": u_in, "cached_in": c_in, "model_counts": cdata.get("model_counts") or cl_mc, "model_tokens": cdata.get("model_tokens") or cl_mt, "model_cost_micros": cdata.get("model_cost_micros") or cl_mm,
        "direct_api_micros": int(api_map.get(cid) or 0) if isinstance(api_map, dict) else 0, "fallback_model": str(cdata.get("last_conv_model") or cdata.get("job_model") or db_meta.get("model") or ""),
        "title": str(tree_sess.get("title") or db_meta.get("title") or cl_entry.get("title") or ""),
        "raw_status": norm_st, "is_running": is_run, "is_retired": is_ret, "last_ts": last_ts, "has_active_job": has_job, "now_ts": ledger_ctx.get("now_ts"),
    }

def _resolve_session_status(cid: str, raw: dict[str, Any], tickets: list[dict[str, Any]], retired_cids: set[str], brain_dir: Path | None) -> str:
    raw_st_in = str(raw.get("raw_status") or "").strip().upper()
    is_ret = cid in retired_cids or bool(raw.get("is_retired")) or raw_st_in in ("RETIRED", "CASCADE_RUN_STATUS_RETIRED")
    if not is_ret and brain_dir is not None:
        from agy_nexus.retirement import is_session_retired
        is_ret = is_session_retired(cid, brain_dir)
    if is_ret: return "RETIRED"
    cand = _coerce_cascade_status(raw_st_in, is_running=bool(raw.get("is_running")), not_fully_idle=bool(raw.get("not_fully_idle")), killed=bool(raw.get("killed")))
    if cand != "KILLED" and bool(raw.get("has_active_job")): return "RUNNING"
    norm_st, is_run = normalize_session_run_state(cand, is_retired=False, last_ts=_safe_float(raw.get("last_ts")), has_active_job=bool(raw.get("has_active_job")), now_ts=raw.get("now_ts"))
    if is_run or norm_st == "RUNNING": return "RUNNING"
    t_st = {str(t.get("status") or "").strip().upper() for t in tickets}
    if "IN_WORK" in t_st: return "IN_WORK"
    if "STAGED" in t_st and norm_st in ("", "IDLE"): return "STAGED"
    if "COMPLETED" in t_st and norm_st in ("", "IDLE", "COMPLETED"): return "COMPLETED"
    return norm_st if norm_st in ("RETIRED", "RUNNING", "IDLE", "COMPLETED", "IN_WORK", "STAGED") else "IDLE"

def _build_context_budget(steps: int) -> dict[str, Any]:
    return {"steps": steps, "rollover_seam_steps": ROLLOVER_SEAM_STEPS, "budget_pct": round((steps / float(ROLLOVER_SEAM_STEPS)) * 100.0, 1), "at_risk": steps >= 560, "health": "rollover_due" if steps >= 700 else ("warning" if steps >= 560 else "healthy")}

def build_session_effort_metrics(
    cid: str, *, ledger_ctx: dict[str, Any], handoffs_by_cid: dict[str, list[dict[str, Any]]],
    brain_dir: Path | None = None, fallback_added: int = 0, fallback_deleted: int = 0,
) -> dict[str, Any]:
    """Compute steps, 700-step context budget, cache hit %, dominant model, pool split, and LOC for cid."""
    ctx = ledger_ctx or {}
    raw = _extract_session_raw_stats(cid, ctx, _tree_session_lookup(ctx.get("tree_bundle") or {}))
    tickets = list((handoffs_by_cid or {}).get(cid) or [])
    primary_t, denom = tickets[-1] if tickets else {}, raw["uncached_in"] + raw["cached_in"]
    dom_mk, dom_lbl = resolve_dominant_model(raw["model_counts"], raw["model_tokens"], raw["model_cost_micros"], fallback=raw["fallback_model"])
    t_add = sum(int(t.get("authored_added") or (t.get("git_bounds") or {}).get("authored_added") or 0) for t in tickets)
    t_del = sum(int(t.get("authored_deleted") or (t.get("git_bounds") or {}).get("authored_deleted") or 0) for t in tickets)
    has_bounds = any(("authored_added" in t or isinstance(t.get("git_bounds"), dict)) for t in tickets) and (t_add > 0 or t_del > 0)
    return {
        "conversation_id": cid, "steps": raw["steps"], "context_budget": _build_context_budget(raw["steps"]),
        "tool_calls": raw["tool_calls"], "tokens": raw["tokens"],
        "cache_hit_pct": round((raw["cached_in"] / denom) * 100.0, 1) if denom > 0 else 0.0,
        "uncached_in": raw["uncached_in"], "cached_in": raw["cached_in"],
        "dominant_model": dom_mk, "dominant_model_label": dom_lbl,
        "quota_pool_split": compute_quota_pool_split(raw["model_cost_micros"], raw["model_tokens"], raw["model_counts"], direct_api_micros=raw["direct_api_micros"]),
        "status": _resolve_session_status(cid, raw, tickets, set(ctx.get("retired_cids") or ()), brain_dir),
        "authored_added": t_add if has_bounds else int(fallback_added or 0),
        "authored_deleted": t_del if has_bounds else int(fallback_deleted or 0),
        "handoff_id": str(primary_t.get("handoff_id") or primary_t.get("ticket_id") or ""),
        "wave_label": str(primary_t.get("wave_label") or ""), "title": raw["title"] or str(primary_t.get("title") or cid[:8]),
        "_model_counts": raw["model_counts"], "_model_tokens": raw["model_tokens"], "_model_cost_micros": raw["model_cost_micros"], "_direct_api_micros": raw["direct_api_micros"],
    }

def _norm_path(raw_p: str) -> str:
    return str(Path.home() / s[2:]) if (s := _strip_ws_uri(str(raw_p or ""))).startswith("~/") else s

def _path_matches_repo(cand_ws: str, repo_paths: set[str], repo_slug: str) -> bool:
    if not (nc := _norm_path(cand_ws)) or nc in repo_paths: return True
    try:
        if str(Path(nc).resolve()) in repo_paths: return True
    except OSError: pass
    m = re.search(r"/worktrees/([^/]+)", nc)
    return bool(m and m.group(1).lower() == repo_slug) or Path(nc).name.lower() == repo_slug

def _dag_range_shas(before_sha: str, after_sha: str, commits: list[dict[str, Any]], repo_root: Path) -> set[str]:
    """Return commit SHAs in (before_sha, after_sha] via in-memory DAG walk or git rev-list."""
    if not after_sha: return set()
    by_sha = {str(c.get("sha") or "").lower(): c for c in commits if c.get("sha")}
    r_after = next((s for s in by_sha if s == after_sha or (len(after_sha) >= 8 and s.startswith(after_sha))), "")
    r_before = next((s for s in by_sha if before_sha and (s == before_sha or (len(before_sha) >= 8 and s.startswith(before_sha)))), "")
    if r_after and r_before:
        anc_b: set[str] = set(); range_s: set[str] = set()
        qb = deque([r_before])
        while qb:
            if (cur := qb.popleft()) not in anc_b: anc_b.add(cur); qb.extend(str(p).lower() for p in (by_sha.get(cur) or {}).get("parents") or ())
        qa = deque([r_after])
        while qa:
            if (cur := qa.popleft()) not in anc_b and cur not in range_s and cur in by_sha: range_s.add(cur); qa.extend(str(p).lower() for p in (by_sha.get(cur) or {}).get("parents") or ())
        if range_s: return range_s
    if _SHA_HEX_RE.fullmatch(before_sha) and _SHA_HEX_RE.fullmatch(after_sha) and (repo_root / ".git").exists():
        rc, out, _, _ = run_git_readonly(repo_root, ["rev-list", f"{before_sha}..{after_sha}"], timeout=1.2)
        if rc == 0 and out.strip(): return {ln.strip().lower() for ln in out.splitlines() if ln.strip()}
    return {r_after or after_sha} if (not before_sha or after_sha != before_sha) else set()

def _index_handoffs_and_bounds(handoffs: list[dict[str, Any]], repo_root: Path, topology: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]], dict[str, tuple[str, dict[str, Any]]], list[dict[str, Any]]]:
    """Filter repo-scoped handoff tickets and index by cid, handoff_id, and bounded commit SHAs."""
    repo_paths = {_norm_path(str(repo_root))}
    try: repo_paths.add(str(repo_root.resolve()))
    except OSError: pass
    repo_paths.update(_norm_path(str(wt["display_path"])) for wt in (topology.get("worktrees") or ()) if isinstance(wt, dict) and wt.get("display_path"))
    repo_slug, commits = str((topology.get("repo") or {}).get("slug") or repo_root.name).lower(), list(topology.get("commits") or ())
    commit_shas = {str(c.get("sha") or "").lower() for c in commits if c.get("sha")}
    by_cid: dict[str, list[dict[str, Any]]] = {}; by_id: dict[str, dict[str, Any]] = {}; sha_to_t: dict[str, tuple[str, dict[str, Any]]] = {}; repo_t: list[dict[str, Any]] = []
    for raw_t in handoffs or ():
        if not isinstance(raw_t, dict): continue
        t = dict(raw_t)
        after = str(t.get("head_sha_after") or (t.get("git_bounds") or {}).get("head_sha_after") or "").strip().lower()
        before = str(t.get("head_sha_before") or (t.get("git_bounds") or {}).get("head_sha_before") or "").strip().lower()
        t_ws, t_slug = str(t.get("claimed_workspace_path") or t.get("workspace_path") or "").strip(), str(t.get("repo_slug") or "").strip().lower()
        in_topo = bool(after and any(s == after or (len(after) >= 8 and s.startswith(after)) for s in commit_shas))
        if (t_ws and not _path_matches_repo(t_ws, repo_paths, repo_slug) and not in_topo) or (not t_ws and t_slug and t_slug != repo_slug and not in_topo): continue
        repo_t.append(t)
        if hid := str(t.get("handoff_id") or t.get("ticket_id") or "").strip(): by_id[hid] = t
        cid = str(t.get("claimed_by_conversation_id") or t.get("target_conversation_id") or "").strip()
        if cid: by_cid.setdefault(cid, []).append(t)
        if (alt := str(t.get("target_conversation_id") or "").strip()) and alt != cid: by_cid.setdefault(alt, []).append(t)
        if after and _SHA8_RE.fullmatch(after) and after != before:
            for r_sha in _dag_range_shas(before, after, commits, repo_root): sha_to_t.setdefault(r_sha, (cid, t))
            sha_to_t.setdefault(after, (cid, t))
    return by_cid, by_id, sha_to_t, repo_t

def _index_active_worktrees(topology: dict[str, Any], repo_root: Path, ledger_ctx: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], set[str]]:
    """Index active/pinned sessions scoped to repo_root/worktrees and match tip SHAs and branches."""
    conv_cache, db_convs, retired_cids = ledger_ctx.get("conv_cache") or {}, ledger_ctx.get("db_convs") or {}, set(ledger_ctx.get("retired_cids") or ())
    cl_raw = ledger_ctx.get("cost_ledger") or {}
    cost_convs = cl_raw.get("conversations") if isinstance(cl_raw.get("conversations"), dict) else cl_raw
    tree_map = _tree_session_lookup(ledger_ctx.get("tree_bundle") or {})
    local_cids = set(conv_cache) | set(db_convs) | retired_cids | set(tree_map) | set(cost_convs)
    active_raw, now_ts = ledger_ctx.get("active_job_cids"), ledger_ctx.get("now_ts")
    active_jobs = load_active_job_cids() if active_raw is None else set(active_raw)
    active_sess = []
    for cid in local_cids:
        ts, dm, cd = tree_map.get(cid) or {}, db_convs.get(cid) or {}, conv_cache.get(cid) or {}
        _, is_run, is_ret, _, _ = _normalize_raw_run_state(cid, ts, dm, cd, retired_cids=retired_cids, active_job_cids=active_jobs, now_ts=now_ts)
        if not is_ret and (is_run or ts.get("is_pinned")):
            active_sess.append({"conversation_id": cid, "workspace_path": _norm_path(str(ts.get("workspace_path") or dm.get("workspace") or "")), "branch": str(ts.get("branch") or "")})
    wt_sha_map: dict[str, dict[str, Any]] = {}; br_map: dict[str, dict[str, Any]] = {}; repo_norm = _norm_path(str(repo_root))
    repo_paths = {repo_norm}
    try: repo_paths.add(_norm_path(str(repo_root.resolve())))
    except OSError: pass
    for wt in (topology.get("worktrees") or ()):
        if isinstance(wt, dict) and (wp := _norm_path(str(wt.get("display_path") or ""))):
            repo_paths.add(wp)
            try: repo_paths.add(_norm_path(str(Path(wp).resolve())))
            except OSError: pass
    def _ws_in_repo(ws: str) -> bool:
        if not ws: return False
        if ws in repo_paths: return True
        try: return _norm_path(str(Path(ws).resolve())) in repo_paths
        except OSError: return False
    repo_sess = [s for s in active_sess if _ws_in_repo(s["workspace_path"])]
    for wt in (topology.get("worktrees") or ()):
        if not isinstance(wt, dict): continue
        wt_ws, wt_br, wt_sha = _norm_path(str(wt.get("display_path") or "")) or repo_norm, str(wt.get("branch") or ""), str(wt.get("head_sha") or "").strip().lower()
        m = next((s for s in repo_sess if s["workspace_path"] == wt_ws), None)
        if m is None and wt.get("is_primary"): m = next((s for s in repo_sess if s["workspace_path"] == repo_norm or (wt_br and s["branch"] == wt_br)), None)
        if m is not None:
            if wt_sha: wt_sha_map[wt_sha] = m
            if wt_br: br_map[wt_br] = m
    for s in repo_sess:
        if s["branch"] and s["branch"] not in br_map: br_map[s["branch"]] = s
    return wt_sha_map, br_map, local_cids

def _match_sha_map(sha: str, exact_map: dict[str, Any], prefix_items: list[tuple[str, Any]]) -> Any:
    return exact_map[sha] if sha in exact_map else next((val for cand, val in prefix_items if len(sha) >= 8 and (sha.startswith(cand) or cand.startswith(sha))), None)

def _make_attr(tier: int, source: str, actor_type: str, is_local: bool, cid: str = "", hid: str = "", wave: str = "", trailers: dict[str, str] | None = None, author: dict[str, Any] | None = None, **extra: Any) -> dict[str, Any]:
    return {"tier": tier, "source": source, "actor_type": actor_type, "is_local": is_local, "conversation_id": cid, "short_id": cid[:8] if cid else "", "handoff_id": hid, "wave_label": wave, **({"trailers": trailers} if trailers is not None else {}), **({"author": author} if author is not None else {}), **extra}

def _resolve_commit_attribution(c: dict[str, Any], ret_ex: dict[str, str], ret_pre: list[tuple[str, str]], sha_hb: dict[str, tuple[str, dict[str, Any]]], wt_sess: dict[str, dict[str, Any]], by_id: dict[str, dict[str, Any]], by_cid: dict[str, list[dict[str, Any]]], local_cids: set[str]) -> dict[str, Any]:
    sha, tr, author = str(c.get("sha") or "").strip().lower(), extract_git_trailers(str(c.get("trailers_raw") or "")), dict(c.get("author") or {})
    t_cid, t_hid = tr.get("agy_session", ""), tr.get("agy_handoff", "")
    if ret_cid := _match_sha_map(sha, ret_ex, ret_pre):
        tkt = (by_cid.get(ret_cid) or [{}])[-1]
        return _make_attr(1, "retired_sha", "local_agent", True, ret_cid, t_hid or str(tkt.get("handoff_id") or ""), str(tkt.get("wave_label") or ""), tr, author)
    if (hb := _match_sha_map(sha, sha_hb, list(sha_hb.items()))) is not None:
        eff_cid = hb[0] or t_cid; is_loc = (eff_cid in local_cids) if eff_cid else True
        return _make_attr(1, "handoff_bounds", "local_agent" if is_loc else "collaborator_agent", is_loc, eff_cid, str(hb[1].get("handoff_id") or t_hid or ""), str(hb[1].get("wave_label") or ""), tr, author)
    if (ws := wt_sess.get(sha)) is not None:
        w_cid = ws["conversation_id"]; tkt = (by_cid.get(w_cid) or [{}])[-1]
        return _make_attr(1, "active_worktree", "local_agent", True, w_cid, t_hid or str(tkt.get("handoff_id") or ""), str(tkt.get("wave_label") or ""), tr, author)
    if t_cid or t_hid:
        tkt = by_id.get(t_hid) or (by_cid.get(t_cid) or [{}])[-1]
        eff_cid = t_cid or str(tkt.get("claimed_by_conversation_id") or tkt.get("target_conversation_id") or "").strip()
        is_loc = bool(eff_cid and eff_cid in local_cids)
        return _make_attr(2, "git_trailers", "local_agent" if is_loc else "collaborator_agent", is_loc, eff_cid, t_hid or str(tkt.get("handoff_id") or ""), str(tkt.get("wave_label") or ""), tr, author)
    if not author.get("initials"): author["initials"] = _author_initials(str(author.get("name") or "Unknown"))
    return _make_attr(3, "git_author", "human", False, trailers=tr, author=author)

def _enrich_uncommitted_nodes(nodes: list[dict[str, Any]], br_sess: dict[str, dict[str, Any]], repo_t: list[dict[str, Any]], attr_by_sha: dict[str, dict[str, Any]], by_cid: dict[str, list[dict[str, Any]]], eff_ctx: dict[str, Any], eff_brain: Path) -> None:
    for node in nodes:
        if not isinstance(node, dict): continue
        br, h_sha = str(node.get("branch") or ""), str(node.get("head_sha") or "").strip().lower()
        sess, ns = br_sess.get(br), (node.get("numstat") or {})
        fb_add, fb_del = int(ns.get("added") or 0), int(ns.get("deleted") or 0)
        raw_au = node.get("author")
        wt_au = dict(raw_au) if isinstance(raw_au, dict) and str(raw_au.get("name") or "").strip() not in ("", "Unknown") else None
        tkt = next((t for t in reversed(repo_t) if str(t.get("status") or "").upper() in ("IN_WORK", "STAGED") and (not br or not t.get("default_branch") or str(t.get("default_branch")) == br)), None)
        h_attr = attr_by_sha.get(h_sha)
        if sess is not None:
            eff = build_session_effort_metrics(sess["conversation_id"], ledger_ctx=eff_ctx, handoffs_by_cid=by_cid, brain_dir=eff_brain, fallback_added=fb_add, fallback_deleted=fb_del)
            node["attribution"] = _make_attr(1, "active_worktree", "local_agent", True, sess["conversation_id"], eff["handoff_id"], eff["wave_label"], author=wt_au, status=eff["status"], title=eff["title"], effort=eff)
        elif tkt is not None:
            cid = str(tkt.get("claimed_by_conversation_id") or tkt.get("target_conversation_id") or "").strip()
            eff = build_session_effort_metrics(cid, ledger_ctx=eff_ctx, handoffs_by_cid=by_cid, brain_dir=eff_brain, fallback_added=fb_add, fallback_deleted=fb_del) if cid else None
            node["attribution"] = _make_attr(1, "handoff_ticket", "local_agent" if cid else "collaborator_agent", bool(cid), cid, str(tkt.get("handoff_id") or ""), str(tkt.get("wave_label") or ""), author=wt_au, status=eff["status"] if eff else str(tkt.get("status") or "STAGED").upper(), title=str(tkt.get("title") or ""), effort=eff)
        elif h_attr is not None:
            cid = h_attr.get("conversation_id") or ""
            eff = build_session_effort_metrics(cid, ledger_ctx=eff_ctx, handoffs_by_cid=by_cid, brain_dir=eff_brain, fallback_added=fb_add, fallback_deleted=fb_del) if cid else None
            node["attribution"] = _make_attr(h_attr["tier"], "head_commit", h_attr["actor_type"], h_attr["is_local"], cid, h_attr["handoff_id"], h_attr["wave_label"], author=wt_au or h_attr.get("author"), status=eff["status"] if eff else "IDLE", title=eff["title"] if eff else str(((wt_au or h_attr.get("author")) or {}).get("name") or ""), effort=eff)
        else: node["attribution"] = _make_attr(3, "git_author", "human", False, author=wt_au, status="IDLE", title=br or str(node.get("label") or ""))

def _attribute_core(topology: dict[str, Any], repo_root: Path, ledger_ctx: dict[str, Any] | None, handoffs: list[dict[str, Any]] | None, brain_dir: Path | None) -> tuple[dict[str, Any], Path, dict[str, Any], dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    eff_brain, eff_ctx, eff_handoffs = _resolve_inputs(ledger_ctx, handoffs, brain_dir)
    ret_cids, ret_ex, ret_pre = _scan_retired_manifests(eff_brain)
    eff_ctx["retired_cids"] = set(eff_ctx.get("retired_cids") or ()) | ret_cids
    enriched = copy.deepcopy(topology)
    by_cid, by_id, sha_hb, repo_t = _index_handoffs_and_bounds(eff_handoffs, repo_root, enriched)
    wt_sess, br_sess, local_cids = _index_active_worktrees(enriched, repo_root, eff_ctx)
    local_cids |= ret_cids
    tiers, attr_by_sha = {"tier_1": 0, "tier_2": 0, "tier_3": 0}, {}
    for c in enriched.get("commits") or ():
        if not isinstance(c, dict): continue
        attr = _resolve_commit_attribution(c, ret_ex, ret_pre, sha_hb, wt_sess, by_id, by_cid, local_cids)
        c["attribution"] = attr; tiers[f"tier_{attr['tier']}"] += 1
        if sha := str(c.get("sha") or "").strip().lower(): attr_by_sha[sha] = attr
    _enrich_uncommitted_nodes(enriched.get("uncommitted_nodes") or [], br_sess, repo_t, attr_by_sha, by_cid, eff_ctx, eff_brain)
    enriched["attribution_summary"] = {**tiers, "total_commits": sum(tiers.values())}
    return enriched, eff_brain, eff_ctx, by_cid, repo_t

def attribute_commits_three_tier(
    topology: dict[str, Any], repo_root: Path, *,
    ledger_ctx: dict[str, Any] | None = None, handoffs: list[dict[str, Any]] | None = None, brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Enrich topology commits and uncommitted tip nodes with 3-tier session/trailer/author attribution."""
    return _attribute_core(topology, repo_root, ledger_ctx, handoffs, brain_dir)[0]

def _accumulate_collaborators(commits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    collabs: dict[str, dict[str, Any]] = {}; cids_by_k: dict[str, set[str]] = {}
    for c in commits:
        au = c.get("author") or {}
        name, hh = str(au.get("name") or "Unknown").strip() or "Unknown", str(au.get("handle_hash") or "").strip()
        key = hh or name.lower()
        ent = collabs.setdefault(key, {"name": name, "initials": str(au.get("initials") or _author_initials(name)), "handle_hash": hh, "commits": 0, "added": 0, "deleted": 0, "sessions_count": 0})
        ent["commits"] += 1; ent["added"] += int(c.get("added") or 0); ent["deleted"] += int(c.get("deleted") or 0)
        if cid := str((c.get("attribution") or {}).get("conversation_id") or "").strip(): cids_by_k.setdefault(key, set()).add(cid)
    for k, ent in collabs.items(): ent["sessions_count"] = len(cids_by_k.get(k) or ())
    return sorted(collabs.values(), key=lambda r: (-r["commits"], -r["added"], r["name"].lower()))

def _build_branch_effort(sessions: list[dict[str, Any]], t3_add: int, t3_del: int, handoff_ids: set[str]) -> dict[str, Any]:
    u_in, c_in = sum(s["uncached_in"] for s in sessions), sum(s["cached_in"] for s in sessions)
    agg_cnt: dict[str, float] = {}; agg_tok: dict[str, float] = {}; agg_cost: dict[str, float] = {}; agg_api = 0
    for s in sessions:
        agg_api += int(s.get("_direct_api_micros") or 0)
        for dst, src in ((agg_cnt, s.get("_model_counts")), (agg_tok, s.get("_model_tokens")), (agg_cost, s.get("_model_cost_micros"))):
            for mk, mv in _iter_pos_items(src): dst[mk] = dst.get(mk, 0.0) + mv
    dom_mk, dom_lbl = resolve_dominant_model(agg_cnt, agg_tok, agg_cost)
    active, retired_cnt = [s for s in sessions if s["status"] not in ("RETIRED", "COMPLETED")], sum(1 for s in sessions if s["status"] == "RETIRED")
    max_steps = max((s["steps"] for s in (active or sessions)), default=0)
    statuses = {s["status"] for s in sessions}
    br_status = next((st for st in ("RUNNING", "IN_WORK", "STAGED", "IDLE") if st in statuses), "RETIRED" if (retired_cnt > 0 and not active) else ("COMPLETED" if sessions else "IDLE"))
    return {
        "steps": sum(s["steps"] for s in sessions), "context_budget": _build_context_budget(max_steps),
        "tool_calls": sum(s["tool_calls"] for s in sessions), "tokens": sum(s["tokens"] for s in sessions),
        "cache_hit_pct": round((c_in / (u_in + c_in)) * 100.0, 1) if (u_in + c_in) > 0 else 0.0,
        "dominant_model": dom_mk, "dominant_model_label": dom_lbl,
        "quota_pool_split": compute_quota_pool_split(agg_cost, agg_tok, agg_cnt, direct_api_micros=agg_api),
        "authored_added": sum(s["authored_added"] for s in sessions) + t3_add, "authored_deleted": sum(s["authored_deleted"] for s in sessions) + t3_del,
        "session_count": len(sessions), "active_session_count": len(active), "retired_session_count": retired_cnt,
        "handoff_count": len(handoff_ids), "status": br_status,
    }

def _aggregate_branch_rollup(branch: dict[str, Any], b_commits: list[dict[str, Any]], b_nodes: list[dict[str, Any]], eff_ctx: dict[str, Any], by_cid: dict[str, list[dict[str, Any]]], b_tickets: list[dict[str, Any]], eff_brain: Path) -> dict[str, Any]:
    cid_commits: dict[str, list[dict[str, Any]]] = {}; t3_add = t3_del = 0; tiers = {"tier_1": 0, "tier_2": 0, "tier_3": 0}; hids: set[str] = set()
    for c in b_commits:
        attr = c.get("attribution") or {}; t_num = int(attr.get("tier") or 3)
        tiers[f"tier_{t_num}"] = tiers.get(f"tier_{t_num}", 0) + 1
        if hid := str(attr.get("handoff_id") or "").strip(): hids.add(hid)
        if cid := str(attr.get("conversation_id") or "").strip(): cid_commits.setdefault(cid, []).append(c)
        else: t3_add += int(c.get("added") or 0); t3_del += int(c.get("deleted") or 0)
    ordered = list(cid_commits.keys())
    for item, is_t in (*((n, False) for n in b_nodes), *((t, True) for t in b_tickets)):
        src = item if is_t else (item.get("attribution") or {})
        if hid := str(src.get("handoff_id") or src.get("ticket_id") or "").strip(): hids.add(hid)
        cid = str(src.get("claimed_by_conversation_id") or src.get("target_conversation_id") or "" if is_t else src.get("conversation_id") or "").strip()
        if cid and cid not in cid_commits: cid_commits[cid] = []; ordered.append(cid)
    sess_out = []
    for cid in ordered:
        cs = cid_commits[cid]; c_add, c_del = sum(int(x.get("added") or 0) for x in cs), sum(int(x.get("deleted") or 0) for x in cs)
        eff = build_session_effort_metrics(cid, ledger_ctx=eff_ctx, handoffs_by_cid=by_cid, brain_dir=eff_brain, fallback_added=c_add, fallback_deleted=c_del)
        if eff["handoff_id"]: hids.add(eff["handoff_id"])
        attrs = [x.get("attribution") or {} for x in cs]
        eff.update({"short_id": cid[:8], "commits": len(cs), "added": c_add, "deleted": c_del, "tiers": sorted({int(a.get("tier") or 3) for a in attrs}), "actor_type": str(attrs[0].get("actor_type") or "local_agent") if attrs else "local_agent"})
        sess_out.append(eff)
    return {**branch, "commit_count": len(b_commits), "tier_counts": tiers, "unattributed_commits": tiers["tier_3"], "sessions": [{k: v for k, v in s.items() if not k.startswith("_")} for s in sess_out], "collaborators": _accumulate_collaborators(b_commits), "effort": _build_branch_effort(sess_out, t3_add, t3_del, hids)}

def build_branch_session_rollups(
    topology: dict[str, Any], repo_root: Path, *,
    ledger_ctx: dict[str, Any] | None = None, handoffs: list[dict[str, Any]] | None = None, brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Run 3-tier attribution and aggregate per-branch, per-session, collaborator, and effort rollups."""
    enriched, eff_brain, eff_ctx, by_cid, repo_t = _attribute_core(topology, repo_root, ledger_ctx, handoffs, brain_dir)
    raw_branches = list(enriched.get("branches") or ()) or [{"name": str(enriched.get("head_branch") or enriched.get("default_branch") or "main"), "kind": "local", "sha": str(enriched.get("head_sha") or ""), "lane": 0, "is_head": True}]
    br_names = {str(b.get("name") or "") for b in raw_branches if b.get("name")}
    lane_to_br: dict[int, str] = {}
    for b in sorted(raw_branches, key=lambda x: (x.get("kind") == "remote", not x.get("is_head"), not x.get("is_base"), not x.get("is_default"))):
        if (ln := int(b.get("lane") or 0)) not in lane_to_br and b.get("name"): lane_to_br[ln] = str(b["name"])
    def_br = str(enriched.get("head_branch") or enriched.get("default_branch") or raw_branches[0].get("name") or "")
    c_by_br: dict[str, list[dict[str, Any]]] = {bn: [] for bn in br_names}; n_by_br: dict[str, list[dict[str, Any]]] = {}; t_by_br: dict[str, list[dict[str, Any]]] = {}
    for c in enriched.get("commits") or ():
        if not isinstance(c, dict): continue
        hint = str(c.get("branch_hint") or "").strip()
        target_br = hint if hint in br_names else next((cl for r in (c.get("refs") or ()) if (cl := str(r).split("->", 1)[-1].replace("tag:", "").strip()) in br_names), lane_to_br.get(int(c.get("lane") or 0), def_br))
        c_by_br.setdefault(target_br, []).append(c)
    for n in enriched.get("uncommitted_nodes") or ():
        if isinstance(n, dict): n_by_br.setdefault(str(n.get("branch") or def_br), []).append(n)
    for t in repo_t:
        if str(t.get("status") or "").upper() in ("IN_WORK", "STAGED"): t_by_br.setdefault(str(t.get("default_branch") or def_br), []).append(t)
    branches_out = [_aggregate_branch_rollup(b, c_by_br.get(bn, []), n_by_br.get(bn, []) if b.get("kind") != "remote" else [], eff_ctx, by_cid, t_by_br.get(bn, []) if b.get("kind") != "remote" else [], eff_brain) for b in raw_branches if (bn := str(b.get("name") or ""))]
    summary = enriched.get("attribution_summary") or {}
    tiers = {"tier_1": int(summary.get("tier_1") or 0), "tier_2": int(summary.get("tier_2") or 0), "tier_3": int(summary.get("tier_3") or 0)}
    return {**enriched, "branches": branches_out, "collaborators": _accumulate_collaborators(list(enriched.get("commits") or ())), "tier_counts": tiers, "unattributed_commits": tiers["tier_3"]}
