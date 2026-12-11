#!/usr/bin/env python3
"""
agy_nexus.relay_schema — Structured Relay Message Validation, Recipient Resolution & Demo Snapshot.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from typing import Any

import agy_nexus.lane_guard as lane_guard
import agy_nexus.project_groups as project_groups

VALID_KINDS = ("STYLE", "BREAKING", "HANDOFF", "FYI", "QUESTION")
VALID_AFFECTS = ("css", "html", "js", "search-index", "worker", "mcp")
VALID_RECEIPT_STATUSES = ("unseen", "read", "skipped", "accepted", "replied")
GEMINI_RECIPIENT_ID = "gemini"
GEMINI_META: dict[str, Any] = {
    "project_id": GEMINI_RECIPIENT_ID, "project_name": "Google Gemini",
    "slug": GEMINI_RECIPIENT_ID, "tag": f"@{GEMINI_RECIPIENT_ID}", "groups": [],
}
STALE_DIRECTED_SECONDS = 72 * 3600
MAX_SUMMARY_CHARS = 70
MAX_PROSE_CHARS = 4000
MAX_NUGGET_LINES = 25
MAX_NUGGET_BYTES = 1536
MAX_REFERENCES = 16
MAX_STATUS_BOARD_CHARS = 240
MAX_SYMBOL_CHARS = 160

_AREA_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_PROSE_EXT_RE = re.compile(r"(?<![0-9])\.[A-Za-z][A-Za-z0-9]{0,15}\b|\.[0-9]*[A-Za-z][A-Za-z0-9]{0,15}\b")
_PROSE_IPV4_RE = re.compile(r"(?<![A-Za-z0-9_./\\])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:/(\d{1,2})|:(\d{1,5}))?(?![A-Za-z0-9_/\\]|\.[A-Za-z0-9_])")
_PROSE_BENIGN_RE = re.compile(r"(?<![A-Za-z0-9_./\\])(?:[vV]?\d+(?:\.\d+){1,3}(?:(?:-[A-Za-z0-9-]+|[A-Za-z][A-Za-z0-9]*)(?:\.\d+)*)?(?:\+[A-Za-z0-9-]+(?:\.\d+)*)?|\d+\.\d+(?:[A-Za-z]{1,8}|%)?)(?![A-Za-z0-9_/\\]|\.[A-Za-z0-9_])")
_REPO_COMMIT_RE = re.compile(r"^[A-Za-z0-9_.-]+@[0-9a-fA-F]{7,40}$")
_PATH_SPAN_RE = re.compile(r"^[^#\s]+#L([1-9]\d*)(?:-L?([1-9]\d*))?$")
_PLAIN_PATH_RE = re.compile(r"^[^#\s]+$")
_LINE_SPAN_FRAG_RE = re.compile(r"^L\d+(?:-L?\d+)?$")
_AST_HASH_RE = re.compile(r"^[0-9a-fA-F]{8,64}$")
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,79}$")


def schema_error(field: str, error: str) -> dict[str, Any]:
    """Return a structured RELAY_SCHEMA_INVALID error dictionary."""
    return {"ok": False, "status": "RELAY_SCHEMA_INVALID", "field": field, "error": error}


def validate_session_id(session_id: Any) -> tuple[str, dict[str, Any] | None]:
    """Validate optional session_id provenance token against _SESSION_ID_RE."""
    if session_id is None or session_id == "": return "", None
    if not isinstance(session_id, str): return "", schema_error("session_id", "session_id must be a string")
    clean = session_id.strip()
    if not clean: return "", None
    if not _SESSION_ID_RE.match(clean): return "", schema_error("session_id", "session_id contains invalid characters or length")
    return clean, None


def validate_kind(kind: Any) -> tuple[str | None, dict[str, Any] | None]:
    """Validate and uppercase-normalize message kind against VALID_KINDS."""
    if not isinstance(kind, str): return None, schema_error("kind", f"kind must be one of {VALID_KINDS}")
    clean = kind.strip().upper()
    if clean not in VALID_KINDS: return None, schema_error("kind", f"kind must be one of {VALID_KINDS}, got {kind!r}")
    return clean, None


def validate_area(area: Any) -> tuple[str | None, dict[str, Any] | None]:
    """Normalize and validate lowercase hyphenated area identifier (1-32 chars)."""
    if not isinstance(area, str): return None, schema_error("area", "area must be a non-empty string")
    norm = re.sub(r"[ _]+", "-", area.strip().lower()).strip("-")
    if not _AREA_RE.match(norm): return None, schema_error("area", "area must match ^[a-z0-9][a-z0-9-]{0,31}$")
    return norm, None


def validate_summary(summary: Any) -> tuple[str | None, dict[str, Any] | None]:
    """Normalize whitespace and enforce 1..70 char header summary length."""
    if not isinstance(summary, str): return None, schema_error("summary", "summary must be a non-empty string")
    clean = re.sub(r"\s+", " ", summary).strip()
    if not clean or len(clean) > MAX_SUMMARY_CHARS: return None, schema_error("summary", f"summary must be 1..{MAX_SUMMARY_CHARS} characters (got {len(clean)})")
    return clean, None


def validate_affects(affects: Any) -> tuple[list[str] | None, dict[str, Any] | None]:
    """Parse list, JSON list string, or CSV string of affected subsystem tags."""
    if affects is None or affects == [] or affects == "": return [], None
    if isinstance(affects, str):
        raw = affects.strip()
        if not raw: return [], None
        if raw.startswith("["):
            try: parsed = json.loads(raw)
            except Exception as exc: return None, schema_error("affects", f"Invalid JSON list in affects: {exc}")
            if not isinstance(parsed, list): return None, schema_error("affects", "affects JSON value must be a list")
            items = parsed
        else:
            items = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(affects, (list, tuple)):
        items = list(affects)
    else:
        return None, schema_error("affects", "affects must be a list, JSON list string, or CSV string")

    tokens: list[str] = []
    for item in items:
        if not isinstance(item, str): return None, schema_error("affects", "Each affects item must be a string")
        tok = item.strip().lower()
        if not tok: continue
        if tok not in VALID_AFFECTS: return None, schema_error("affects", f"Invalid affects token {tok!r}; allowed: {VALID_AFFECTS}")
        if tok not in tokens: tokens.append(tok)
    return tokens, None


def _strip_benign_prose_dotted_and_cidr(text: str) -> str:
    """Mask ellipses, valid IPv4/CIDR/port, dotted versions, and decimal+unit tokens."""
    def _mask_ip(m: re.Match[str]) -> str:
        ok = all(int(m.group(i)) <= 255 for i in range(1, 5)) and (m.group(5) is None or int(m.group(5)) <= 32) and (m.group(6) is None or int(m.group(6)) <= 65535)
        return " " if ok else m.group(0)
    return _PROSE_BENIGN_RE.sub(" ", _PROSE_IPV4_RE.sub(_mask_ip, re.sub(r"\.{3,}", " ", text)))


def validate_what_and_why(what_and_why: Any) -> tuple[str | None, dict[str, Any] | None]:
    """Validate required everyday-language prose without paths, .ext tokens, or fenced code."""
    if not isinstance(what_and_why, str): return None, schema_error("what_and_why", "what_and_why must be a non-empty string")
    clean = what_and_why.strip()
    if not clean: return None, schema_error("what_and_why", "what_and_why is required and cannot be empty")
    if len(clean) > MAX_PROSE_CHARS: return None, schema_error("what_and_why", f"what_and_why exceeds {MAX_PROSE_CHARS} characters ({len(clean)})")
    if "```" in clean or "~~~" in clean: return None, schema_error("what_and_why", "what_and_why must not contain fenced code blocks")
    stripped = _strip_benign_prose_dotted_and_cidr(clean)
    if "/" in stripped or "\\" in stripped: return None, schema_error("what_and_why", "what_and_why must use everyday prose without path or URL slashes")
    ext_hit = _PROSE_EXT_RE.search(stripped)
    if ext_hit: return None, schema_error("what_and_why", f"what_and_why must not contain file/code token {ext_hit.group(0)!r}")
    return clean, None


def validate_technical_nugget(technical_nugget: Any) -> tuple[str | None, dict[str, Any] | None]:
    """Validate optional compact technical snippet (<= 25 lines and <= 1536 UTF-8 bytes)."""
    if technical_nugget is None: return "", None
    if not isinstance(technical_nugget, str): return None, schema_error("technical_nugget", "technical_nugget must be a string")
    clean = technical_nugget.strip()
    if not clean: return "", None
    line_count = len(clean.splitlines())
    if line_count > MAX_NUGGET_LINES: return None, schema_error("technical_nugget", f"technical_nugget exceeds {MAX_NUGGET_LINES} lines ({line_count})")
    byte_count = len(clean.encode("utf-8"))
    if byte_count > MAX_NUGGET_BYTES: return None, schema_error("technical_nugget", f"technical_nugget exceeds {MAX_NUGGET_BYTES} UTF-8 bytes ({byte_count})")
    return clean, None


def _is_clean_single_line(val: Any) -> bool:
    """Return True if val is a string free of control characters and fenced code."""
    return isinstance(val, str) and "```" not in val and "~~~" not in val and not any(ord(c) < 32 or ord(c) == 127 for c in val)


def _is_safe_rel_ref_path(path_str: str) -> bool:
    """Return True if path_str is a safe workspace-relative reference path."""
    return bool(_PLAIN_PATH_RE.match(path_str)) and not path_str.startswith(("/", "\\")) and "\\" not in path_str and "://" not in path_str and ".." not in Path(path_str).parts


def _resolve_ref_span_and_symbol(idx: int, item: dict[str, Any]) -> tuple[str | None, str, dict[str, Any] | None]:
    """Validate path_span and optional symbol (including path#sym shorthand when path_span is omitted)."""
    raw_sym, sym_clean = item.get("symbol"), ""
    if raw_sym not in (None, ""):
        if not _is_clean_single_line(raw_sym): return None, "", schema_error("references", f"references[{idx}].symbol must be a single-line string without control chars or fenced code")
        sym_clean = raw_sym.strip()
        if not sym_clean or len(sym_clean) > MAX_SYMBOL_CHARS: return None, "", schema_error("references", f"references[{idx}].symbol must be 1..{MAX_SYMBOL_CHARS} chars")

    raw_span = next((item[k] for k in ("path_span", "path", "span") if item.get(k) not in (None, "")), None)
    if raw_span is not None:
        if not _is_clean_single_line(raw_span): return None, "", schema_error("references", f"references[{idx}].path_span must be a single-line string")
        span_clean = raw_span.strip()
        if sym_clean and (_LINE_SPAN_FRAG_RE.match(sym_clean) or sym_clean.startswith("#") or sym_clean.lower().startswith(("polyglot:symbol:", "praxis:symbol:", "symbol:"))):
            return None, "", schema_error("references", f"references[{idx}].symbol must be a clean symbol name when path_span is provided")
        m_span = _PATH_SPAN_RE.match(span_clean)
        if m_span:
            if not _is_safe_rel_ref_path(span_clean.split("#", 1)[0]): return None, "", schema_error("references", f"references[{idx}].path_span must use a safe workspace-relative path")
            if m_span.group(2) is not None and int(m_span.group(2)) < int(m_span.group(1)): return None, "", schema_error("references", f"references[{idx}].path_span end line must be >= start line")
            return span_clean, sym_clean, None
        if sym_clean and _is_safe_rel_ref_path(span_clean): return span_clean, sym_clean, None
        return None, "", schema_error("references", f"references[{idx}].path_span must match <path>#L<start>[-L?<end>]")

    if not sym_clean: return None, "", schema_error("references", f"references[{idx}].path_span must match <path>#L<start>[-L?<end>]")
    probe = sym_clean
    for pfx in ("polyglot:symbol:", "praxis:symbol:", "symbol:"):
        if probe.lower().startswith(pfx):
            probe = probe[len(pfx):].strip()
            break
    sep = "#" if "#" in probe else ("::" if "::" in probe else "")
    if not sep: return None, "", schema_error("references", f"references[{idx}] requires path_span or <path>#<symbol>")
    p_part, s_part = (part.strip() for part in probe.split(sep, 1))
    if not _is_safe_rel_ref_path(p_part) or not s_part or len(s_part) > MAX_SYMBOL_CHARS or _LINE_SPAN_FRAG_RE.match(s_part):
        return None, "", schema_error("references", f"references[{idx}].symbol must match <path>#<symbol> or <path>::<symbol>")
    return p_part, s_part, None


def _normalize_reference_item(idx: int, item: Any) -> tuple[dict[str, str] | None, dict[str, Any] | None]:
    """Normalize and validate one reference dictionary entry."""
    if not isinstance(item, dict): return None, schema_error("references", f"references[{idx}] must be an object")
    raw_commit = item.get("repo_commit") or item.get("commit") or item.get("repo_sha")
    if not isinstance(raw_commit, str) or not _REPO_COMMIT_RE.match(raw_commit.strip()):
        return None, schema_error("references", f"references[{idx}].repo_commit must match <repo>@<7-40 hex sha>")
    norm_span, norm_sym, span_err = _resolve_ref_span_and_symbol(idx, item)
    if span_err or norm_span is None: return None, span_err

    normalized: dict[str, str] = {"repo_commit": raw_commit.strip(), "path_span": norm_span}
    if norm_sym: normalized["symbol"] = norm_sym
    raw_hash = next((item[k] for k in ("body_ast_hash", "ast_hash", "symbol_hash") if item.get(k) not in (None, "")), None)
    if raw_hash is not None:
        if not isinstance(raw_hash, str) or not _AST_HASH_RE.match(raw_hash.strip()):
            return None, schema_error("references", f"references[{idx}].body_ast_hash must be 8..64 hex chars")
        normalized["body_ast_hash"] = raw_hash.strip().lower()
    if item.get("session_id") not in (None, ""):
        sid = item["session_id"]
        if not isinstance(sid, str) or not _SESSION_ID_RE.match(sid.strip()): return None, schema_error("references", f"references[{idx}].session_id is invalid")
        normalized["session_id"] = sid.strip()
    if item.get("note") not in (None, ""):
        note_raw = item["note"]
        if not isinstance(note_raw, str) or "```" in note_raw or "~~~" in note_raw:
            return None, schema_error("references", f"references[{idx}].note must be plain text without fenced code")
        note_clean = re.sub(r"\s+", " ", note_raw).strip()
        if len(note_clean) > MAX_STATUS_BOARD_CHARS: return None, schema_error("references", f"references[{idx}].note exceeds {MAX_STATUS_BOARD_CHARS} chars")
        if note_clean: normalized["note"] = note_clean
    return normalized, None


def validate_references(references: Any) -> tuple[list[dict[str, str]] | None, dict[str, Any] | None]:
    """Validate optional list of code/commit references (accepting JSON string or list[dict])."""
    if references is None or references == "" or references == []: return [], None
    if isinstance(references, str):
        raw = references.strip()
        if not raw: return [], None
        try: parsed = json.loads(raw)
        except Exception as exc: return None, schema_error("references", f"Invalid JSON in references: {exc}")
        if not isinstance(parsed, list): return None, schema_error("references", "references JSON value must be a list of objects")
        items = parsed
    elif isinstance(references, list):
        items = references
    else:
        return None, schema_error("references", "references must be a list of objects or JSON string")
    if len(items) > MAX_REFERENCES: return None, schema_error("references", f"references exceeds max {MAX_REFERENCES} entries ({len(items)})")
    out: list[dict[str, str]] = []
    for idx, item in enumerate(items):
        norm, err = _normalize_reference_item(idx, item)
        if err is not None or norm is None: return None, err
        out.append(norm)
    return out, None


def validate_status_board_fields(
    working_on_now: str | None = None,
    up_next: str | None = None,
) -> tuple[dict[str, str | None] | None, dict[str, Any] | None]:
    """Validate single-line status-board strings up to 240 chars without fenced code blocks."""
    cleaned: dict[str, str | None] = {"working_on_now": None, "up_next": None}
    for field_name, raw_val in (("working_on_now", working_on_now), ("up_next", up_next)):
        if raw_val is None:
            continue
        if not isinstance(raw_val, str):
            return None, schema_error(field_name, f"{field_name} must be a string")
        if "```" in raw_val or "~~~" in raw_val:
            return None, schema_error(field_name, f"{field_name} must not contain fenced code blocks")
        norm = re.sub(r"\s+", " ", raw_val).strip()
        if len(norm) > MAX_STATUS_BOARD_CHARS:
            return None, schema_error(field_name, f"{field_name} must be <= {MAX_STATUS_BOARD_CHARS} characters (got {len(norm)})")
        cleaned[field_name] = norm
    return cleaned, None


def validate_relay_message_fields(
    *,
    kind: Any, area: Any, summary: Any, affects: Any, what_and_why: Any,
    technical_nugget: Any = None, references: Any = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Validate all structured relay message content fields and synthesize canonical header."""
    out: dict[str, Any] = {}
    for key, fn, raw in (
        ("kind", validate_kind, kind), ("area", validate_area, area),
        ("summary", validate_summary, summary), ("affects", validate_affects, affects),
        ("what_and_why", validate_what_and_why, what_and_why),
        ("technical_nugget", validate_technical_nugget, technical_nugget),
        ("references", validate_references, references),
    ):
        val, err = fn(raw)
        if err or val is None:
            return None, err
        out[key] = val
    out["header"] = f"[{out['kind']}][{out['area']}] {out['summary']}"
    return out, None


def is_gemini_target(msg: dict[str, Any]) -> bool:
    """Return True when a relay message targets @gemini upward review."""
    if not isinstance(msg, dict):
        return False
    if msg.get("is_gemini_request") or str(msg.get("scope") or "").strip().lower() == GEMINI_RECIPIENT_ID:
        return True
    pids = [str(p).strip().lower() for p in (msg.get("target_project_ids") or [])]
    tags = [str(t).strip().lower() for t in (msg.get("target_tags") or [])]
    return GEMINI_RECIPIENT_ID in pids or f"@{GEMINI_RECIPIENT_ID}" in tags


def default_group_label(tag: str) -> str:
    """Return a clean human-readable fallback label for a normalized group tag."""
    return tag.upper() if len(tag) <= 3 and tag.isalpha() else tag.replace("-", " ").replace("_", " ").title()

def normalize_message_group_fields(msg: dict[str, Any]) -> tuple[str, str, list[str], str]:
    """Normalize scope and group metadata (mapping legacy scope='oaw' to scope='group')."""
    raw_scope = str(msg.get("scope") or "").strip()
    low_scope = raw_scope.lower()
    if low_scope == "oaw": return "group", "oaw", ["oaw"], "OAW"
    if low_scope == "group":
        raw_list = msg.get("group_tags") if isinstance(msg.get("group_tags"), list) else ([msg.get("group_tag")] if msg.get("group_tag") else [])
        gtags = list(dict.fromkeys(t for item in raw_list if (t := project_groups.normalize_group_tag(item)) and t not in project_groups.RESERVED_GROUP_TAGS))
        cand_gtag = project_groups.normalize_group_tag(msg.get("group_tag"))
        gtag = (cand_gtag if cand_gtag not in project_groups.RESERVED_GROUP_TAGS else "") or (gtags[0] if gtags else "")
        if gtag and gtag not in gtags: gtags = [gtag, *gtags]
        glabel = str(msg.get("group_label") or "").strip() or (", ".join(default_group_label(t) for t in gtags) if gtags else "")
        return "group", gtag, gtags, glabel
    return raw_scope, "", [], ""

def build_group_bundle_metadata(messages: list[dict[str, Any]], *, config_dir: Path | None = None) -> list[dict[str, Any]]:
    """Merge configured project groups with any group tags present on active relay messages."""
    by_tag: dict[str, dict[str, Any]] = {str(g["tag"]): {"tag": str(g["tag"]), "label": str(g["label"]), "project_ids": list(g.get("project_ids") or [])} for g in project_groups.list_group_definitions(config_dir=config_dir)}
    configured = set(by_tag.keys())
    for msg in messages:
        if not isinstance(msg, dict): continue
        norm_scope, _, gtags, glabel = normalize_message_group_fields(msg)
        if norm_scope != "group": continue
        pids = [str(p) for p in (msg.get("target_project_ids") or []) if str(p) and str(p) != GEMINI_RECIPIENT_ID]
        for tag in gtags:
            if tag not in by_tag:
                by_tag[tag] = {"tag": tag, "label": glabel if (len(gtags) == 1 and glabel) else default_group_label(tag), "project_ids": list(dict.fromkeys(pids))}
            elif tag not in configured:
                by_tag[tag]["project_ids"].extend(p for p in pids if p not in by_tag[tag]["project_ids"])
    return list(by_tag.values())

def _parse_to_tokens(to_arg: str | list[str] | None, *, config_dir: Path | None) -> tuple[list[str] | None, str, dict[str, Any] | None]:
    """Parse recipient selector argument into normalized target tokens and raw label."""
    if to_arg is None: return ["@all"], "@all", None
    if isinstance(to_arg, str):
        raw = to_arg.strip()
        if not raw: return ["@all"], "@all", None
        if "," in raw: tokens = [t.strip() for t in raw.split(",") if t.strip()]
        elif any(ch.isspace() for ch in raw):
            if not raw.startswith("@") and "@" not in raw and (project_groups.resolve_group_by_token(raw, config_dir=config_dir) or lane_guard.resolve_project_identity(raw, config_dir=config_dir, require_existing_dir=False)):
                tokens = [raw]
            else: tokens = [t.strip() for t in re.split(r"[\s,]+", raw) if t.strip()]
        else: tokens = [raw]
        return (tokens or ["@all"]), (raw if tokens else "@all"), None
    if isinstance(to_arg, (list, tuple)):
        tokens = []
        for item in to_arg:
            if not isinstance(item, str): return None, "", schema_error("to", "Recipient entries must be strings")
            if item.strip(): tokens.append(item.strip())
        return (tokens, ", ".join(tokens), None) if tokens else (["@all"], "@all", None)
    return None, "", schema_error("to", "to must be a string or list of strings")

def resolve_relay_recipients(to_arg: str | list[str] | None = "@all", sender_pid: str = "", *, config_dir: Path | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Resolve @all, @gemini, configured @<group>, or directed project targets and apply sender exclusion rules."""
    tokens, to_raw, err = _parse_to_tokens(to_arg, config_dir=config_dir)
    if err or tokens is None: return None, err
    resolved_by_id: dict[str, dict[str, Any]] = {}
    saw_all, saw_gemini, group_tags, group_labels = False, False, [], {}
    for tok in tokens:
        low = tok.lower()
        if low in ("@all", "all"):
            saw_all = True
            for proj in lane_guard.list_active_projects(config_dir=config_dir, require_existing_dir=True): resolved_by_id[str(proj["project_id"])] = proj
        elif low in (f"@{GEMINI_RECIPIENT_ID}", GEMINI_RECIPIENT_ID):
            saw_gemini = True; resolved_by_id[GEMINI_RECIPIENT_ID] = dict(GEMINI_META)
        elif (grp := project_groups.resolve_group_by_token(tok, config_dir=config_dir)) is not None:
            gtag = str(grp["tag"])
            if gtag not in group_tags: group_tags.append(gtag)
            group_labels[gtag] = str(grp.get("label") or default_group_label(gtag))
            for proj in project_groups.resolve_group_projects(gtag, config_dir=config_dir): resolved_by_id[str(proj["project_id"])] = proj
        else:
            ident = tok.lstrip("@").strip() if tok.startswith("@") else tok
            proj = lane_guard.resolve_project_identity(tok, config_dir=config_dir, require_existing_dir=False) if ident else None
            if proj is None or proj.get("archived") or proj.get("is_archived"):
                return None, {"ok": False, "status": "RELAY_RECIPIENT_UNKNOWN", "field": "to", "error": f"Unknown or archived relay target: {tok!r}. Expected @all, @gemini, configured @<group>, or <project>."}
            resolved_by_id[str(proj["project_id"])] = proj
    all_pids = list(resolved_by_id.keys())
    scope = "all" if saw_all else ("group" if group_tags else (GEMINI_RECIPIENT_ID if saw_gemini and all_pids == [GEMINI_RECIPIENT_ID] else "directed"))
    sender_self_directed = bool(sender_pid and not saw_all and not group_tags and not saw_gemini and all_pids == [sender_pid])
    target_pids = list(all_pids) if sender_self_directed else [pid for pid in all_pids if pid == GEMINI_RECIPIENT_ID or pid != sender_pid]
    return {
        "scope": scope, "to_raw": to_raw, "group_tag": group_tags[0] if scope == "group" else "",
        "group_tags": list(group_tags) if scope == "group" else [], "group_label": ", ".join(group_labels[t] for t in group_tags) if scope == "group" else "",
        "target_project_ids": target_pids, "target_tags": [str(resolved_by_id[pid].get("tag") or f"@{resolved_by_id[pid].get('slug') or pid}") for pid in target_pids],
        "target_names": {pid: str(resolved_by_id[pid].get("project_name") or resolved_by_id[pid].get("slug") or pid) for pid in target_pids},
        "sender_self_directed": sender_self_directed, "is_gemini_request": saw_gemini,
    }, None

def _iso_from_ts(ts_val: float) -> str:
    return datetime.fromtimestamp(ts_val, tz=timezone.utc).isoformat().replace("+00:00", "Z")

def _demo_msg(spec: dict[str, Any], projects: dict[str, dict[str, Any]], now_ts: float) -> dict[str, Any]:
    """Expand a concise demo note specification into a full unlocked Project Note message."""
    sender, targets = projects[spec["sender"]], [projects[s] for s in spec["targets"]]
    details: dict[str, list[dict[str, str]]] = {k: [] for k in ("read", "accepted", "replied", "skipped", "unseen")}
    receipts: dict[str, dict[str, Any]] = {}
    for proj in targets:
        st, offset_s = spec["receipts"][proj["slug"]]
        upd_iso = _iso_from_ts(now_ts - offset_s)
        details[st].append({"project_id": proj["project_id"], "project_name": proj["project_name"], "slug": proj["slug"], "tag": proj["tag"], "status": st, "updated_at": upd_iso, "linked_handoff_id": ""})
        receipts[proj["project_id"]] = {"status": st, "updated_at": upd_iso, "linked_handoff_id": ""}
    ro, acc, rep, skp, uns = (len(details[k]) for k in ("read", "accepted", "replied", "skipped", "unseen"))
    created_ts, is_grp = now_ts - spec["age_s"], spec["scope"] == "group"
    return {
        "id": spec["id"], "kind": spec["kind"], "area": spec["area"], "summary": spec["summary"],
        "header": f"[{spec['kind']}][{spec['area']}] {spec['summary']}", "affects": spec["affects"],
        "scope": spec["scope"], "group_tag": spec.get("group_tag", "") if is_grp else "",
        "group_tags": list(spec.get("group_tags") or []) if is_grp else [], "group_label": spec.get("group_label", "") if is_grp else "",
        "to_raw": spec["to_raw"], "sender_project_id": sender["project_id"], "sender_project_name": sender["project_name"],
        "sender_slug": sender["slug"], "sender_tag": sender["tag"], "target_project_ids": [p["project_id"] for p in targets],
        "target_tags": [p["tag"] for p in targets], "target_names": {p["project_id"]: p["project_name"] for p in targets},
        "what_and_why": spec["prose"], "technical_nugget": spec["nugget"], "references": spec["refs"],
        "created_at": _iso_from_ts(created_ts), "created_ts": created_ts, "age": spec["age"], "is_stale": bool(spec.get("stale")),
        "retracted": False, "supersedes_id": spec.get("supersedes", ""), "superseded_by": spec.get("superseded_by", ""),
        "superseded_at": _iso_from_ts(now_ts - spec["sup_age_s"]) if spec.get("sup_age_s") else "", "my_status": "sent",
        "is_gemini_request": bool(spec.get("is_gemini_request") or spec["scope"] == GEMINI_RECIPIENT_ID or GEMINI_RECIPIENT_ID in receipts),
        "gemini_status": str((receipts.get(GEMINI_RECIPIENT_ID) or {}).get("status") or "unseen") if GEMINI_RECIPIENT_ID in receipts else "",
        "counts": {"read": ro + acc + rep, "read_only": ro, "accepted": acc, "replied": rep, "skipped": skp, "unseen": uns, "total": len(targets)},
        "receipts": receipts, "receipt_details": details,
    }

def build_demo_relay_snapshot(version: str = "") -> dict[str, Any]:
    """Return a synthetic, depersonalized Project Note bundle matching unlocked /web/api/relay."""
    now_ts = float(int(time.time()))
    catalog = [
        ("demo-proj-agy-nexus-mcp", "AGY Nexus MCP", "agy-nexus-mcp", ["core"], "Hardening cross-repo project note tools", "Publish mobile drawer polish"),
        ("demo-proj-quiet-ui-skills", "Quiet UI Skills", "quiet-ui-skills", ["core"], "Refining monochrome card spacing", "Audit accessible focus rings"),
        ("demo-proj-telemetry-hub", "Telemetry Hub", "telemetry-hub", ["core", "platform"], "Aligning top navigation search bar", "Verify worker cache headers"),
        ("demo-proj-schema-registry", "Schema Registry", "schema-registry", ["platform"], "Updating schema card typography", "Adopt shared search modal"),
        ("demo-proj-docs-portal", "Docs Portal", "docs-portal", ["platform"], "Testing dark theme contrast", "Sync header breakpoint tokens"),
        ("demo-proj-advanced-network-utilities", "Advanced Network Utilities", "advanced-network-utilities", [], "Tuning packet trace summaries", "Export clean diagnostic tables"),
    ]
    groups = [{"tag": tag, "label": label, "project_ids": [pid for pid, _, _, grps, _, _ in catalog if tag in grps]} for tag, label in (("core", "Core"), ("platform", "Platform"))]
    projects = {s: {"project_id": pid, "project_name": name, "slug": s, "tag": f"@{s}", "groups": list(grps)} for pid, name, s, grps, _, _ in catalog}
    projects[GEMINI_RECIPIENT_ID] = dict(GEMINI_META)
    statuses = [{"project_id": pid, "project_name": name, "slug": s, "tag": f"@{s}", "groups": list(grps), "working_on_now": cur, "up_next": nxt, "updated_at": _iso_from_ts(now_ts - (i + 1) * 1800), "updated_ts": now_ts - (i + 1) * 1800, "age": f"{(i + 1) * 30}m ago"} for i, (pid, name, s, grps, cur, nxt) in enumerate(catalog)]
    core_slugs = [s for _, _, s, grps, _, _ in catalog if "core" in grps]
    platform_slugs = [s for _, _, s, grps, _, _ in catalog if "platform" in grps]
    all_slugs = [s for _, _, s, _, _, _ in catalog]
    specs = [
        {"id": "rly-0006", "kind": "QUESTION", "area": "share-fallback", "summary": "Confirm Web Share clipboard fallback across compact desktop drawers", "affects": ["js", "mcp"], "scope": "gemini", "to_raw": "@gemini", "sender": "agy-nexus-mcp", "targets": ["gemini"], "age_s": 3600, "age": "1h ago", "is_gemini_request": True, "prose": "Need an architectural review on whether share actions without navigator share support should copy the card link silently or open an inline toast.", "nugget": "const canShare = typeof navigator.share === 'function';", "refs": [{"repo_commit": "agy-nexus-mcp@4f5e6a7", "path_span": "web/v9/v9_workspace_notes.js#L45-L68", "session_id": "demo-sess-06"}], "receipts": {"gemini": ("unseen", 3600)}},
        {"id": "rly-0005", "kind": "FYI", "area": "nav-search", "summary": "Federated search index refreshed across workspace docs and tools", "affects": ["search-index", "js"], "scope": "all", "to_raw": "@all", "sender": "telemetry-hub", "targets": [s for s in all_slugs if s != "telemetry-hub"], "age_s": 7200, "age": "2h ago", "prose": "The shared site search index now covers newly added workbench topics so readers find cross-site guides from any header bar.", "nugget": "window.NX_SEARCH_MANIFEST_VERSION = '2026.11.2';", "refs": [{"repo_commit": "telemetry-hub@a1b2c3d", "path_span": "web/search_index.js#L12-L40", "session_id": "demo-sess-05"}], "receipts": {"agy-nexus-mcp": ("read", 3600), "quiet-ui-skills": ("read", 3000), "schema-registry": ("accepted", 1800), "docs-portal": ("unseen", 7200), "advanced-network-utilities": ("skipped", 1200)}},
        {"id": "rly-0004", "kind": "BREAKING", "area": "topbar-tokens", "summary": "Header height standardized to 56px across desktop viewports", "affects": ["css", "html"], "scope": "group", "group_tag": "platform", "group_tags": ["platform"], "group_label": "Platform", "to_raw": "@platform", "sender": "telemetry-hub", "targets": [s for s in platform_slugs if s != "telemetry-hub"], "age_s": 21600, "age": "6h ago", "prose": "All platform portals now share one top bar height so switching between tabs never shifts the layout vertically.", "nugget": ":root {\n  --nx-topbar-h: 56px;\n}", "refs": [{"repo_commit": "telemetry-hub@d4e5f6a", "path_span": "web/topbar.css#L1-L18", "session_id": "demo-sess-04"}], "receipts": {"schema-registry": ("accepted", 7200), "docs-portal": ("unseen", 21600)}},
        {"id": "rly-0002", "kind": "STYLE", "area": "card-spacing", "summary": "Use 16px internal padding and 1px hairline border on tiles", "affects": ["css"], "scope": "group", "group_tag": "core", "group_tags": ["core"], "group_label": "Core", "to_raw": "@core", "sender": "quiet-ui-skills", "targets": [s for s in core_slugs if s != "quiet-ui-skills"], "age_s": 64800, "age": "18h ago", "supersedes": "rly-0001", "prose": "Updated tile spacing removes crowded margins on compact tablets and supersedes the earlier 12px density guideline.", "nugget": ".nx-card { padding: 16px; border: 1px solid var(--border-hairline); }", "refs": [{"repo_commit": "quiet-ui-skills@7c8d9e0", "path_span": "styles/cards.css#L22-L35", "session_id": "demo-sess-02"}], "receipts": {"agy-nexus-mcp": ("accepted", 40000), "telemetry-hub": ("read", 32000)}},
        {"id": "rly-0003", "kind": "HANDOFF", "area": "worker-cache", "summary": "Verify edge cache bypass rules on portal media bundles", "affects": ["worker"], "scope": "directed", "to_raw": "@docs-portal", "sender": "agy-nexus-mcp", "targets": ["docs-portal"], "age_s": 96 * 3600, "age": "4d ago", "stale": True, "prose": "Portal media headers need a quick verification pass before weekend traffic arrives so signed gallery images refresh immediately.", "nugget": "Cache-Control: private, max-age=604800", "refs": [{"repo_commit": "agy-nexus-mcp@112233a", "path_span": "src/agy_nexus/web_routes.py#L170-L180", "session_id": "demo-sess-03"}], "receipts": {"docs-portal": ("unseen", 96 * 3600)}},
        {"id": "rly-0001", "kind": "STYLE", "area": "card-spacing", "summary": "Initial 12px padding baseline for summary tiles", "affects": ["css"], "scope": "group", "group_tag": "core", "group_tags": ["core"], "group_label": "Core", "to_raw": "@core", "sender": "quiet-ui-skills", "targets": [s for s in core_slugs if s != "quiet-ui-skills"], "age_s": 5 * 86400, "age": "5d ago", "superseded_by": "rly-0002", "sup_age_s": 64800, "prose": "Earlier compact tile padding kept rows dense before tablet testing showed 16px improves visual balance.", "nugget": ".nx-card { padding: 12px; }", "refs": [{"repo_commit": "quiet-ui-skills@010203b", "path_span": "styles/cards.css#L10-L18", "session_id": "demo-sess-01"}], "receipts": {"agy-nexus-mcp": ("read", 4 * 86400), "telemetry-hub": ("read", 4 * 86400)}},
    ]
    return {"ok": True, "locked": False, "demo": True, "version": version, "counts": {"active_30d_count": 5, "unread_count": 4, "directed_count": 1, "gemini_count": 1, "stale_count": 1, "superseded_count": 1, "active_projects_count": len(catalog)}, "groups": groups, "project_statuses": statuses, "messages": [_demo_msg(spec, projects, now_ts) for spec in specs]}
