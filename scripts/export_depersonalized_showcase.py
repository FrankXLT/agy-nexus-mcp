#!/usr/bin/env python3
"""scripts/export_depersonalized_showcase.py — Export Live Telemetry to Public v5.6.6 Showcases.
Applies deterministic SHA-256 aliasing, writes `web/demo_snapshot.js`, and updates README.md ASCII blocks."""
from __future__ import annotations
import argparse, copy, hashlib, hmac, json, math, os, re, sys
from pathlib import Path
from typing import Any
REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(REPO_ROOT / "src"), str(REPO_ROOT / "scripts")): sys.path.insert(0, _p) if _p not in sys.path else None
from agy_nexus import __version__; from agy_nexus.ascii_default import render_ascii_default, render_ascii_quick; from agy_nexus.ascii_rich import render_ascii_rich
from agy_nexus.bucket_api import build_workspace_tree_payload; from agy_nexus.code_health import get_code_health_summary; from agy_nexus.config import AGY_BG_DIR, AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_DB_FILE; from agy_nexus.git_remote import PUBLIC_REPOS, sanitize_remote_url
from agy_nexus.model_pricing import get_canonical_model_keys; from agy_nexus.relay_schema import build_demo_relay_snapshot; from agy_nexus.session_tree import build_project_session_tree, render_ascii_session_tree; from agy_nexus.stats import build_nexus_stats_bundle
from showcase_digest_scrub import build_demo_notices, collect_short_id_map, depersonalize_api_digest, depersonalize_error_summary_probes, depersonalize_run_advisor
from showcase_cidr_scrub import assert_no_cidr_leaks, scrub_bundle_cidr_radar; from showcase_git_fixtures import build_demo_git_fixtures, depersonalize_git_summary, resolve_showcase_anchor_date
from showcase_privacy_ext import DOMAIN_TITLES as _DOMAIN_TITLES, REALISTIC_PROJECT_POOL, assert_no_export_leaks, collect_real_cids, depersonalize_daily_cost_by_pool, depersonalize_difficulty_workload, depersonalize_speed_first_pass, load_all_secret_values, normalize_handoff_branch, pick_realistic_alias, repo_slug_from_ws, scrub_extra_text_guards
SHOWCASE_SALT = b"agy-nexus-v323-public-showcase"
_PUBLIC_MCP_SERVERS: frozenset[str] = frozenset({"chrome-devtools", "puppeteer", "searxng", "playwright", "serena", "gitlab", "agy-praxis-mcp", "agy-nexus-mcp", "n8n", "npm", "portainer", "nginx-proxy-manager", "uptime-kuma", "mqtt", "snmp", "firewalla", "netutils", "github", "filesystem", "fetch", "sqlite", "postgres", "memory", "sequential-thinking", "context7", "gemini-api_gemini-api-docs"})
# SHA-256[:12] hashes of private slugs/project names -> clean public open-source aliases.
_WS_HASH_ALIASES: dict[str, tuple[str, str]] = {
    "d3b2fffdf371": ("deploy-runner", "Deploy Runner"), "7e4712893a83": ("release-bot", "Release Bot"),
    "b69a2bdcf5ff": ("docs-portal", "Docs Portal"), "c79698445329": ("docs-portal", "Docs Portal"), "c96d8cec0414": ("docs-portal", "Docs Portal"),
    "706b7e095944": ("queue-worker", "Queue Worker"), "5ee3540e48a0": ("edge-router", "Edge Router"), "6f85b417c3da": ("edge-router", "Edge Router"),
    "03aac20b09f0": ("telemetry-pipeline", "Telemetry Pipeline"), "e4618e9965fa": ("telemetry-pipeline", "Telemetry Pipeline"), "0bcd728f4324": ("telemetry-pipeline", "Telemetry Pipeline"),
    "1cca6683e2c3": ("notification-hub", "Notification Hub"), "6ab73f5201aa": ("graphql-mesh", "GraphQL Mesh"), "fdab4c070761": ("graphql-mesh", "GraphQL Mesh"), "68ed130a8c40": ("graphql-mesh", "GraphQL Mesh"),
    "870cda499a7c": ("config-store", "Config Store"), "855b121cc8bb": ("config-store", "Config Store"),
    "2f23e841e448": ("scratch-prototypes", "Scratch Prototypes"), "81df0b8858d1": ("scratch-prototypes", "Scratch Prototypes"),
    "d6ae5d4f33c5": ("release-bot", "Release Bot"), "e25f1cb29a5e": ("media-transcoder", "Media Transcoder"),
    "a6e9ab25d0a2": ("design-system", "Design System"), "5639308b1ddd": ("analytics-core", "Analytics Core"),
    "5c61d4f74fd5": ("search-indexer", "Search Indexer"), "251615180347": ("search-indexer", "Search Indexer"), "51f3746109d1": ("search-indexer", "Search Indexer"),
}
_SCRUB_TOKEN_REPLACEMENTS: dict[str, str] = {
    "d14f94143998": "example.invalid", "d7b198e6b435": "example.invalid", "8a802bc9956a": "edge-node", "43a90bfe213e": "nas-01", "13398c7a9455": "nas-01",
    "8c214ac536b7": "nas-02", "2a6574634363": "nas-02", "b1426473816d": "ip-cam", "8ba6d143eee8": "notes-hub",
    "07a07ff2a800": "oidc-sso", "d98970309b28": "doc-archive", "ce29c26322ab": "container-host",
    "422068e530b9": "docs", "306f3216ffb6": "docs-core", "1d19d799bfb7": "docs-arch", "8d66bc0b2ba7": "docs-web",
    "b4da5cf46e4c": "docs-api", "aa50c46bd048": "docs-cli", "706b7e095944": "queue-worker", "51f3746109d1": "search-indexer",
    "6f85b417c3da": "edge-router", "0bcd728f4324": "telemetry-pipeline", "03aac20b09f0": "telemetry-pipeline", "fa232a37422c": "telemetry-pipeline",
    "1cca6683e2c3": "notification-hub", "68ed130a8c40": "graphql-mesh", "ace3ceff4857": "graphql-mesh", "5639308b1ddd": "analytics-core",
    "d6ae5d4f33c5": "release-bot", "c96d8cec0414": "docs-portal", "29478196cd2c": "docs-portal", "ac56ac1145af": "docs-portal",
}
_FALLBACK_TITLES: tuple[str, ...] = ("Phase 1.0 — Core Pipeline Architecture & Modular Hygiene", "Phase 1.1 — Responsive Telemetry Views & Parity Checks", "Phase 1.2 — Worker Buffering, Retry Backoff & Verification")
_TARGET_SLUGS: frozenset[str] = PUBLIC_REPOS | {v[0] for v in _WS_HASH_ALIASES.values()} | {"scratch-prototypes"}
_CLEAN_WORKTREE_LEAVES: tuple[str, ...] = ("feat_api_gateway", "fix_telemetry_sync", "perf_canvas_solver", "feat_oidc_auth", "fix_mobile_grid", "refactor_worker_pool", "feat_cache_layer", "fix_ws_reconnect")
_PROSE_TERM_RE = re.compile(r"(?<![A-Za-z0-9_-])(?:Relay|ARC)(?![A-Za-z0-9_-])")
_HANDOFF_KNOWN_KEYS = frozenset({"handoff_id", "repo_slug", "workspace_path", "title", "claimed_workspace_path", "handoff_file", "ticket_id", "topic_slug", "default_branch", "branch", "claimed_by_conversation_id", "target_conversation_id", "rollover_from", "superseded_by", "superseded_ids", "job_id", "project_id", "project_name"})
def _h12(raw: str) -> str: return hashlib.sha256((raw or "").strip().lower().encode("utf-8")).hexdigest()[:12]
class ShowcaseDepersonalizer:
    """Deterministic 1-to-1 showcase aliaser holding zero private cleartext identifiers."""
    _SLUG_DISPLAY: dict[str, str] = {v[0]: v[1] for v in _WS_HASH_ALIASES.values()} | dict(REALISTIC_PROJECT_POOL) | {"agy-nexus-mcp": "AGY Nexus MCP", "quiet-ui-skills": "Quiet UI Skills", "scratch-prototypes": "Scratch Prototypes"}
    _DISPLAY_CANON: dict[str, str] = {v.lower(): v for v in _SLUG_DISPLAY.values()}
    def __init__(self) -> None:
        self._dynamic_ws, self._mcp_aliases, self._aliased_uuids, self._short_id_map, self._aliased_short_ids, self._pid_to_alias = {}, {}, set(), {}, set(), {}
        self._aliased_repos, self._aliased_ws_ids, self._aliased_ws_paths = {"scratch-prototypes"}, set(), set()
        self._home_user, self._secret_vals, self._TARGET_SLUGS, self._PUBLIC_REPOS = Path.home().name, load_all_secret_values(), _TARGET_SLUGS, PUBLIC_REPOS
        self._SLUG_DISPLAY, self._DISPLAY_CANON = dict(type(self)._SLUG_DISPLAY), dict(type(self)._DISPLAY_CANON)
    def uuid_alias(self, orig_id: str) -> str:
        raw = (orig_id or "").strip()
        if raw == "outside-of-project": self._aliased_ws_ids.add("ws:scratch-prototypes"); return "ws:scratch-prototypes"
        if raw.startswith("ws:"):
            if (low_ws := raw.lower()) in self._aliased_ws_ids: return low_ws
            aliased_ws = f"ws:{self.alias_repo(raw[3:])}"; self._aliased_ws_ids.add(aliased_ws.lower()); return aliased_ws
        if not raw or raw == "__other_projects__": return raw
        if (low := raw.lower()) in self._aliased_uuids: return low
        digest = bytearray(hmac.new(SHOWCASE_SALT, raw.encode("utf-8"), hashlib.sha256).digest()[:16])
        digest[6], digest[8] = (digest[6] & 0x0F) | 0x40, (digest[8] & 0x3F) | 0x80
        hx = digest.hex()
        aliased = f"{hx[:8]}-{hx[8:12]}-{hx[12:16]}-{hx[16:20]}-{hx[20:32]}"
        self._aliased_uuids.add(aliased)
        if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", low) and low[:8] not in self._aliased_short_ids:
            self._short_id_map.setdefault(low[:8], aliased[:8]); self._aliased_short_ids.add(aliased[:8])
        return aliased
    def sha_alias(self, orig_sha: str) -> str: return hashlib.sha256(SHOWCASE_SALT + orig_sha.encode("utf-8")).hexdigest()[: len(orig_sha)] if orig_sha else ""
    def alias_repo(self, raw_slug: str, *, already_aliased: bool = False) -> str:
        if not (clean := (raw_slug or "").strip()): return "scratch-prototypes"
        low = clean.lower()
        if low in PUBLIC_REPOS or (already_aliased and (low in _TARGET_SLUGS or low in self._aliased_repos)): return low
        if low in self._dynamic_ws: return self._dynamic_ws[low]
        if (h := _h12(low)) in _WS_HASH_ALIASES: slug = _WS_HASH_ALIASES[h][0]; self._aliased_repos.add(slug); return slug
        slug, disp = pick_realistic_alias(low, _TARGET_SLUGS | set(self._dynamic_ws.values()))
        self._dynamic_ws[low] = slug; self._aliased_repos.add(slug)
        self._SLUG_DISPLAY.setdefault(slug, disp); self._DISPLAY_CANON.setdefault(disp.lower(), disp)
        return slug
    def alias_project_name(self, pid: str, pname: str, fallback_slug: str = "") -> str:
        raw_p, fb_low = (pname or "").strip(), (fallback_slug or "").strip().lower()
        if (low_p := raw_p.lower()) == "other projects" or pid == "__other_projects__": return "Other Projects"
        if pid and pid in self._pid_to_alias: return self._pid_to_alias[pid][1]
        for cand in (low_p, fb_low):
            if cand in self._DISPLAY_CANON: return self._DISPLAY_CANON[cand]
            if cand in self._SLUG_DISPLAY: return self._SLUG_DISPLAY[cand]
            if cand and _h12(cand) in _WS_HASH_ALIASES: return _WS_HASH_ALIASES[_h12(cand)][1]
        aliased_slug = self.alias_repo(fallback_slug or raw_p)
        return self._SLUG_DISPLAY.get(aliased_slug) or aliased_slug.replace("-", " ").title()
    def scrub_text(self, text: str) -> str:
        if not text: return ""
        out = scrub_extra_text_guards(text, self._secret_vals)
        if self._home_user and len(self._home_user) >= 3:
            out = re.sub(rf"\b{re.escape(self._home_user)}\b", "dev", out.replace(f"/home/{self._home_user}/", "/home/dev/").replace(f"/Users/{self._home_user}/", "/home/dev/"), flags=re.I)
        out = re.sub(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "dev@example.invalid", out)
        out = re.sub(r"\b(?:192\.168|10\.\d+|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b", "10.0.0.10", out)
        for tok in set(re.findall(r"[A-Za-z0-9][A-Za-z0-9&._:/-]{2,}", out)):
            for part in dict.fromkeys([tok, *[s for s in re.split(r"[/\\:]", tok) if len(s) >= 3]]):
                hx = _h12(part)
                if (rep := _WS_HASH_ALIASES[hx][0] if hx in _WS_HASH_ALIASES else _SCRUB_TOKEN_REPLACEMENTS.get(hx)):
                    out = re.sub(rf"(?<![A-Za-z0-9_-]){re.escape(part)}(?![A-Za-z0-9_-])", rep, out)
            for part in {p for p in re.split(r"[-_./:]", tok) if len(p) >= 3}:
                hx = _h12(part)
                if (rep := _WS_HASH_ALIASES[hx][0] if hx in _WS_HASH_ALIASES else _SCRUB_TOKEN_REPLACEMENTS.get(hx)):
                    out = re.sub(rf"(?<![A-Za-z0-9]){re.escape(part)}(?![A-Za-z0-9])", rep, out)
        out = re.sub(r"\[([A-Za-z0-9]{2,5})-", lambda m: f"[{_SCRUB_TOKEN_REPLACEMENTS.get(_h12(m.group(1)), m.group(1))}-", out)
        out = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", lambda m: self.uuid_alias(m.group(0)), out, flags=re.I)
        return _scrub_dyn_ws(out, self)
    def alias_workspace_path(self, raw_ws: str, repo_slug_hint: str = "", *, already_aliased: bool | None = None) -> str:
        ws = (raw_ws or "").strip().rstrip("/")
        if not ws: return ""
        if ws in self._aliased_ws_paths: return ws
        parts, raw_ws_slug = [p for p in Path(ws.replace("\\", "/")).parts if p and p != "/"], repo_slug_from_ws(ws)
        if repo_slug_hint:
            hint_low = repo_slug_hint.strip().lower()
            al_set = self._aliased_repos | {v[0].lower() for v in self._pid_to_alias.values() if v and v[0]}
            is_al = already_aliased if already_aliased is not None else (hint_low in al_set and raw_ws_slug.lower() != hint_low)
            aliased_repo = self.alias_repo(repo_slug_hint, already_aliased=is_al)
        else: aliased_repo = self.alias_repo(raw_ws_slug)
        if "worktrees" in parts:
            idx_w = parts.index("worktrees"); leaf = parts[idx_w + 2] if idx_w + 2 < len(parts) else (parts[idx_w + 1] if idx_w + 1 < len(parts) else "feat")
            clean_leaf = leaf if aliased_repo in PUBLIC_REPOS else _CLEAN_WORKTREE_LEAVES[int(_h12(leaf), 16) % len(_CLEAN_WORKTREE_LEAVES)]
            res = f"/home/dev/.gemini/antigravity/worktrees/{aliased_repo}/{clean_leaf}"
        else: res = f"/home/dev/agentic_workspace/{'configuration' if 'configuration' in parts else ('workbooks' if 'workbooks' in parts else 'projects')}/{aliased_repo}"
        self._aliased_ws_paths.add(res); return res
    def alias_title(self, raw_title: str, repo_slug: str, key_hint: str, idx_fallback: int = 0) -> str:
        if repo_slug in PUBLIC_REPOS and "Home" not in raw_title and ".lan" not in raw_title: return _PROSE_TERM_RE.sub("Sync", self.scrub_text(raw_title))
        if repo_slug == "quiet-ui-skills": return _PROSE_TERM_RE.sub("Sync", self.scrub_text(re.sub(r"\bHome\s+[A-Za-z]+\b", "Smart Telemetry", raw_title)))
        pool = _DOMAIN_TITLES.get(repo_slug) or _FALLBACK_TITLES
        return pool[int(_h12(key_hint or raw_title or str(idx_fallback)), 16) % len(pool)]
    def alias_handoff_id(self, raw_hid: str) -> str:
        if not raw_hid or "-" not in raw_hid: return raw_hid
        slug, num = raw_hid.rsplit("-", 1); return f"{self.alias_repo(slug)}-{num}"
def _scrub_handoff_record(rec: dict[str, Any], dp: ShowcaseDepersonalizer, fallback_slug: str, idx_rec: int, pid_override: str = "", pname_override: str = "") -> dict[str, Any]:
    new_repo, hid = dp.alias_repo(str(rec.get("repo_slug") or fallback_slug)), dp.alias_handoff_id(str(rec.get("handoff_id") or rec.get("ticket_id") or ""))
    rec["handoff_id"], rec["repo_slug"] = hid, new_repo
    rec["workspace_path"], rec["title"] = dp.alias_workspace_path(str(rec.get("workspace_path") or ""), new_repo, already_aliased=True), dp.alias_title(str(rec.get("title") or ""), new_repo, hid, idx_rec)
    if rec.get("claimed_workspace_path"): rec["claimed_workspace_path"] = dp.alias_workspace_path(str(rec["claimed_workspace_path"]), new_repo, already_aliased=True)
    if rec.get("handoff_file"): rec["handoff_file"] = f"staged_handoffs/{hid}.md"
    for k_id in ("ticket_id", "topic_slug"):
        if k_id in rec: rec[k_id] = hid
    for bk in ("default_branch", "branch"):
        if rec.get(bk): rec[bk] = normalize_handoff_branch(rec[bk], new_repo in PUBLIC_REPOS, dp)
    for k_uuid in ("claimed_by_conversation_id", "target_conversation_id", "rollover_from"):
        if rec.get(k_uuid): rec[k_uuid] = dp.uuid_alias(str(rec[k_uuid]))
    if rec.get("superseded_by"): rec["superseded_by"] = dp.alias_handoff_id(str(rec["superseded_by"]))
    if isinstance(rec.get("superseded_ids"), list): rec["superseded_ids"] = [dp.alias_handoff_id(str(sid)) for sid in rec["superseded_ids"]]
    if rec.get("job_id"): rec["job_id"] = f"job-{dp.sha_alias(str(rec['job_id']))[:8]}"
    raw_pid = str(rec.get("project_id") or "")
    if pid_override or raw_pid: rec["project_id"] = pid_override or dp.uuid_alias(raw_pid)
    if pname_override or rec.get("project_name"): rec["project_name"] = pname_override or dp.alias_project_name(raw_pid, str(rec.get("project_name") or ""), new_repo)
    for rk in ("notes", "preview", "task_preview", "prompt", "handoff_markdown", "summary", "completion_notes", "resolution_notes", "gotchas", "wave_label", "task"): rec.pop(rk, None)
    for k, v in list(rec.items()):
        if k not in _HANDOFF_KNOWN_KEYS and isinstance(v, (str, list, dict)): rec[k] = _scrub_demo_val(v, dp)
    return rec
def _scrub_dyn_ws(text: str, dp: ShowcaseDepersonalizer) -> str:
    out = text
    for raw_ws, alias_ws in sorted(dp._dynamic_ws.items(), key=lambda kv: len(kv[0]), reverse=True):
        if len(raw_ws) >= 3:
            for c in (raw_ws, raw_ws.replace("-", "_")):
                if c in out.lower(): out = re.sub(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![A-Za-z0-9])", alias_ws, out, flags=re.I)
    return out
def _sanitize_project_cockpit(out: dict[str, Any], dp: ShowcaseDepersonalizer, fallback_slug: str, aliased_pname: str, *, is_rollup: bool = False) -> str:
    rev_slug = next((k for k, v in dp._SLUG_DISPLAY.items() if v == aliased_pname), "")
    slug = "" if is_rollup else (dp.alias_repo(fallback_slug) if fallback_slug else (rev_slug or dp.alias_repo(aliased_pname)))
    out.update(sanitize_remote_url(str(out.get("repo_url") or ""), demo_mode=True, project_slug=slug, project_name=aliased_pname) if slug in PUBLIC_REPOS else {"repo_provider": "", "repo_label": "", "repo_url": ""})
    for sk in ("slug", "project_slug"):
        if sk in out: out[sk] = slug
    fb_won = "" if is_rollup else next((str(s.get("title") or "") for s in (out.get("sessions") or []) if isinstance(s, dict) and s.get("title")), "")
    out["working_on_now"] = _PROSE_TERM_RE.sub("Sync", _scrub_dyn_ws(dp.scrub_text(fb_won), dp))[:240] if fb_won else ""
    out["active_staged_handoffs"] = max(0, int(out["active_staged_handoffs"]) if out.get("active_staged_handoffs") is not None else int(out.get("staged_count") or 0) + int(out.get("in_work_handoff_count") or out.get("in_work_count") or 0))
    out["unread_relays"] = max(0, int(out.get("unread_relays") or 0))
    sess_caps = sum(max(0, int(s.get("capture_count") or 0)) for s in (out.get("sessions") or []) if isinstance(s, dict))
    out["capture_count"] = max(0, int(out.get("capture_count") or 0), sess_caps)
    if "git_summary" in out or isinstance(out.get("git_summary"), dict): out["git_summary"] = depersonalize_git_summary(out.get("git_summary"), dp, slug=slug, is_public=(slug in PUBLIC_REPOS), is_rollup=is_rollup)
    return slug
def _depersonalize_project_group(pg: dict[str, Any], dp: ShowcaseDepersonalizer) -> dict[str, Any]:
    out = copy.deepcopy(pg)
    raw_pid, raw_pname = str(out.get("project_id") or ""), str(out.get("project_name") or "")
    is_rollup = raw_pid == "__other_projects__" or bool(out.get("is_rollup"))
    first_ws = next((str(s.get("workspace_path") or "") for s in (out.get("sessions") or []) if isinstance(s, dict) and s.get("workspace_path")), "")
    ws_hint = first_ws or str(out.get("workspace_path") or "") or next((str(w) for w in (out.get("workspaces") or []) if w), "")
    fallback_slug = (repo_slug_from_ws(ws_hint) if ws_hint else "") or str(out.get("slug") or out.get("project_slug") or "")
    aliased_pname = dp.alias_project_name(raw_pid, raw_pname, fallback_slug)
    if raw_pid and not is_rollup: dp._pid_to_alias.setdefault(raw_pid, (next((k for k, v in dp._SLUG_DISPLAY.items() if v == aliased_pname), ""), aliased_pname))
    out["project_id"], out["project_name"] = dp.uuid_alias(raw_pid), aliased_pname
    if isinstance(out.get("workspace_path"), str) and out["workspace_path"]: out["workspace_path"] = dp.alias_workspace_path(out["workspace_path"], fallback_slug, already_aliased=False)
    if isinstance(out.get("workspaces"), list): out["workspaces"] = [dp.alias_workspace_path(w, fallback_slug, already_aliased=False) for w in out["workspaces"]]
    for idx_s, s in enumerate(out.get("sessions") or []):
        new_ws = dp.alias_workspace_path(str(s.get("workspace_path") or ""), fallback_slug, already_aliased=False)
        repo_s = repo_slug_from_ws(new_ws) if new_ws else (dp.alias_repo(fallback_slug) or "scratch-prototypes")
        cid = dp.uuid_alias(str(s.get("conversation_id") or ""))
        s["conversation_id"], s["short_id"], s["project_id"], s["project_name"], s["workspace_path"], s["workspace_short"] = cid, cid[:8], out["project_id"], aliased_pname, new_ws, (Path(new_ws).name if new_ws else repo_s)
        s["title"] = dp.alias_title(str(s.get("title") or ""), repo_s, cid, idx_s)
        for rk in ("task_preview", "notes", "summary", "preview", "prompt"): s.pop(rk, None)
    for idx_h, ho in enumerate(out.get("staged_handoffs") or []): _scrub_handoff_record(ho, dp, fallback_slug, idx_h, out["project_id"], aliased_pname)
    slug = _sanitize_project_cockpit(out, dp, fallback_slug, aliased_pname, is_rollup=is_rollup)
    if isinstance(cb := out.get("context_budget"), dict):
        if cb.get("top_session_id"): cb["top_session_id"] = dp.uuid_alias(str(cb["top_session_id"]))
        if cb.get("top_session_title"): cb["top_session_title"] = dp.alias_title(str(cb["top_session_title"]), slug, str(cb.get("top_session_id") or ""))
    if isinstance(ch_s := out.get("code_health"), dict):
        out["code_health"] = _scrub_demo_val(ch_s, dp)
        if isinstance(out["code_health"].get("workspace_path"), str) and out["code_health"]["workspace_path"]: out["code_health"]["workspace_path"] = dp.alias_workspace_path(out["code_health"]["workspace_path"], slug or fallback_slug, already_aliased=bool(slug))
    if isinstance(out.get("projects"), list): out["projects"] = _dedupe_project_list([p for p in out["projects"] if isinstance(p, dict)], dp, sum_metrics=True)
    return out
def _scrub_demo_val(val: Any, dp: ShowcaseDepersonalizer) -> Any:
    if isinstance(val, str): return _PROSE_TERM_RE.sub("Sync", _scrub_dyn_ws(dp.scrub_text(val), dp))
    if isinstance(val, list): return [_scrub_demo_val(x, dp) for x in val]
    return {(dp.scrub_text(k) if isinstance(k, str) else k): _scrub_demo_val(v, dp) for k, v in val.items()} if isinstance(val, dict) else val
def _alias_mcp_server(raw_name: str, dp: ShowcaseDepersonalizer) -> str:
    if not (clean := (raw_name or "").strip()): return ""
    if clean.lower() in _PUBLIC_MCP_SERVERS: return clean
    out = _scrub_dyn_ws(dp.scrub_text(clean), dp)
    if out.lower() == clean.lower(): out = dp._mcp_aliases.setdefault(clean.lower(), f"service-mcp-{len(dp._mcp_aliases) + 1:02d}")
    else: dp._mcp_aliases.setdefault(clean.lower(), out)
    return out
def _depersonalize_server_row(srv: dict[str, Any], dp: ShowcaseDepersonalizer) -> None:
    if isinstance(srv.get("workspaces"), list):
        srv["workspaces"] = [dp.alias_workspace_path(str(w)) for w in srv["workspaces"]]
        srv["workspace_names"] = [Path(w).name for w in srv["workspaces"]]
    elif isinstance(srv.get("workspace_names"), list): srv["workspace_names"] = [dp.alias_repo(str(wn)) for wn in srv["workspace_names"]]
    if isinstance(srv.get("project_ids"), list): srv["project_ids"] = [dp.uuid_alias(str(pid)) for pid in srv["project_ids"]]
    if isinstance(srv.get("server"), str): srv["server"] = _alias_mcp_server(srv["server"], dp)
def _depersonalize_wire_telemetry(wt: Any, dp: ShowcaseDepersonalizer) -> Any:
    if not isinstance(wt, dict): return _scrub_demo_val(wt, dp)
    buckets: list[Any] = [wt.get("schema_servers")]
    if isinstance((hs := wt.get("protocol_handshakes")), dict):
        hs.pop("mcp_schema_warning", None); buckets.extend(hs.get(lk) for lk in ("schema_servers", "mcp_servers", "other_servers"))
    for rows in buckets:
        for srv in (rows if isinstance(rows, list) else ()): _depersonalize_server_row(srv, dp) if isinstance(srv, dict) else None
    seen_rc: set[int] = set()
    for rc in (r for lk in ("recent_calls", "window_calls") for r in (wt.get(lk) or ()) if isinstance(r, dict) and isinstance(r.get("server"), str) and id(r) not in seen_rc): seen_rc.add(id(rc)); rc["server"] = _alias_mcp_server(rc["server"], dp)
    if isinstance((bs := wt.get("by_server")), dict): wt["by_server"] = {_alias_mcp_server(str(k), dp): v for k, v in bs.items()}
    for row in (r for r in (wt.get("top_subtools") or ()) if isinstance(r, dict) and isinstance(r.get("server"), str)):
        row["server"] = (ns := _alias_mcp_server(row["server"], dp)); row.update({"display_name": f"{ns}:{row.get('subtool') or ''}"} if "display_name" in row else {})
    return _scrub_demo_val(wt, dp)
def _sanitize_demo_run_advisor(raw_ra: Any, dp: ShowcaseDepersonalizer) -> dict[str, Any] | None: return depersonalize_run_advisor(raw_ra, dp, _scrub_dyn_ws, _scrub_demo_val)
def _sanitize_demo_api_digest(raw_ad: Any, dp: ShowcaseDepersonalizer) -> dict[str, Any] | None: return depersonalize_api_digest(raw_ad, dp, _alias_mcp_server, _scrub_dyn_ws, scrub_val_fn=_scrub_demo_val)
def _alias_billing_proj(obj: dict[str, Any], dp: ShowcaseDepersonalizer) -> str:
    raw_pid, raw_pname, raw_slug = str(obj.get("project_id") or ""), str(obj.get("project_name") or ""), str(obj.get("slug") or "")
    aliased_pname = dp.alias_project_name(raw_pid, raw_pname, raw_slug)
    rev_slug = next((k for k, v in dp._SLUG_DISPLAY.items() if v == aliased_pname), "")
    slug = "" if raw_pid == "__other_projects__" else (dp.alias_repo(raw_slug) if raw_slug else (rev_slug or dp.alias_repo(aliased_pname)))
    obj["project_id"], obj["project_name"], obj["slug"] = dp.uuid_alias(raw_pid), aliased_pname, slug
    return slug
def _depersonalize_home_billing(hb: Any, dp: ShowcaseDepersonalizer) -> Any:
    if not isinstance(hb, dict): return _scrub_demo_val(hb, dp)
    proj_map: dict[str, tuple[str, str]] = {}
    for r in hb.get("project_cost_rows") or []:
        if not isinstance(r, dict): continue
        raw_pid = str(r.get("project_id") or "")
        slug = _alias_billing_proj(r, dp)
        if raw_pid: proj_map[raw_pid] = (str(r["project_id"]), str(r["project_name"]))
        r.update(sanitize_remote_url(str(r.get("repo_url") or ""), demo_mode=True, project_slug=slug, project_name=r["project_name"]) if slug in PUBLIC_REPOS else {"repo_provider": "", "repo_label": "", "repo_url": ""})
    if isinstance((dcp := hb.get("daily_cost_by_project")), dict):
        for s in dcp.get("series") or []:
            if not isinstance(s, dict): continue
            r_pid, r_lbl = str(s.get("project_id") or ""), str(s.get("label") or "")
            new_pid, new_lbl = proj_map.get(r_pid) or (dp.uuid_alias(r_pid) if r_pid else "", dp.alias_project_name(r_pid, r_lbl, ""))
            if new_pid: s["project_id"] = new_pid
            s["label"] = new_lbl
    if isinstance(hb.get("fleet_alloc_index"), dict):
        hb["fleet_alloc_index"] = {dp.uuid_alias(str(k)): _scrub_demo_val(v, dp) for k, v in hb["fleet_alloc_index"].items()}
    for sub_k in [k for k in ("summary", "role_cost_rows", "model_rate_card") if hb.get(k) is not None]: hb[sub_k] = _scrub_demo_val(hb[sub_k], dp)
    if isinstance(hb.get("daily_cost_by_pool"), dict): hb["daily_cost_by_pool"] = depersonalize_daily_cost_by_pool(hb["daily_cost_by_pool"], dp)
    return hb
def _depersonalize_project_billing(pb: Any, dp: ShowcaseDepersonalizer) -> Any:
    if not isinstance(pb, dict): return _scrub_demo_val(pb, dp)
    slug = _alias_billing_proj(pb, dp)
    for row in pb.get("session_cost_ledger") or []:
        if not isinstance(row, dict): continue
        row["conversation_id"], row["short_id"] = (cid := dp.uuid_alias(str(row.get("conversation_id") or ""))), cid[:8]
        row["title"] = dp.alias_title(str(row.get("title") or ""), slug or "scratch-prototypes", cid)
        if row.get("wave_label") is not None: row["wave_label"] = _PROSE_TERM_RE.sub("Sync", _scrub_dyn_ws(dp.scrub_text(str(row["wave_label"])), dp))
    if isinstance(pb.get("model_rate_card"), list): pb["model_rate_card"] = _scrub_demo_val(pb["model_rate_card"], dp)
    return pb
def _scrub_err_detail(text: str, dp: ShowcaseDepersonalizer) -> str:
    s = re.sub(r"(/agentic_workspace/(?:projects|workbooks|configuration)/)([A-Za-z0-9._-]+)", lambda m: m.group(1) + dp.alias_repo(m.group(2)), text)
    s = re.sub(r"(/\.gemini/antigravity/worktrees/)([A-Za-z0-9._-]+)(?:/([A-Za-z0-9._-]+))?", lambda m: m.group(1) + dp.alias_repo(m.group(2)) + (f"/{_CLEAN_WORKTREE_LEAVES[int(_h12(m.group(3)), 16) % len(_CLEAN_WORKTREE_LEAVES)]}" if m.group(3) else ""), s)
    return _scrub_dyn_ws(dp.scrub_text(s), dp)
def _depersonalize_error_summary(es: Any, dp: ShowcaseDepersonalizer) -> Any:
    if not isinstance(es, dict): return _scrub_demo_val(es, dp)
    sd, canc = es.get("stream_drops"), es.get("canceled_interrupted")
    for rows in (es.get("events"), es.get("recent"), sd.get("recent_drops") if isinstance(sd, dict) else None, canc.get("recent") if isinstance(canc, dict) else None):
        for ev in (rows if isinstance(rows, list) else ()):
            if not isinstance(ev, dict): continue
            for ck in ("conv_id", "conversation_id"):
                if ev.get(ck): ev[ck] = dp.uuid_alias(str(ev[ck]))
            raw_pid = str(ev.get("project_id") or "")
            if raw_pid: ev["project_id"] = dp.uuid_alias(raw_pid)
            if ev.get("repo_slug"): ev["repo_slug"] = dp.alias_repo(str(ev["repo_slug"]))
            for wk in ("workspace_path", "workspace"):
                if ev.get(wk): ev[wk] = dp.alias_workspace_path(str(ev[wk]), str(ev.get("repo_slug") or ""), already_aliased=True)
            if ev.get("project_name"): ev["project_name"] = dp.alias_project_name(raw_pid, str(ev["project_name"]), str(ev.get("repo_slug") or ""))
            if ev.get("title"): ev["title"] = dp.alias_title(str(ev["title"]), str(ev.get("repo_slug") or ""), str(ev.get("conv_id") or ev.get("conversation_id") or ""))
            for dk in ("detail", "message"):
                if ev.get(dk): ev[dk] = _scrub_err_detail(str(ev[dk]), dp)
    return _scrub_demo_val(es, dp)
def _merge_project_group(dst: dict[str, Any], src: dict[str, Any], *, sum_metrics: bool = False) -> None:
    dst["last_updated_ts"] = max(float(dst.get("last_updated_ts") or 0.0), float(src.get("last_updated_ts") or 0.0))
    for arr_k, id_k in (("sessions", "conversation_id"), ("staged_handoffs", "handoff_id")):
        seen = {str(x.get(id_k) or "") for x in (dst.get(arr_k) or [])}
        for x in src.get(arr_k) or []:
            if (xid := str(x.get(id_k) or "")) and xid not in seen: seen.add(xid); dst.setdefault(arr_k, []).append(x)
    dst["staged_count"] = max(int(dst.get("staged_count") or 0), len(dst.get("staged_handoffs") or []))
    for ck in ("in_work_count", "completed_count", "unread_relays", "capture_count"): dst[ck] = int(dst.get(ck) or 0) + int(src.get(ck) or 0)
    dst["active_staged_handoffs"] = max(int(dst.get("active_staged_handoffs") or 0) + int(src.get("active_staged_handoffs") or 0), dst["staged_count"] + int(dst.get("in_work_handoff_count") or dst.get("in_work_count") or 0))
    if not dst.get("working_on_now") and src.get("working_on_now"): dst["working_on_now"] = src["working_on_now"]
    if not dst.get("repo_url") and src.get("repo_url"): dst.update({rk: src.get(rk, "") for rk in ("repo_provider", "repo_label", "repo_url")})
    if sum_metrics:
        for k in ("window_steps", "window_tokens", "active_sessions_count"):
            if k in dst or k in src: dst[k] = int(dst.get(k) or 0) + int(src.get(k) or 0)
        if "window_cost_usd" in dst or "window_cost_usd" in src: dst["window_cost_usd"] = round(float(dst.get("window_cost_usd") or 0.0) + float(src.get("window_cost_usd") or 0.0), 2)
        for sk in ("steps_series", "tokens_series"):
            if isinstance(dst.get(sk), list) and isinstance(src.get(sk), list) and len(dst[sk]) == len(src[sk]): dst[sk] = [a + b for a, b in zip(dst[sk], src[sk])]
def _dedupe_project_list(raw_groups: list[dict[str, Any]], dp: ShowcaseDepersonalizer, *, by_name: dict[str, dict[str, Any]] | None = None, sum_metrics: bool = False) -> list[dict[str, Any]]:
    out, seen = [], (by_name if by_name is not None else {})
    for pg in raw_groups:
        dep = _depersonalize_project_group(pg, dp)
        if not (key := str(dep.get("project_name") or "").strip().lower()): continue
        if key in seen: _merge_project_group(seen[key], dep, sum_metrics=sum_metrics)
        else: seen[key] = dep; out.append(dep)
    return out
def depersonalize_stats_bundle(raw_bundle: dict[str, Any], dp: ShowcaseDepersonalizer) -> dict[str, Any]:
    from build_github_showcase import sanitize_demo_quota_and_pools
    b, seen_ws_ids = copy.deepcopy(raw_bundle), set()
    collect_short_id_map(raw_bundle, dp)
    b["version"] = __version__
    for list_key in ("all_workspaces", "top_workspaces"):
        for w in b.get(list_key) or []:
            if id(w) not in seen_ws_ids: seen_ws_ids.add(id(w)); w["workspace"] = dp.alias_repo(str(w.get("workspace") or ""))
    if isinstance((ws_ser := b.get("workspace_series")), dict):
        ws_ser["keys"] = [dp.alias_repo(k) for k in (ws_ser.get("keys") or [])]
        for map_k in ("layers", "token_layers"): ws_ser[map_k] = {dp.alias_repo(k): v for k, v in (ws_ser.get(map_k) or {}).items()}
    ph, by_ph_name = b.get("project_hierarchy") or {}, {}
    if ph.get("latest_session_id"): ph["latest_session_id"] = dp.uuid_alias(str(ph["latest_session_id"]))
    for pk in ("top_projects", "idle_projects"): ph[pk] = _dedupe_project_list(ph.get(pk) or [], dp, by_name=by_ph_name, sum_metrics=True)
    if isinstance(ph.get("other_projects"), dict): ph["other_projects"] = _depersonalize_project_group(ph["other_projects"], dp)
    if isinstance(ph.get("git_rollup"), dict): ph["git_rollup"] = depersonalize_git_summary(ph["git_rollup"], dp, is_rollup=True)
    if isinstance(b.get("project_scope"), dict): b["project_scope"] = _depersonalize_project_group(b["project_scope"], dp)
    ch = b.get("code_health") or {}
    if isinstance(ch.get("version"), dict): ch["version"] = {"installed": __version__, "remote": f"v{__version__}", "status": "up_to_date", "status_label": f"Up to Date (v{__version__})", "status_dot": "#10b981", "repo": "github.com/FrankXLT/agy-nexus-mcp"}
    for sub_k in [k for k in ("polyglot_health", "local_lsp", "ast_integrity") if k in ch]: ch[sub_k] = _scrub_demo_val(ch[sub_k], dp)
    for sk in [k for k in ("model_drift_status", "subagent_list", "subagent_role_breakdown", "subagent_series", "rework_summary", "billing_comparison", "tier_billing", "model_rate_card") if b.get(k) is not None]: b[sk] = _scrub_demo_val(b[sk], dp)
    if isinstance(b.get("rework_summary"), dict): b["rework_summary"].pop("mcp_schema_warning", None)
    if b.get("home_billing") is not None: b["home_billing"] = _depersonalize_home_billing(b["home_billing"], dp)
    if b.get("project_billing") is not None: b["project_billing"] = _depersonalize_project_billing(b["project_billing"], dp)
    if b.get("error_summary") is not None: b["error_summary"] = _depersonalize_error_summary(depersonalize_error_summary_probes(b["error_summary"], dp, _scrub_dyn_ws), dp)
    if b.get("wire_telemetry") is not None: b["wire_telemetry"] = _depersonalize_wire_telemetry(b["wire_telemetry"], dp)
    if isinstance(b.get("run_advisor"), dict): b["run_advisor"] = _sanitize_demo_run_advisor(b["run_advisor"], dp)
    if isinstance(b.get("api_digest"), dict): b["api_digest"] = _sanitize_demo_api_digest(b["api_digest"], dp)
    if isinstance(b.get("speed_first_pass"), dict): b["speed_first_pass"] = depersonalize_speed_first_pass(b["speed_first_pass"], dp, _scrub_dyn_ws)
    if isinstance(b.get("difficulty_workload"), dict): b["difficulty_workload"] = depersonalize_difficulty_workload(b["difficulty_workload"], dp)
    if isinstance(b.get("daily_cost_by_pool"), dict): b["daily_cost_by_pool"] = depersonalize_daily_cost_by_pool(b["daily_cost_by_pool"], dp)
    b["unmapped_models"], b["unmapped_issue_url"] = [], ""
    if isinstance(cs := b.get("catalog_sync"), dict): rev = int(cs.get("bundled_revision") or 2); b["catalog_sync"] = {"status": "OK", "bundled_revision": rev, "effective_revision": rev, "upstream_revision": rev, "override_active": False, "update_available": False, "local_repo_dirty": False}
    if (bk := b.get("backup_321") or {}) and bk.get("head_sha"): bk["head_sha"] = bk["origin_sha"] = bk["gitlab_sha"] = dp.sha_alias(str(bk["head_sha"])); bk["short_sha"] = bk["head_sha"][:7]
    for sl in (b.get("routing_telemetry") or {}).get("slots") or []:
        raw_pid = str(sl.get("project_id") or "")
        sl["conversation_id"], sl["project_id"], sl["workspace"] = dp.uuid_alias(str(sl.get("conversation_id") or "")), dp.uuid_alias(raw_pid), dp.alias_workspace_path(str(sl.get("workspace") or ""))
        sl["project_name"] = dp.alias_project_name(raw_pid, str(sl.get("project_name") or ""))
        sl["title"] = dp.alias_title(str(sl.get("title") or ""), repo_slug_from_ws(sl["workspace"]) if sl["workspace"] else "scratch-prototypes", sl["conversation_id"])
    b["quota_and_pools"] = sanitize_demo_quota_and_pools(b.get("quota_and_pools"), b.get("model_usage_vs_target"))
    b["usage_calibrator"] = _sanitize_demo_calibrator(b.get("usage_calibrator"), b.get("billing_comparison"), b.get("kpis"))
    b["gemini_api_budget"] = _sanitize_demo_api_budget(b.get("gemini_api_budget"))
    if b.get("hourly_horizons") is not None: b["hourly_horizons"] = _sanitize_hourly_horizons(b["hourly_horizons"], dp)
    b = scrub_bundle_cidr_radar(b); assert_no_cidr_leaks(b.get("doorway_cidr_radar")); return b
def _build_showcase_projects(raw_projects: list[dict[str, Any]], all_workspaces: list[dict[str, Any]], dp: ShowcaseDepersonalizer) -> list[dict[str, Any]]:
    by_name: dict[str, dict[str, Any]] = {}
    projects_out = _dedupe_project_list(raw_projects, dp, by_name=by_name, sum_metrics=False)
    seen_names, base_ts = set(by_name.keys()), max((float(p.get("last_updated_ts") or 0) for p in projects_out), default=1795050000.0)
    for ws_row in all_workspaces:
        if len(projects_out) >= 16: break
        w_slug = dp.alias_repo(str(ws_row.get("workspace") or ""))
        p_disp = dp.alias_project_name("", w_slug, w_slug)
        if (k := p_disp.strip().lower()) in seen_names: continue
        seen_names.add(k)
        ts_val, cid = base_ts - len(projects_out) * 72000.0, dp.uuid_alias(f"demo-{w_slug}")
        proj = {"project_id": dp.uuid_alias(f"proj-{w_slug}"), "project_name": p_disp, "last_updated_ts": ts_val, "staged_count": 0, "in_work_count": 0, "completed_count": 1, "staged_handoffs": [], "sessions": [{"conversation_id": cid, "short_id": cid[:8], "title": dp.alias_title("", w_slug, cid), "workspace_path": f"/home/dev/agentic_workspace/projects/{w_slug}", "is_running": False, "is_pinned": False, "step_count": int(ws_row.get("steps") or 120), "relative_age": f"{max(1, len(projects_out) // 2)}d ago", "last_updated_ts": ts_val, "rollover_posture": "FRESH", "capture_count": 0, "upload_batches": [], "artifacts": []}]}
        _sanitize_project_cockpit(proj, dp, w_slug, p_disp)
        projects_out.append(proj)
    return projects_out
def build_depersonalized_workspace_tree(dp: ShowcaseDepersonalizer, bundle_90d: dict[str, Any]) -> dict[str, Any]:
    wt = copy.deepcopy(build_workspace_tree_payload())
    q = wt.get("queue") or {}
    q["tickets"] = [_scrub_handoff_record(dict(tk), dp, "", idx_t) for idx_t, tk in enumerate((q.get("tickets") or [])[:25])]
    q["staged_count"] = sum(1 for t in q["tickets"] if t.get("status") == "STAGED")
    projects_out = _build_showcase_projects(wt.get("projects") or [], bundle_90d.get("all_workspaces") or [], dp)
    for p in projects_out:
        for s in p.get("sessions") or []:
            s["rollover_posture"], s["upload_batches"], s["artifacts"], s["short_id"] = str(s.get("rollover_posture") or "FRESH"), [], [], str(s.get("conversation_id") or "")[:8]
            if p["project_name"] == "AGY Nexus MCP" and (s.get("is_running") or __version__ in s.get("title", "")): s["capture_count"] = max(4, int(s.get("capture_count") or 4))
        p["capture_count"] = max(int(p.get("capture_count") or 0), sum(int(s.get("capture_count") or 0) for s in (p.get("sessions") or [])))
    projects_out.sort(key=lambda p: (-(float(p.get("last_updated_ts") or 0.0)), p["project_name"].lower()))
    sel_sess = next((p["sessions"][0]["conversation_id"] for p in projects_out if p["project_name"] == "AGY Nexus MCP" and p.get("sessions")), "") or (projects_out[0]["sessions"][0]["conversation_id"] if projects_out and projects_out[0].get("sessions") else "")
    ch_ver = (bundle_90d.get("code_health") or {}).get("version") or {"installed": __version__, "remote": f"v{__version__}", "status": "up_to_date", "status_label": f"Up to Date (v{__version__})"}
    return {"ok": True, "version": __version__, "version_info": ch_ver, "queue": q, "projects": projects_out, "selected_session": sel_sess}
def _build_showcase_session_tree_ascii(dp: ShowcaseDepersonalizer) -> str:
    raw_tree, picked = build_project_session_tree(active_only=False, limit=60, bg_dir=AGY_BG_DIR), []
    for pg in raw_tree.get("projects") or []:
        dep = _depersonalize_project_group(pg, dp)
        dep["sessions"], dep["staged_handoffs"], dep["project_index"] = dep["sessions"][:3], dep["staged_handoffs"][:2], len(picked) + 1
        picked.append(dep)
        if len(picked) >= 3: break
    bk = depersonalize_stats_bundle({"backup_321": raw_tree.get("backup_321") or {}}, dp)["backup_321"]
    return render_ascii_session_tree(picked, {"active_slots": 3, "pinned_calls": 24, "auto_resolved_calls": 11, "ttl_remaining_min": 119.5}, bk)
def _sanitize_demo_calibrator(raw_cal: Any, billing: Any, kpis: Any) -> dict[str, Any]:
    """Return zero-leak usage_calibrator payload with scrubbed rate metrics and clean quota projection."""
    pick, cal = (lambda *vals: next((v for v in vals if v is not None), 0)), (raw_cal if isinstance(raw_cal, dict) else {})
    rc = cal.get("standard_rate_comparison") if isinstance(cal.get("standard_rate_comparison"), dict) else {}
    fa = cal.get("fleet_session_averages") if isinstance(cal.get("fleet_session_averages"), dict) else {}
    bc, kp = (billing if isinstance(billing, dict) else {}), (kpis if isinstance(kpis, dict) else {})
    promo = round(max(0.0, float(pick(bc.get("promo_usd"), bc.get("historical_usd"), rc.get("promo_usd"), kp.get("window_cost_usd")))), 2)
    std = round(max(0.0, float(pick(bc.get("standard_usd"), bc.get("forecast_usd"), rc.get("standard_usd"), kp.get("forecast_cost_usd"), promo))), 2)
    tot_tok, delta = max(0, int(pick(rc.get("total_tokens"), fa.get("total_tokens"), kp.get("window_tokens")))), round(std - promo, 2)
    sess, steps = max(0, int(pick(fa.get("sessions_count"), kp.get("total_conversations")))), max(0, int(pick(fa.get("total_steps"), kp.get("window_steps"), kp.get("period_steps"))))
    avg_steps, avg_tok = round(float(pick(fa.get("avg_steps"), (steps / sess if sess > 0 else 0.0))), 1), round(float(pick(fa.get("avg_tokens"), (tot_tok / sess if sess > 0 else 0.0))), 1)
    return {"schema_version": 1, "standard_rate_comparison": {"promo_usd": promo, "standard_usd": std, "standard_delta_usd": delta, "standard_delta_pct": round((delta / promo) * 100.0, 1) if promo > 0 else 0.0, "tokens_per_standard_dollar": round(tot_tok / std, 1) if std > 0 else 0.0, "total_tokens": tot_tok}, "fleet_session_averages": {"sessions_count": sess, "total_steps": steps, "total_tokens": tot_tok, "avg_steps": avg_steps, "avg_tokens": avg_tok, "avg_touched_files": round(max(0.0, float(fa.get("avg_touched_files") or 0.0)), 1), "avg_diff_lines": round(max(0.0, float(fa.get("avg_diff_lines") or 0.0)), 1)}, "quota_projection": {"calibration_status": "UNINITIALIZED", "windows": {}, "samples_total": 0}, "alerts": [], "alert_count": 0, "relay_notices": {"ok": True, "emitted_count": 0}}
def _sanitize_demo_api_budget(raw_gb: Any) -> dict[str, Any]:
    """Return zero-leak gemini_api_budget keeping only state, configured, and 5h/7d budget window metrics."""
    gb = raw_gb if isinstance(raw_gb, dict) else {}
    wins = gb.get("windows") if isinstance(gb.get("windows"), dict) else {}
    clean_wins = {wk: {"limit_usd": round(float(w.get("limit_usd") or 0.0), 2), "spent_usd": round(float(w.get("spent_usd") or 0.0), 2), "headroom_usd": round(float(w.get("headroom_usd") or 0.0), 2), "headroom_ok": bool(w.get("headroom_ok")), "elapsed_pct": round(float(w.get("elapsed_pct") or 0.0), 1), "clock_mode": w["clock_mode"] if w.get("clock_mode") in {"synced_google", "rolling_fallback"} else "rolling_fallback"} for wk in ("5h", "7d") if isinstance((w := wins.get(wk)), dict)}
    return {"state": st if (st := str(gb.get("state") or "")) in {"OK", "LOW HEADROOM", "Not Configured", "Active"} else ("OK" if gb.get("configured") else "Not Configured"), "configured": bool(gb.get("configured")), "windows": clean_wins}
def _sanitize_hourly_horizons(hh: Any, dp: ShowcaseDepersonalizer | None = None) -> dict[str, Any] | None:
    """Project allowlisted hourly_horizons fields, scrub strings, keep canonical models/modes, and omit next_5h_reset."""
    if not isinstance(hh, dict): return None
    _sc = (lambda s: _PROSE_TERM_RE.sub("Sync", _scrub_dyn_ws(dp.scrub_text(s), dp))) if dp is not None else (lambda s: _PROSE_TERM_RE.sub("Sync", scrub_extra_text_guards(s, ())))
    def _rnd(v: Any) -> Any: return (round(v, 2) if math.isfinite(v) else None) if isinstance(v, float) else (_sc(v) if isinstance(v, str) else ([_rnd(x) for x in v] if isinstance(v, list) else ({k: _rnd(x) for k, x in v.items()} if isinstance(v, dict) else v)))
    def _pct(v: Any) -> float | None: return round(min(100.0, max(0.0, float(v))), 2) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None
    def _arr24(v: Any) -> list[float | int]: return [(round(x, 2) if isinstance(x, float) else x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else 0.0 for x in v[:24]] + [0.0] * max(0, 24 - len(v))
    out: dict[str, Any] = {k: _rnd(hh[k]) for k in ("hours", "is_live", "has_last_7d", "has_last_5h", "now_hour", "has_6h_interpolated", "interpolated_6h_share_pct", "active_days_count", "active_days_by_hour") if k in hh}
    if "has_automated" in hh: out["has_automated"] = bool(hh["has_automated"])
    if "automated_pct" in hh: out["automated_pct"] = _pct(hh["automated_pct"])
    if isinstance(t := hh.get("totals"), dict): out["totals"] = {tk: {sk: _rnd(tv[sk]) for sk in ("span_avg", "last_7d_avg", "last_5h", "p25", "p75") if sk in tv} for tk in ("tokens", "steps") if isinstance((tv := t.get(tk)), dict)}
    if isinstance(bm := hh.get("by_model"), dict): canon = frozenset(get_canonical_model_keys()); out["by_model"] = {mk: {bk: _rnd(mv[bk]) for bk in ("label", "tokens_span_avg", "steps_span_avg") if bk in mv} for mk, mv in bm.items() if mk in canon and isinstance(mv, dict)}
    if isinstance(bmd := hh.get("by_mode"), dict):
        out["by_mode"] = {mk: {**({"label": lbl} if "label" in mv else {}), **{ak: _arr24(mv[ak]) for ak in ("tokens_span_avg", "steps_span_avg") if isinstance(mv.get(ak), list)}} for mk, lbl in (("manual", "Manual / Interactive"), ("automated", "Automated")) if isinstance((mv := bmd.get(mk)), dict)}
    if isinstance(dps := hh.get("dayparts"), list): out["dayparts"] = [{**{dk: (_pct(d[dk]) if dk == "automated_pct" else _rnd(d[dk])) for dk in ("id", "label", "range", "hours", "tokens_span_avg", "steps_span_avg", "tok_per_step", "tokens_7d_avg", "steps_7d_avg", "tokens_7d_delta_pct", "steps_7d_delta_pct", "tokens_5h", "steps_5h", "automated_tokens_span_avg", "manual_tokens_span_avg", "automated_steps_span_avg", "automated_pct") if dk in d}, "is_reset": False} for d in dps if isinstance(d, dict)]
    out.pop("next_5h_reset", None)  # Never leak live UTC reset_epoch or reset_time into showcase snapshot.
    return out
_SNAP_KEYS = ("period", "kpis", "quota_and_pools", "gemini_api_budget", "model_usage_vs_target", "model_rate_card", "subagent_role_breakdown", "subagent_list", "all_workspaces", "top_workspaces", "workspace_series", "velocity_series", "model_series", "subagent_series", "project_hierarchy", "heatmap_series", "wire_telemetry", "hourly_whiskers", "hourly_horizons", "billing_comparison", "tier_billing", "home_billing", "usage_calibrator", "model_drift_status", "rework_summary", "error_summary", "run_advisor", "api_digest", "speed_first_pass", "difficulty_workload", "daily_cost_by_pool", "doorway_cidr_radar")
def _trim_bundle_for_snapshot(b: dict[str, Any], ascii_tree_str: str, dp: ShowcaseDepersonalizer | None = None) -> dict[str, Any]:
    from build_github_showcase import sanitize_demo_quota_and_pools; out = {k: b.get(k) for k in _SNAP_KEYS}
    if out.get("tier_billing") is None and isinstance(out.get("billing_comparison"), dict): out["tier_billing"] = out["billing_comparison"]
    out["quota_and_pools"], out["usage_calibrator"], out["gemini_api_budget"], out["hourly_horizons"] = sanitize_demo_quota_and_pools(out.get("quota_and_pools"), out.get("model_usage_vs_target")), _sanitize_demo_calibrator(out.get("usage_calibrator"), out.get("billing_comparison"), out.get("kpis")), _sanitize_demo_api_budget(out.get("gemini_api_budget")), _sanitize_hourly_horizons(out.get("hourly_horizons"), dp)
    if isinstance((sfp := out.get("speed_first_pass")), dict) and isinstance((runs := sfp.get("scatter_runs")), list) and isinstance((cols := sfp.get("scatter_cols")), list) and "mn" in cols:
        mn_i = cols.index("mn"); keep = set([i for i, r in enumerate(runs) if isinstance(r, list) and len(r) > mn_i and not r[mn_i]][:3500] + [i for i, r in enumerate(runs) if isinstance(r, list) and len(r) > mn_i and r[mn_i]][:1500])
        if len(keep) < len(runs): out["speed_first_pass"] = {**sfp, "scatter_runs": [r for i, r in enumerate(runs) if i in keep], "scatter_cap": min(int(sfp.get("scatter_cap") or 10000), len(keep))}
    if isinstance((wt := out.get("wire_telemetry")), dict) and isinstance((wc := wt.get("window_calls")), list) and len(wc) > 900: step = max(1, len(wc) // 900); out["wire_telemetry"] = {**wt, "window_calls": (twc := wc[::step][:900]), "recent_calls": [], "plotted_calls_count": len(twc), "truncated": True}
    out.update({"server": b.get("server", "agy-nexus-mcp"), "version": __version__, "routing_telemetry": {"active_slots": 3, "pinned_calls": 24, "auto_resolved_calls": 11}, "project_session_tree": {"ascii_tree": ascii_tree_str}, "backup_321": {k: v for k, v in (b.get("backup_321") or {}).items() if k in ("ok", "short_sha", "shas_match", "age", "bundle_size_kb", "status_label")}})
    return out
def _collect_shared_dates(bundles: dict[str, dict[str, Any]]) -> dict[tuple[str, ...], str]:
    seen: dict[tuple[str, ...], str] = {}
    for b in bundles.values():
        for sec in ("velocity_series", "model_series", "subagent_series", "project_hierarchy", "difficulty_workload", "workspace_series"):
            if isinstance((d := (b.get(sec) or {}).get("dates")), list) and len(d) >= 10 and (t := tuple(str(x) for x in d)) not in seen: seen[t] = f"_D{len(seen)}"
    return seen
def _to_compact_js(val: Any, date_vars: dict[tuple[str, ...], str]) -> str:
    if isinstance(val, dict): return "{" + ",".join(f"{json.dumps(str(k))}:{_to_compact_js(v, date_vars)}" for k, v in val.items()) + "}"
    if isinstance(val, list):
        if len(val) >= 10 and all(isinstance(x, str) for x in val) and (t := tuple(val)) in date_vars: return f"{date_vars[t]}.slice()"
        if len(val) >= 40 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in val):
            pairs = [f"{i},{x}" for i, x in enumerate(val) if x]
            if len(pairs) * 2 + 4 < len(val): return f"_z({len(val)},[{','.join(pairs)}])"
        return "[" + ",".join(_to_compact_js(x, date_vars) for x in val) + "]"
    return json.dumps(val, separators=(",", ":"), ensure_ascii=False)
def _update_readme_blocks(tree_ascii: str, def_ascii: str, qck_ascii: str, rich_ascii: str) -> bool:
    txt, blocks = (readme_p := REPO_ROOT / "README.md").read_text(encoding="utf-8"), [tree_ascii, def_ascii, qck_ascii, rich_ascii]
    all_m = list(re.compile(r"```text\n([\s\S]*?)```").finditer(txt))
    matches = sc if len(sc := [m for m in all_m if "═══" in m.group(0)]) >= 4 else all_m
    if len(matches) < 4: return False
    parts, pos = [], 0
    for idx in range(4): m = matches[idx]; parts.extend([txt[pos : m.start()], f"```text\n{blocks[idx]}\n```"]); pos = m.end()
    parts.append(txt[pos:]); readme_p.write_text("".join(parts), encoding="utf-8"); return True
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Export depersonalized telemetry showcase snapshot.")
    parser.add_argument("--skip-readme", action="store_true", help="Write web/demo_snapshot.js without updating README.md.")
    args = parser.parse_args(argv if argv is not None else (sys.argv[1:] if __name__ == "__main__" else []))
    dp, dirs = ShowcaseDepersonalizer(), {"data_dir": AGY_DATA_DIR, "brain_dir": AGY_BRAIN_DIR, "db_file": AGY_DB_FILE, "config_dir": AGY_CONFIG_DIR, "bg_dir": AGY_BG_DIR}; b_kw = {**dirs, **({"anchor_date": _anc} if (_anc := resolve_showcase_anchor_date()) else {})}
    raw_90 = build_nexus_stats_bundle(**b_kw, period="last_90d", style="default")
    collect_short_id_map(raw_90, dp, brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, data_dir=AGY_DATA_DIR)
    dep_90, tree_ascii = depersonalize_stats_bundle(raw_90, dp), _build_showcase_session_tree_ascii(dp)
    def_ascii, qck_ascii, rich_ascii = render_ascii_default(dep_90), render_ascii_quick(dep_90), render_ascii_rich(dep_90)
    for ln in qck_ascii.splitlines(): assert len(ln) <= 40, f"quick line >40 chars ({len(ln)}): {ln}"
    export_specs = (("current_month", "month", "to_date", 0), ("last_month", "month", "to_date", -1), ("qtd", "quarter", "to_date", 0), ("ytd", "year", "to_date", 0), ("last_30d", "month", "rolling", 0), ("last_90d", "quarter", "rolling", 0), ("last_year", "year", "rolling", 0))
    bundles = {pk: _trim_bundle_for_snapshot(depersonalize_stats_bundle(raw_90 if pk == "last_90d" else build_nexus_stats_bundle(**b_kw, timeframe=tf, horizon_mode=hm, offset=off, style="default"), dp), tree_ascii, dp) for pk, tf, hm, off in export_specs}
    date_vars, ws_tree = _collect_shared_dates(bundles), build_depersonalized_workspace_tree(dp, dep_90)
    from build_github_showcase import build_demo_sessions; demo_sessions, git_fixtures, _jd = build_demo_sessions(dp, ws_tree, bundles), build_demo_git_fixtures(dp, ws_tree, bundles), lambda v: json.dumps(v, separators=(",", ":"), ensure_ascii=False)
    snap_lines = [f"// Auto-generated depersonalized live showcase snapshot (v{__version__})", "(() => {", "  const _z = (n, p) => { const a = new Array(n).fill(0); for (let i = 0; i < p.length; i += 2) a[p[i]] = p[i + 1]; return a; };", *[f"  const {var_n} = {_jd(list(dt_tup))};" for dt_tup, var_n in date_vars.items()], '  window.DEMO_SNAPSHOT = {', f'    version: "{__version__}",', *[f"    {k}: {_jd(v)}," for k, v in (("code_health", dep_90["code_health"]), ("workspace_tree", ws_tree), ("demo_sessions", demo_sessions), ("relay_room", build_demo_relay_snapshot(__version__)), ("demo_notices", build_demo_notices(__version__)), ("git_fixtures", git_fixtures))], '    bundles: {', *[f'      "{pk}": {_to_compact_js(bundles[pk], date_vars)},' for pk, _, _, _ in export_specs], "    }, }; })();", ""]
    snap_text = "\n".join(snap_lines)
    assert_no_export_leaks(snap_text, dp, collect_real_cids(AGY_BRAIN_DIR, AGY_DATA_DIR, AGY_DB_FILE), set(_WS_HASH_ALIASES) | set(_SCRUB_TOKEN_REPLACEMENTS))
    (snap_path := REPO_ROOT / "web" / "demo_snapshot.js").write_text(snap_text, encoding="utf-8")
    readme_msg = "(README.md skipped via --skip-readme)" if args.skip_readme else ("and updated README.md (4 ASCII blocks)" if _update_readme_blocks(tree_ascii, def_ascii, qck_ascii, rich_ascii) else "(README.md has <4 ASCII blocks; skipped)")
    print(f"Wrote {snap_path.name} ({len(snap_lines)}L, {snap_path.stat().st_size} B) {readme_msg}.")
if __name__ == "__main__": main()
