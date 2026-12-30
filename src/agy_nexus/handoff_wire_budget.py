#!/usr/bin/env python3
"""agy_nexus.handoff_wire_budget — Strict <19.5 KB Wire Budget Guard for Handoff Responses."""
from __future__ import annotations

import copy
import json
from typing import Any

from agy_nexus.hygiene import scrub_nxl_tokens, within_wire_budget

HANDOFF_WIRE_RAW_CAP_BYTES = 18500
HANDOFF_WIRE_ESCAPED_CAP_BYTES = 19499
_WIRE_NOTE = "Echoed summary compacted under 19.5 KB; full markdown preserved on disk."

_BR_KEEP = frozenset({"ok", "status", "conv_id", "session_id", "conversation_id", "error"})
_BR_BULKY = frozenset({"raw", "stdout", "stderr", "debug", "log", "trace", "transcript"})
_AR_KEEP = frozenset({"ok", "status", "run_id", "job_id", "model", "artifact_path"})
_AR_TRIM_800 = frozenset({"output", "summary", "response", "text"})
_RS_KEEP = ("model", "effort", "target_agent_role", "recommended_tab", "reason")
_STAGE2_DROP = ("customization_scope_info", "workflow_preview", "baton_preview", "grounded_terms", "prior_task_state", "git_status")
_STAGE3_CAPS = (("execution_mode_advisory", 300), ("handoff_advisory", 300), ("size_warning", 240), ("note", 300), ("message", 300), ("assistant_guidance", 500))
_STAGE5_KEEP = (
    "ok", "status", "handoff_id", "resumed_ticket_id", "conv_id", "session_id", "session_identifier",
    "conversation_id", "workspace_path", "project_id", "project_name", "handoff_file", "persisted_bytes", "error",
)


def _dump_compact(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8", errors="replace").decode("utf-8")


def _fits(raw_json: str) -> bool:
    safe_raw = raw_json.encode("utf-8", errors="replace").decode("utf-8")
    return within_wire_budget(safe_raw, max_raw_bytes=HANDOFF_WIRE_RAW_CAP_BYTES, max_escaped_bytes=HANDOFF_WIRE_ESCAPED_CAP_BYTES)


def _trim_str(val: Any, limit: int) -> Any:
    if not isinstance(val, str) or len(val) <= limit:
        return val
    return val[:limit] if limit <= 12 else val[: limit - 12] + "...[trimmed]"


def _compact_cap_val(val: Any, cap: int) -> Any:
    if isinstance(val, str):
        return _trim_str(val, cap)
    if isinstance(val, (dict, list)):
        dumped = _dump_compact(val)
        return _trim_str(dumped, cap) if len(dumped) > cap else val
    return val


def _compact_subdict_strings(sub: Any, keep: frozenset[str], *, bulky: frozenset[str] = frozenset(), trim_map: dict[str, int] | None = None) -> None:
    if not isinstance(sub, dict):
        return
    t_map = trim_map or {}
    for k in list(sub.keys()):
        v = sub[k]
        if k in bulky:
            if isinstance(v, str):
                sub[k] = _trim_str(v, 400)
            else:
                sub.pop(k, None)
        elif k in t_map:
            sub[k] = _compact_cap_val(v, t_map[k])
        elif k not in keep:
            if isinstance(v, str) and len(v) > 1200:
                sub[k] = _trim_str(v, 1200)
            elif isinstance(v, (dict, list)) and len(_dump_compact(v)) > 1200:
                sub.pop(k, None)


def _compact_stage1(clean: dict[str, Any]) -> None:
    _compact_subdict_strings(clean.get("bridge_response"), _BR_KEEP, bulky=_BR_BULKY)
    _compact_subdict_strings(clean.get("api_run"), _AR_KEEP, trim_map={k: 800 for k in _AR_TRIM_800})


def _compact_stage2(clean: dict[str, Any]) -> None:
    rs = clean.get("recommended_setup")
    if isinstance(rs, dict):
        clean["recommended_setup"] = {k: (_trim_str(rs[k], 240) if isinstance(rs[k], str) else rs[k]) for k in _RS_KEEP if k in rs}
    for k in _STAGE2_DROP:
        clean.pop(k, None)


def _compact_stage3(clean: dict[str, Any]) -> None:
    adv = clean.get("advisories")
    if isinstance(adv, list):
        clean["advisories"] = [_trim_str(item, 240) if isinstance(item, str) else item for item in adv[:4]]
    for k, cap in _STAGE3_CAPS:
        if isinstance(clean.get(k), str):
            clean[k] = _trim_str(clean[k], cap)
    clean["wire_compacted"] = True
    clean["wire_note"] = _WIRE_NOTE


def _compact_stage4(clean: dict[str, Any]) -> None:
    sa = clean.get("suggested_actions")
    if isinstance(sa, dict):
        comp_sa: dict[str, Any] = {}
        if "phase" in sa:
            comp_sa["phase"] = sa["phase"]
        if isinstance(sa.get("prompt"), str):
            comp_sa["prompt"] = _trim_str(sa["prompt"], 240)
        if isinstance(sa.get("followup_xml"), str):
            comp_sa["followup_xml"] = _trim_str(sa["followup_xml"], 1600)
        clean["suggested_actions"] = comp_sa
    lc = clean.get("launch_card")
    if isinstance(lc, str):
        clean["launch_card"] = _trim_str(lc, 600)
    elif isinstance(lc, dict):
        for k in list(lc.keys()):
            if k in ("prompt", "body", "preview"):
                lc[k] = _compact_cap_val(lc[k], 600)
            elif isinstance(lc[k], str) and len(lc[k]) > 600:
                lc[k] = _trim_str(lc[k], 600)


def _build_stage5_minimal(clean: dict[str, Any]) -> str:
    minimal: dict[str, Any] = {}
    for k in _STAGE5_KEEP:
        if k in clean:
            v = clean[k]
            minimal[k] = v if (v is None or isinstance(v, (bool, int, float, str))) else _trim_str(_dump_compact(v), 500)
    if isinstance(minimal.get("error"), str):
        minimal["error"] = _trim_str(minimal["error"], 500)
    minimal["wire_compacted"] = True
    minimal["wire_note"] = _WIRE_NOTE
    s = _dump_compact(minimal)
    while not _fits(s):
        str_keys = [k for k, v in minimal.items() if isinstance(v, str) and v and k != "wire_note"]
        if not str_keys:
            str_keys = [k for k, v in minimal.items() if isinstance(v, str) and v]
        if not str_keys:
            break
        longest_k = max(str_keys, key=lambda k: len(str(minimal[k]).encode("utf-8", errors="replace")))
        cur_val = minimal[longest_k]
        next_len = max(0, min(len(cur_val) - 1, int(len(cur_val) * 0.65)))
        minimal[longest_k] = _trim_str(cur_val, next_len)
        s = _dump_compact(minimal)
    return s


def serialize_handoff_response(payload: dict[str, Any]) -> str:
    """Scrub `nxl_` tokens and serialize handoff response strictly under <19.5 KB raw & escaped wire limits."""
    clean = copy.deepcopy(scrub_nxl_tokens(payload))
    s = _dump_compact(clean)
    if _fits(s) or not isinstance(clean, dict):
        return s
    clean["wire_compacted"] = True
    clean["wire_note"] = _WIRE_NOTE
    for stage_fn in (_compact_stage1, _compact_stage2, _compact_stage3, _compact_stage4):
        stage_fn(clean)
        s = _dump_compact(clean)
        if _fits(s):
            return s
    return _build_stage5_minimal(clean)
