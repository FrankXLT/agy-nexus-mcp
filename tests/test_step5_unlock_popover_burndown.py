#!/usr/bin/env python3
"""tests/test_step5_unlock_popover_burndown.py — Step 5 Auth, Cache, Asset Tag, Burndown & Node VM Suite."""
from __future__ import annotations

import asyncio, hashlib, json, re, shutil, subprocess, sys
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import agy_nexus.code_health as code_health
import agy_nexus.config as cfg
import agy_nexus.quota_burndown as qb
import agy_nexus.web_routes as web_routes

_NODE_DOM_PREAMBLE = """
const fs = require("fs"), vm = require("vm");
function makeStorage() {
  const m = new Map();
  return {
    get length() { return m.size; },
    key: (i) => Array.from(m.keys())[i] ?? null,
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(String(k), String(v)),
    removeItem: (k) => m.delete(String(k)),
  };
}
function makeClassList(init = []) {
  const s = new Set(init);
  return {
    add: (...c) => c.forEach((x) => s.add(x)),
    remove: (...c) => c.forEach((x) => s.delete(x)),
    contains: (c) => s.has(c),
    toggle: (c, f) => (f === undefined ? (s.has(c) ? (s.delete(c), false) : (s.add(c), true)) : (f ? (s.add(c), true) : (s.delete(c), false))),
  };
}
function makeEl(id, extra = {}) {
  const attrs = {}, listeners = {};
  return Object.assign({
    id, value: "", textContent: "", innerHTML: "", disabled: false, dataset: {}, focused: false,
    style: { removeProperty() {} }, classList: makeClassList(extra.initCls || []),
    contains: () => false, focus() { this.focused = true; },
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return k in attrs ? attrs[k] : null; },
    removeAttribute(k) { delete attrs[k]; },
    addEventListener(t, fn) { (listeners[t] ||= []).push(fn); },
    fire(t, ev) { (listeners[t] || []).forEach((fn) => fn(ev)); },
  }, extra);
}
"""


def _make_disposable_passphrase(
    monkeypatch: pytest.MonkeyPatch,
    raw_pass: str = "disposable test key alpha",
    allowed_ips: str = "127.0.0.1",
) -> str:
    digest = hashlib.sha256(raw_pass.encode("utf-8")).hexdigest()
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD_HASH", digest)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD", raising=False)
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", allowed_ips)
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    return raw_pass


def _run_web_req(
    path: str, *, method: str = "GET", headers: list[tuple[bytes, bytes]] | None = None,
    body: bytes = b"", raw_qs: str = "", web_dir: Path = WEB_DIR,
    client: tuple[str, int] = ("127.0.0.1", 50000),
) -> tuple[bool, int, dict[str, str], bytes]:
    scope = {"type": "http", "method": method, "path": path, "headers": headers or [], "client": client}
    sent_chunks: list[dict[str, Any]] = []
    body_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal body_sent
        if body_sent:
            return {"type": "http.disconnect"}
        body_sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg: dict[str, Any]) -> None:
        sent_chunks.append(msg)

    handled = asyncio.run(
        web_routes.handle_web_request(scope, receive, send, web_dir, path.rstrip("/"), method, headers or [], raw_qs=raw_qs)
    )
    if not sent_chunks:
        return handled, 0, {}, b""
    start = next(m for m in sent_chunks if m["type"] == "http.response.start")
    resp_hdrs = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}
    resp_body = b"".join(m.get("body", b"") for m in sent_chunks if m["type"] == "http.response.body")
    return handled, int(start["status"]), resp_hdrs, resp_body


def _run_node_cjs(tmp_path: Path, filename: str, script_body: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for Step 5 frontend VM tests"
    runner = tmp_path / filename
    runner.write_text(_NODE_DOM_PREAMBLE + script_body, encoding="utf-8")
    proc = subprocess.run([node_bin, str(runner)], capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"Node harness {filename} failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


# --- 1. Auth Verify, Unlock & POST 303 Redirects ---


def test_auth_verify_unlock_and_post_redirects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify /web/api/auth/verify, /web/api/unlock IP-gated recovery, bounds/headers, and POST /web 303 redirects."""
    monkeypatch.setattr(cfg, "AGY_BG_DIR", tmp_path)
    good_pass = _make_disposable_passphrase(monkeypatch, "cobalt nebula verify nine")
    wrong_pass = "wrong passphrase sentinel"
    unapproved_ip = ("203.0.113.9", 50000)

    for endpoint in ("/web/api/auth/verify", "/web/api/unlock"):
        handled, st, hdrs, body = _run_web_req(endpoint, method="POST", headers=[(b"x-nexus-passphrase", good_pass.encode("utf-8"))])
        assert handled and st == 200 and "no-store" in hdrs.get("cache-control", "") and "set-cookie" in hdrs
        ok_data = json.loads(body)
        assert ok_data["ok"] is True and ok_data["unlocked"] is True and ok_data["authenticated"] is True
        assert ok_data["auth_method"] == "recovery_password" and "session_expires_at" in ok_data
        assert good_pass.encode("utf-8") not in body

        for body_key in ("password", "passphrase"):
            _, st_body, hdrs_body, body_ok = _run_web_req(endpoint, method="POST", body=json.dumps({body_key: good_pass}).encode("utf-8"))
            assert st_body == 200 and "no-store" in hdrs_body.get("cache-control", "") and "set-cookie" in hdrs_body
            body_data = json.loads(body_ok)
            assert body_data["ok"] is True and body_data["unlocked"] is True and good_pass.encode("utf-8") not in body_ok

        _, st_bad, hdrs_bad, body_bad = _run_web_req(endpoint, method="POST", body=json.dumps({"password": wrong_pass}).encode("utf-8"))
        assert st_bad == 401 and "no-store" in hdrs_bad.get("cache-control", "")
        assert json.loads(body_bad)["unlocked"] is False and wrong_pass.encode("utf-8") not in body_bad

        _, st_json, hdrs_json, body_json = _run_web_req(endpoint, method="POST", body=b"{bad-json")
        assert st_json == 400 and "no-store" in hdrs_json.get("cache-control", "") and json.loads(body_json)["ok"] is False

        _, st_big, hdrs_big, _ = _run_web_req(endpoint, method="POST", body=b'{"passphrase":"' + (b"a" * 4100) + b'"}')
        assert st_big == 413 and "no-store" in hdrs_big.get("cache-control", "")

        _, st_ip, hdrs_ip, body_ip = _run_web_req(
            endpoint, method="POST", body=json.dumps({"password": good_pass}).encode("utf-8"), client=unapproved_ip,
        )
        assert st_ip == 403 and "no-store" in hdrs_ip.get("cache-control", "")
        ip_data = json.loads(body_ip)
        assert ip_data["ok"] is False and ip_data["unlocked"] is False and ip_data["code"] == "RECOVERY_IP_NOT_ALLOWED"

    _, st_stats_ip, hdrs_stats_ip, body_stats_ip = _run_web_req(
        "/web/api/stats", headers=[(b"x-nexus-passphrase", good_pass.encode("utf-8"))], client=unapproved_ip,
    )
    assert st_stats_ip == 403 and "no-store" in hdrs_stats_ip.get("cache-control", "")
    assert json.loads(body_stats_ip)["code"] == "RECOVERY_IP_NOT_ALLOWED"

    for html_post in ("/web", "/web/index.html", "/web/v9", "/web/v9/index.html"):
        handled, st, hdrs, body = _run_web_req(html_post, method="POST", body=b"pass=ignore")
        assert handled and st == 303 and hdrs.get("location") == html_post and "no-store" in hdrs.get("cache-control", "") and body == b""


# --- 2. code_health TTL & /web/api/stats 20s Server Cache ---


def test_code_health_ttl_and_web_stats_cache_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify code_health._CACHE_TTL == 60.0 and 20s /web/api/stats cache hit, refresh, clear, and DATA_DIR isolation."""
    assert code_health._CACHE_TTL == 60.0 and web_routes._STATS_CACHE_TTL == 20.0
    good_pass = _make_disposable_passphrase(monkeypatch, "cache probe phrase seven")
    data_a, data_b, bg_dir, brain_dir, cfg_dir = (tmp_path / n for n in ("data_a", "data_b", "bg", "brain", "cfg"))
    for d in (data_a, data_b, bg_dir, brain_dir, cfg_dir):
        d.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "summaries.db"
    db_file.write_bytes(b"")

    for attr, val in (("AGY_DATA_DIR", data_a), ("AGY_BG_DIR", bg_dir), ("AGY_BRAIN_DIR", brain_dir), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_DB_FILE", db_file)):
        monkeypatch.setattr(web_routes, attr, val)

    calls: list[Path] = []
    monkeypatch.setattr(web_routes, "build_nexus_stats_bundle", lambda **kw: (calls.append(Path(kw["data_dir"])), {"tag": Path(kw["data_dir"]).name, "n": len(calls)})[1])
    web_routes.clear_web_stats_cache()

    auth_hdr = [(b"x-nexus-passphrase", good_pass.encode("utf-8"))]
    assert json.loads(_run_web_req("/web/api/stats", headers=auth_hdr)[3])["n"] == 1
    assert json.loads(_run_web_req("/web/api/stats", headers=auth_hdr)[3])["n"] == 1 and len(calls) == 1
    assert json.loads(_run_web_req("/web/api/stats", headers=auth_hdr, raw_qs="refresh=1")[3])["n"] == 2 and len(calls) == 2

    monkeypatch.setattr(web_routes, "AGY_DATA_DIR", data_b)
    b_resp = json.loads(_run_web_req("/web/api/stats", headers=auth_hdr)[3])
    assert b_resp["tag"] == "data_b" and b_resp["n"] == 3 and len(calls) == 3

    monkeypatch.setattr(web_routes, "AGY_DATA_DIR", data_a)
    a_cached = json.loads(_run_web_req("/web/api/stats", headers=auth_hdr)[3])
    assert a_cached["tag"] == "data_a" and len(calls) == 3

    web_routes.clear_web_stats_cache()
    assert json.loads(_run_web_req("/web/api/stats", headers=auth_hdr)[3])["n"] == 4 and len(calls) == 4


# --- 3. Dynamic Startup Asset Tag & Zero Disk Mutation ---


def test_dynamic_asset_tag_without_disk_mutation() -> None:
    """Verify /web, /web/v9, and /web/sw.js inject dynamic startup asset tag without mutating files on disk."""
    sw_path, v9_html_path = WEB_DIR / "sw.js", V9_DIR / "index.html"
    sw_before, html_before = sw_path.read_bytes(), v9_html_path.read_bytes()
    expected_tag = web_routes._WEB_ASSET_TAG
    assert expected_tag.startswith("5.2.0-") and len(expected_tag) == len("5.2.0-") + 10

    for html_route in ("/web", "/web/v9"):
        handled, st, hdrs, body = _run_web_req(html_route)
        text = body.decode("utf-8")
        assert handled and st == 200 and "no-store" in hdrs.get("cache-control", "")
        assert f'<meta name="agy-asset-tag" content="{expected_tag}" />' in text and f"?v={expected_tag}" in text

    handled_sw, st_sw, hdrs_sw, body_sw = _run_web_req("/web/sw.js")
    sw_served = body_sw.decode("utf-8")
    assert handled_sw and st_sw == 200 and "no-store" in hdrs_sw.get("cache-control", "")
    assert f'CACHE_NAME = "agy-nexus-v{expected_tag}"' in sw_served and f"?v={expected_tag}" in sw_served
    assert sw_path.read_bytes() == sw_before and v9_html_path.read_bytes() == html_before
    assert 'CACHE_NAME = "agy-nexus-v5.2.0"' in sw_before.decode("utf-8") and 'name="agy-asset-tag"' not in html_before.decode("utf-8")


# --- 4. quota_burndown Logic & Calibrator Merge ---


def test_quota_burndown_ring_cycles_palettes_and_calibrator() -> None:
    """Verify 72-pt ring cap, unchanged-poll prev preservation, reset clearing, Cool/Warm palettes, and calibrator merge."""
    assert qb.MAX_HISTORY_POINTS == 72

    def _snap(ts_iso: str, g5_rem: float, g5_rt: str, cw_rem: float = 92.0) -> dict[str, Any]:
        return {
            "ls_alive": True, "captured_at": ts_iso,
            "pools": {
                "google": {"bucket_5h": {"remaining_pct": g5_rem, "reset_time": g5_rt, "elapsed_pct": 10.0},
                           "bucket_weekly": {"remaining_pct": 88.0, "reset_time": "2026-12-05T00:00:00Z", "elapsed_pct": 15.0}},
                "claude": {"bucket_5h": {"remaining_pct": 95.0, "reset_time": g5_rt, "elapsed_pct": 10.0},
                           "bucket_weekly": {"remaining_pct": cw_rem, "reset_time": "2026-12-05T00:00:00Z", "elapsed_pct": 20.0}},
            },
        }

    rt1 = "2026-11-28T23:00:00Z"
    s1 = qb.update_snapshot_burndown(_snap("2026-11-28T18:05:00Z", 85.0, rt1), None)
    s2 = qb.update_snapshot_burndown(_snap("2026-11-28T18:10:00Z", 80.0, rt1), s1)
    assert s2["burndown"]["series"]["google_5h"]["previous_remaining_pct"] == 85.0
    assert s2["pools"]["google"]["bucket_5h"]["previous_remaining_pct"] == 85.0

    # Unchanged poll preserves prior distinct previous_remaining_pct (85.0).
    s3 = qb.update_snapshot_burndown(_snap("2026-11-28T18:16:00Z", 80.0, rt1), s2)
    assert s3["burndown"]["series"]["google_5h"]["previous_remaining_pct"] == 85.0

    cur = s3
    for i in range(80):
        hh, mm = 18 + (i // 12), (i % 12) * 5
        cur = qb.update_snapshot_burndown(_snap(f"2026-11-{28 + (hh // 24):02d}T{hh % 24:02d}:{mm:02d}:00Z", round(max(1.0, 79.0 - i * 0.8), 2), rt1), cur)
    assert len(cur["burndown"]["series"]["google_5h"]["points"]) == 72 and cur["burndown"]["series"]["google_5h"]["sample_count"] == 72

    jumped = qb.update_snapshot_burndown(_snap("2026-11-28T20:00:00Z", 99.0, rt1), cur)
    assert jumped["burndown"]["series"]["google_5h"]["sample_count"] == 1 and jumped["burndown"]["series"]["google_5h"]["previous_remaining_pct"] is None

    shifted = qb.update_snapshot_burndown(_snap("2026-11-28T20:05:00Z", 99.0, "2026-11-29T04:00:00Z"), s2)
    assert shifted["burndown"]["series"]["google_5h"]["sample_count"] == 1 and shifted["burndown"]["series"]["google_5h"]["previous_remaining_pct"] is None

    calibrator = {"windows": {
        "google_5h": {"points": [{"ts": "2026-11-28T19:00:00Z", "remaining_pct": 100.0, "reset_time": "2026-11-29T04:00:00Z"},
                                 {"ts": "2026-11-28T19:30:00Z", "remaining_pct": 94.0, "reset_time": "2026-11-29T04:00:00Z"}]},
        "partner_weekly": {"points": [{"ts": "2026-11-28T12:00:00Z", "remaining_pct": 96.0, "reset_time": "2026-12-05T00:00:00Z"}]},
    }}
    payload = qb.build_burndown_payload(shifted, calibrator)
    assert payload["palette_contract"] == {"google": ["cobalt", "amethyst", "cerulean", "viridian"], "claude": ["vermilion", "gold", "crimson"]}
    g5_out = next(x for x in payload["windows"]["5h"] if x["id"] == "google_5h")
    c7_out = next(x for x in payload["windows"]["7d"] if x["id"] == "claude_7d")
    assert g5_out["hue_key"] == "cobalt" and g5_out["sample_count"] >= 2 and g5_out["convergence_target"] == [100.0, 0.0]
    assert c7_out["hue_key"] == "vermilion" and c7_out["sample_count"] >= 2 and c7_out["previous_remaining_pct"] == 96.0


# --- 5. Node VM Frontend Suite & HTML/CSS Parity ---


def test_node_vm_v9_auth_boot(tmp_path: Path) -> None:
    """Verify v9_auth_boot.js v4.9.3 contract: legacy purge, password_allowed gate, JSON verify, 403 IP deny, and warm cache."""
    assert "window.V9AuthBoot?.clearWarmStats?.()" in (V9_DIR / "v9_app.js").read_text(encoding="utf-8")
    script = f"""
const code = fs.readFileSync({json.dumps(str(V9_DIR / "v9_auth_boot.js"))}, "utf8");
const els = {{
  v9UnlockForm: makeEl("v9UnlockForm", {{ requestSubmit() {{}} }}),
  v9PasswordUnlockRow: makeEl("v9PasswordUnlockRow"),
  v9RecoveryUnavailableNote: makeEl("v9RecoveryUnavailableNote", {{ initCls: ["hidden"] }}),
  v9PassInput: makeEl("v9PassInput"),
  v9UnlockBtn: makeEl("v9UnlockBtn"),
  v9AuthStatus: makeEl("v9AuthStatus"),
}};
const ls = makeStorage(), ss = makeStorage(), fetchCalls = [], earlyState = {{}};
ls.setItem("nexus_passphrase", "legacy-secret");
ss.setItem("nexus_passphrase", "legacy-secret");
let resolveFetch;
const ctx = {{ URLSearchParams, WeakSet, Object, Array, Number, String, Boolean, JSON, Math, Date, Error, encodeURIComponent,
  localStorage: ls, sessionStorage: ss, document: {{ getElementById: (id) => els[id] || null }},
  location: {{ pathname: "/web/v9" }},
  __AGY_BOOT_AUTH: {{ unlocked: false, password_allowed: false, has_passkeys: false }},
  fetch(url, opts) {{ fetchCalls.push({{ url, opts }}); return new Promise((r) => {{ resolveFetch = r; }}); }},
}};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = {{ onEarlyUnlock(data) {{ earlyState.data = data; earlyState.ls = ls.getItem("nexus_passphrase"); earlyState.ss = ss.getItem("nexus_passphrase"); earlyState.earlyAuth = ctx.__V9_EARLY_AUTH; }} }};
vm.runInNewContext(code, ctx);
(async () => {{
  const legacyClearedOnInit = ls.getItem("nexus_passphrase") === null && ss.getItem("nexus_passphrase") === null;
  els.v9PassInput.value = "blocked-when-disallowed";
  const blockedOk = await ctx.V9AuthBoot.handleUnlockSubmit({{ preventDefault() {{}} }});
  const blockedFetchCount = fetchCalls.length, blockedMsg = els.v9AuthStatus.textContent;
  ctx.__AGY_BOOT_AUTH.password_allowed = true;
  els.v9PassInput.value = "";
  let preventedEmpty = false;
  await ctx.V9AuthBoot.handleUnlockSubmit({{ preventDefault() {{ preventedEmpty = true; }} }});
  const emptyInvalid = els.v9PassInput.getAttribute("aria-invalid"), emptyMsg = els.v9AuthStatus.textContent;
  els.v9PassInput.value = "test-phrase-v9";
  const p403 = ctx.V9AuthBoot.handleUnlockSubmit({{ preventDefault() {{}} }});
  resolveFetch({{ ok: false, status: 403, json: async () => ({{ ok: false, unlocked: false, code: "RECOVERY_IP_NOT_ALLOWED", error: "IP denied" }}) }});
  const deniedOk = await p403, deniedMsg = els.v9AuthStatus.textContent, deniedInvalid = els.v9PassInput.getAttribute("aria-invalid");
  let syncPrev = false;
  const p = ctx.V9AuthBoot.handleUnlockSubmit({{ preventDefault() {{ syncPrev = true; }} }});
  const prevBeforeFetch = syncPrev;
  resolveFetch({{ ok: true, status: 200, json: async () => ({{ ok: true, unlocked: true, authenticated: true, auth_method: "recovery_password" }}) }});
  const ok = await p;
  const k = ctx.V9AuthBoot.buildStatsKey({{ timeframe: "month", horizon_mode: "to_date", offset: 0, project_id: "p1" }});
  ss.setItem("unrelated_key", "keep");
  const wrote = ctx.V9AuthBoot.writeWarmStats(k, {{ version: "5.2.0", kpis: {{ steps: 42 }} }});
  const readSteps = ctx.V9AuthBoot.readWarmStats(k).kpis.steps;
  const cleared = ctx.V9AuthBoot.clearWarmStats();
  console.log(JSON.stringify({{
    appVersion: ctx.V9AuthBoot.APP_VERSION, cachePrefix: ctx.V9AuthBoot.CACHE_PREFIX,
    legacyClearedOnInit, blockedOk, blockedFetchCount, blockedMsg,
    preventedEmpty, emptyInvalid, emptyMsg, deniedOk, deniedMsg, deniedInvalid,
    prevBeforeFetch, ok, inputAfter: els.v9PassInput.value,
    req: fetchCalls[1], earlyState, wrote, readSteps, cleared,
    after: ctx.V9AuthBoot.readWarmStats(k), kept: ss.getItem("unrelated_key"),
  }}));
}})();
"""
    out = _run_node_cjs(tmp_path, "test_auth_boot.cjs", script)
    assert out["appVersion"] == "5.2.0" and out["cachePrefix"] == "nexus_stats_cache_v5.2.0:"
    assert out["legacyClearedOnInit"] is True
    assert out["blockedOk"] is False and out["blockedFetchCount"] == 0 and "disabled for this client IP" in out["blockedMsg"]
    assert out["preventedEmpty"] and out["emptyInvalid"] == "true" and out["emptyMsg"]
    assert out["deniedOk"] is False and out["deniedMsg"] == "IP denied" and out["deniedInvalid"] == "true"
    assert out["prevBeforeFetch"] and out["ok"] and out["inputAfter"] == ""
    assert out["req"]["url"] == "/web/api/auth/verify" and out["req"]["opts"]["credentials"] == "same-origin"
    assert out["req"]["opts"]["headers"] == {"Content-Type": "application/json"}
    assert json.loads(out["req"]["opts"]["body"]) == {"password": "test-phrase-v9"}
    assert out["earlyState"] == {
        "data": {"ok": True, "unlocked": True, "authenticated": True, "auth_method": "recovery_password"},
        "ls": None, "ss": None,
        "earlyAuth": {"unlocked": True, "sessionUnlocked": True, "authMethod": "recovery_password"},
    }
    assert out["wrote"] and out["readSteps"] == 42 and out["cleared"] == 1 and out["after"] is None and out["kept"] == "keep"


def test_node_vm_catalog_banner_popover_dismiss_and_cycle_resurface(tmp_path: Path) -> None:
    """Verify v9_catalog_banner.js badge count, per-notice dismiss, cycle resurfacing, always-visible unlocked Bell, and empty state."""
    script = f"""
const code = fs.readFileSync({json.dumps(str(V9_DIR / "v9_catalog_banner.js"))}, "utf8");
const els = {{ v9NoticeWrap: makeEl("v9NoticeWrap", {{ initCls: ["hidden"] }}), v9NoticeBtn: makeEl("v9NoticeBtn"),
  v9NoticeBadge: makeEl("v9NoticeBadge", {{ initCls: ["hidden"] }}), v9NoticePopover: makeEl("v9NoticePopover", {{ initCls: ["hidden"] }}),
  v9NoticeDismissAllBtn: makeEl("v9NoticeDismissAllBtn"), v9NoticeEmpty: makeEl("v9NoticeEmpty", {{ initCls: ["hidden"] }}),
  v9NoticeSettingsBtn: makeEl("v9NoticeSettingsBtn"), v9CatalogAlertHost: makeEl("v9CatalogAlertHost"), v9CatalogDiffDialog: makeEl("v9CatalogDiffDialog") }};
const ls = makeStorage(), tabCalls = [];
const ctx = {{ Set, Array, Object, String, Number, Boolean, JSON, Math, URLSearchParams, localStorage: ls,
  document: {{ getElementById: (id) => els[id] || null, addEventListener() {{}}, querySelector: () => null }},
  location: {{ search: "" }}, innerWidth: 1280, innerHeight: 800, addEventListener() {{}} }};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = {{ state: {{ demoMode: false, passphrase: "x" }}, Settings: {{ activateSettingsTab: (tab) => tabCalls.push(tab) }} }};
vm.runInNewContext(code, ctx);
const mk = (cyc) => ({{
  catalog_sync: {{ update_available: true, status: "update", effective_revision: 2, upstream_revision: 3, diff: {{ summary_lines: ["d"] }} }},
  unmapped_models: [{{ id: "MODEL_PLACEHOLDER_M999", steps: 2 }}],
  usage_calibrator: {{ alerts: [{{ code: "SHIFT_PARTNER", severity: "HIGH", cycle_key: cyc, title: "Shift Partner" }}] }},
}});
ctx.AgyV9.CatalogBanner.render(mk("cycle-1"));
const initBadge = els.v9NoticeBadge.textContent, initHidden = els.v9NoticeWrap.classList.contains("hidden");
els.v9CatalogAlertHost.fire("click", {{ stopPropagation() {{}}, target: {{ closest: () => ({{ dataset: {{ v9DismissKey: "SHIFT_PARTNER:cycle-1" }} }}) }} }});
const badge1 = els.v9NoticeBadge.textContent, stored1 = JSON.parse(ls.getItem("nexus_dismissed_notices_v1"));
ctx.AgyV9.CatalogBanner.render(mk("cycle-2"));
const badge2 = els.v9NoticeBadge.textContent, hasC2 = els.v9CatalogAlertHost.innerHTML.includes("SHIFT_PARTNER:cycle-2");
els.v9NoticeDismissAllBtn.fire("click", {{ stopPropagation() {{}} }});
const badgeAll = els.v9NoticeBadge.textContent, badgeHiddenAll = els.v9NoticeBadge.classList.contains("hidden");
const wrapHiddenAll = els.v9NoticeWrap.classList.contains("hidden"), emptyHiddenAll = els.v9NoticeEmpty.classList.contains("hidden");
const dismissBtnHiddenAll = els.v9NoticeDismissAllBtn.classList.contains("hidden");
els.v9NoticeBtn.fire("click", {{ stopPropagation() {{}} }});
const popOpenWhenZero = !els.v9NoticePopover.classList.contains("hidden");
els.v9NoticeSettingsBtn.fire("click", {{ stopPropagation() {{}} }});
const popClosedAfterSettings = els.v9NoticePopover.classList.contains("hidden");
ctx.AgyV9.state.passphrase = "";
ctx.AgyV9.CatalogBanner.refreshUi();
const wrapHiddenLocked = els.v9NoticeWrap.classList.contains("hidden");
console.log(JSON.stringify({{ initBadge, initHidden, badge1, stored1, badge2, hasC2,
  badgeAll, badgeHiddenAll, wrapHiddenAll, emptyHiddenAll, dismissBtnHiddenAll, popOpenWhenZero,
  popClosedAfterSettings, tabCalls, wrapHiddenLocked, hostEmpty: els.v9CatalogAlertHost.innerHTML === "",
  storedAll: JSON.parse(ls.getItem("nexus_dismissed_notices_v1")) }}));
"""
    out = _run_node_cjs(tmp_path, "test_catalog_banner.cjs", script)
    assert out["initBadge"] == "3" and out["initHidden"] is False
    assert out["badge1"] == "2" and "SHIFT_PARTNER:cycle-1" in out["stored1"]
    assert out["badge2"] == "3" and out["hasC2"] is True
    assert out["badgeAll"] == "0" and out["badgeHiddenAll"] is True and out["wrapHiddenAll"] is False
    assert out["emptyHiddenAll"] is False and out["dismissBtnHiddenAll"] is True and out["popOpenWhenZero"] is True
    assert out["popClosedAfterSettings"] is True and out["tabCalls"] == ["notifications"]
    assert out["wrapHiddenLocked"] is True and out["hostEmpty"] is True and len(out["storedAll"]) == 4


def test_node_vm_quota_cards_and_burndown_rendering(tmp_path: Path) -> None:
    """Verify v9_quota_cards.js dual carets/tether/split guide and v9_burndown.js themes, toggles & 1-sample meta."""
    script = f"""
const cardsCode = fs.readFileSync({json.dumps(str(V9_DIR / "v9_quota_cards.js"))}, "utf8");
const bdCode = fs.readFileSync({json.dumps(str(V9_DIR / "v9_burndown.js"))}, "utf8");
const mkBtn = (w) => {{
  const b = makeEl(w, {{ initCls: w === "all" ? ["is-active"] : [] }});
  b.setAttribute("data-v9-bdwin", w);
  b.click = () => b.fire("click");
  return b;
}};
let theme = "white";
const btns = [mkBtn("all"), mkBtn("5h"), mkBtn("7d")];
const els = {{ v9BurndownCard: {{ querySelectorAll: () => btns }}, v9BurndownChart: {{ innerHTML: "", clientWidth: 640, clientHeight: 220 }},
  v9BurndownLegend: {{ innerHTML: "" }}, v9BurndownSummary: {{ innerHTML: "" }}, v9BurndownMeta: {{ innerHTML: "" }} }};
const ctx = {{ Set, Array, Object, String, Number, Boolean, JSON, Math, Date, WeakSet, RegExp, Intl,
  document: {{ documentElement: {{ getAttribute: (k) => (k === "data-theme" ? theme : null) }}, getElementById: (id) => els[id] || null, querySelectorAll: () => btns }},
  innerWidth: 1024, addEventListener() {{}}, removeEventListener() {{}} }};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = ctx.V9 = {{ state: {{ burndownWindow: "all", theme: "white" }},
  escHtml: (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"),
  fmtNum: (n) => String(n), fmtUsd: (n) => `$${{Number(n || 0).toFixed(2)}}` }};
vm.runInNewContext(cardsCode, ctx); vm.runInNewContext(bdCode, ctx);
const bundle = {{ quota_and_pools: {{ active_tier_profile: "ultra-20x", active_mainchat_model: {{ model_key: "carbon", label: "Gemini 4 Carbon" }},
  pools: {{
    google: {{ call_share_pct: 90,
      bucket_5h: {{ remaining_pct: 70, previous_remaining_pct: 85, elapsed_pct: 25, has_active_reset: true, reset_time: new Date(Date.now() + 7200e3).toISOString() }},
      bucket_weekly: {{ remaining_pct: 80, previous_remaining_pct: 90, elapsed_pct: 20, has_active_reset: true, reset_time: new Date(Date.now() + 172800e3).toISOString() }} }},
    claude: {{ call_share_pct: 10, bucket_5h: {{ remaining_pct: 100, elapsed_pct: 0, has_active_reset: false }},
      bucket_weekly: {{ remaining_pct: 92, previous_remaining_pct: 95, elapsed_pct: 18, has_active_reset: true, reset_time: new Date(Date.now() + 259200e3).toISOString() }} }} }},
  burndown: {{ windows: {{
    "5h": [{{ id: "google_5h", label: "Gemini 5h", pool: "google", window: "5h", hue_key: "cobalt", elapsed_pct: 25, remaining_pct: 70, previous_remaining_pct: 85, sample_count: 1, points: [{{ elapsed_pct: 25, remaining_pct: 70 }}] }}],
    "7d": [{{ id: "claude_7d", label: "Partner 7d", pool: "claude", window: "7d", hue_key: "vermilion", elapsed_pct: 18, remaining_pct: 92, previous_remaining_pct: 95, sample_count: 1, points: [{{ elapsed_pct: 18, remaining_pct: 92 }}] }}],
  }} }} }} }};
    const splitHtml = ctx.AgyV9.QuotaCards.renderPoolSplitCard(bundle, "steps");
    const row5h = ctx.AgyV9.QuotaCards.renderQuotaWindowRow({{ fullPrefix: "Google 5h", shortPrefix: "G 5h", fullName: "Google 5h", bucket: bundle.quota_and_pools.pools.google.bucket_5h, defaultWinSec: 18000 }});
    const rowWk = ctx.AgyV9.QuotaCards.renderQuotaWindowRow({{ fullPrefix: "Google Wk", shortPrefix: "G Wk", fullName: "Google Weekly", bucket: bundle.quota_and_pools.pools.google.bucket_weekly, defaultWinSec: 604800 }});
    const resetsHtml = row5h + rowWk;
    ctx.AgyV9.Burndown.renderBurndown(bundle);
    const whiteSvg = els.v9BurndownChart.innerHTML, whiteSummary = els.v9BurndownSummary.innerHTML, whiteMeta = els.v9BurndownMeta.innerHTML;
    theme = "dark"; ctx.AgyV9.state.theme = "dark"; ctx.AgyV9.Burndown.renderBurndown(bundle);
    const darkSvg = els.v9BurndownChart.innerHTML;
    btns[1].click(); const leg5h = els.v9BurndownLegend.innerHTML, p5h = btns.map((b) => b.getAttribute("aria-pressed"));
    btns[2].click(); const leg7d = els.v9BurndownLegend.innerHTML, p7d = btns.map((b) => b.getAttribute("aria-pressed"));
    btns[0].click(); const legAll = els.v9BurndownLegend.innerHTML;
    console.log(JSON.stringify({{ splitHtml, resetsHtml, whiteSvg, whiteSummary, whiteMeta, darkSvg, leg5h, p5h, leg7d, p7d, legAll }}));
    """
    out = _run_node_cjs(tmp_path, "test_cards_burndown.cjs", script)
    assert "v9-split-caret" not in out["splitHtml"] and "v9-split-guide" in out["splitHtml"]
    assert "Active in IDE: Carbon 4" in out["splitHtml"] and "429s" not in out["splitHtml"]
    m_5h = re.search(r'<div class="v9-tether-track" data-window="5h"[^>]*>(.*?)</div>', out["resetsHtml"], re.S)
    m_wk = re.search(r'<div class="v9-tether-track" data-window="wk"[^>]*>(.*?)</div>', out["resetsHtml"], re.S)
    assert m_5h and m_wk
    assert "v9-tether-line" in m_5h.group(1) and 'fill="currentColor"' in m_5h.group(1) and 'stroke="currentColor"' not in m_5h.group(1)
    assert "v9-tether-line" in m_wk.group(1) and 'fill="var(--bg-surface, var(--bg-card))"' in m_wk.group(1) and 'stroke="currentColor"' in m_wk.group(1)
    assert "#1D4ED8" in out["whiteSvg"] and "#C2410C" in out["whiteSvg"] and "1 sample" in out["whiteSummary"] and out["whiteMeta"] == ""
    assert "#60A5FA" in out["darkSvg"] and "#FB923C" in out["darkSvg"]
    assert out["p5h"] == ["false", "true", "false"] and "Gemini 5h" in out["leg5h"] and "Partner 7d" not in out["leg5h"]
    assert out["p7d"] == ["false", "false", "true"] and "Partner 7d" in out["leg7d"] and "Gemini 5h" not in out["leg7d"]
    assert "Gemini 5h" in out["legAll"] and "Partner 7d" in out["legAll"]


def test_css_disabled_rule_html_parity_and_popover_nesting() -> None:
    """Verify .v9-btn-primary:disabled CSS, web/index.html == web/v9/index.html (470-500L), bell SVG, and popover nesting."""
    shell_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8")
    assert re.search(r"\[data-theme\]\s*\.v9-btn-primary:disabled\s*,[\s\S]*?\.v9-btn-primary:disabled[\s\S]*?\{[^}]*color:\s*var\(--text-primary\)", shell_css)
    live_bytes, v9_bytes = (WEB_DIR / "index.html").read_bytes(), (V9_DIR / "index.html").read_bytes()
    assert live_bytes == v9_bytes
    v9_html = v9_bytes.decode("utf-8")
    assert 470 <= len(v9_html.splitlines()) <= 500
    assert 'id="v9LiveQuotaCard"' in v9_html and "v9BurndownMeta" not in v9_html and "v9-bd-foot" not in v9_html
    bell_m = re.search(r'id="v9NoticeBtn"[\s\S]*?<svg[\s\S]*?</svg>', v9_html)
    bell_sym = re.search(r'<symbol id="fa-bell"[\s\S]*?</symbol>', v9_html)
    assert bell_m and 'href="#fa-bell"' in bell_m.group(0) and "<circle" not in bell_m.group(0)
    assert bell_sym and "<path" in bell_sym.group(0) and "<circle" not in bell_sym.group(0)

    class _NestingParser(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.stack: list[tuple[str, str]] = []
            self.alert_parents: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            el_id = dict(attrs).get("id") or ""
            if el_id == "v9CatalogAlertHost":
                self.alert_parents = [eid for _, eid in self.stack if eid]
            if tag not in {"meta", "link", "input", "img", "br", "hr"}:
                self.stack.append((tag, el_id))

        def handle_endtag(self, tag: str) -> None:
            for idx in range(len(self.stack) - 1, -1, -1):
                if self.stack[idx][0] == tag:
                    del self.stack[idx:]
                    break

    parser = _NestingParser()
    parser.feed(v9_html)
    assert "v9NoticePopover" in parser.alert_parents and "v9NoticeWrap" in parser.alert_parents
    quota_css = (V9_DIR / "v9_quota_cards.css").read_text(encoding="utf-8")
    assert "@layer components" not in quota_css and "@layer views" in quota_css


def test_step5_dual_review_regressions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify P1 fixes: //evil.com POST reject, Standby non-leak, multi-sample collection, and Escape focus guard."""
    from agy_nexus import quota_burndown as qb, server as srv

    handled, bad_st, bad_hdrs, _ = _run_web_req(
        "//evil.com/web", method="POST", headers=[(b"host", b"127.0.0.1:8765")], body=b"pass=ignore"
    )
    assert handled and bad_st == 400 and "evil.com" not in (bad_hdrs.get("location") or "")

    app = srv.build_nexus_http_app("r5_reg_secret_32_characters_len", "p_reg_secret_32_characters_len", "x_reg_secret_32_characters_len")

    async def _raw_post() -> tuple[int, dict[str, str]]:
        sent: list[dict[str, Any]] = []
        msgs = [{"type": "http.request", "body": b"", "more_body": False}]
        scope = {"type": "http", "method": "POST", "path": "//evil.com/web", "query_string": b"", "headers": [(b"host", b"127.0.0.1:8765")], "client": ("127.0.0.1", 5555)}

        async def _send(msg: dict[str, Any]) -> None:
            sent.append(msg)

        await app(scope, lambda: asyncio.sleep(0, result=msgs.pop(0) if msgs else {"type": "http.disconnect"}), _send)
        start = next(m for m in sent if m["type"] == "http.response.start")
        return int(start["status"]), {k.decode().lower(): v.decode() for k, v in start.get("headers") or []}

    raw_st, raw_hdrs = asyncio.run(_raw_post())
    assert raw_st == 400 and "evil.com" not in (raw_hdrs.get("location") or "")

    now = datetime.now(timezone.utc)
    rt = (now + timedelta(hours=3)).isoformat()
    cal = {"windows": {"google:5h": {
        "samples": [
            {"ts": (now - timedelta(minutes=20)).isoformat(), "remaining_pct": 85.0, "reset_time": rt},
            {"ts": (now - timedelta(minutes=10)).isoformat(), "remaining_pct": 80.0, "reset_time": rt},
        ],
    }, "claude:5h": {
        "baseline": {"ts": (now - timedelta(hours=6)).isoformat(), "remaining_pct": 40.0, "reset_time": (now - timedelta(hours=2)).isoformat()},
        "samples": [{"ts": (now - timedelta(hours=6)).isoformat(), "burn_pct": 60.0}],
    }}}
    snap = {"ls_alive": True, "google": {"bucket_5h": {"remaining_pct": 80.0, "reset_time": rt}},
            "claude": {"bucket_5h": {"remaining_pct": 100.0, "reset_time": None}}}
    merged = qb.merge_burndown_observations(qb.update_snapshot_burndown(snap, None), cal)
    assert len(merged["burndown"]["series"]["google_5h"]["points"]) >= 2
    assert merged["claude"]["bucket_5h"].get("previous_remaining_pct") is None

    esc_script = """
let focused = 0; const keyListeners = [];
const wrap = { id: "v9NoticeWrap", classList: { add(){}, remove(){}, toggle(){}, contains:()=>true }, contains: () => false };
const pop = { id: "v9NoticePopover", classList: { _s: new Set(["hidden"]), add(c){this._s.add(c);}, remove(c){this._s.delete(c);}, contains(c){return this._s.has(c);} }, style: { removeProperty(){} } };
const btn = { id: "v9NoticeBtn", dataset: {}, setAttribute(){}, focus(){ focused += 1; }, addEventListener(){} };
const els = { v9NoticeWrap: wrap, v9NoticePopover: pop, v9NoticeBtn: btn };
const ctx = { console, window: { addEventListener(){}, innerWidth: 1200 },
  document: { getElementById: (id) => els[id] || null, querySelector: () => null, addEventListener: (ev, fn) => { if (ev === "keydown") keyListeners.push(fn); } } };
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = ctx.V9 = { state: {}, escHtml: (s) => String(s ?? "") };
vm.runInNewContext(fs.readFileSync(""" + json.dumps(str(V9_DIR / "v9_catalog_banner.js")) + """, "utf8"), ctx);
ctx.AgyV9.CatalogBanner.bindEvents();
keyListeners.forEach((fn) => fn({ key: "Escape" }));
console.log(JSON.stringify({ focused }));
"""
    esc_out = _run_node_cjs(tmp_path, "test_escape_focus.cjs", esc_script)
    assert esc_out["focused"] == 0

