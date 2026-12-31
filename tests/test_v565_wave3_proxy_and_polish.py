"""Wave 3 regression tests for v5.6.5 trusted proxy /32 pruning, LAN CF hints, export fallback, and CIDR radar DOM/VM polish."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
WEB_DIR = REPO_ROOT / "web"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    cloudflare_cidr_sync,
    config as cfg,
    doorway_cidr_ledger,
    recovery_auth,
)

_MODEL_WORDS_RE = re.compile(r"\b(?:carbon|neon|hydrogen|helium|opus|sonnet)\b", re.I)
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    monkeypatch.setenv("CF_API_TOKEN", "")
    monkeypatch.setenv("CF_ACCOUNT_ID", "")
    monkeypatch.setenv("CF_BLOCK_LIST_ID", "")
    return bg_dir


def test_trusted_proxy_slash32_exclusion_and_cf_unwrapping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.20.30.40/32,10.20.30.41/32")

    # Direct requests from configured /32 proxy peers (no CF-Connecting-IP, e.g. healthchecks) are skipped.
    for proxy_ip in ("10.20.30.40", "10.20.30.41"):
        origin = recovery_auth.extract_request_origin({}, scope={"client": (proxy_ip, 51000)})
        assert origin["trusted_proxy"] is True
        assert origin["has_cf_header"] is False
        assert origin["client_ip"] == proxy_ip
        doorway_cidr_ledger.record_http_event({}, {"client": (proxy_ip, 51000)}, doorway="web", verdict="approved", code="OK")

    assert not doorway_cidr_ledger.get_ledger_path().exists()
    assert doorway_cidr_ledger.build_cidr_radar_payload()["cidrs"] == []

    # Proxied request with CF-Connecting-IP records only the unwrapped external IP, never the proxy IP.
    cf_hdrs = [
        (b"cf-connecting-ip", b"198.51.100.42"),
        (b"cf-ipcountry", b"US"),
        (b"cf-ipasn", b"15169"),
    ]
    cf_origin = recovery_auth.extract_request_origin(cf_hdrs, scope={"client": ("10.20.30.40", 51001)})
    assert cf_origin == {
        "client_ip": "198.51.100.42",
        "peer_ip": "10.20.30.40",
        "trusted_proxy": True,
        "has_cf_header": True,
        "country": "US",
        "asn": "AS15169",
    }
    doorway_cidr_ledger.record_http_event(cf_hdrs, {"client": ("10.20.30.40", 51001)}, doorway="nexus", verdict="approved", code="OK")

    # A non-proxy sibling in the same /24 (10.20.30.99) is NOT excluded by /32 entries.
    doorway_cidr_ledger.record_http_event({}, {"client": ("10.20.30.99", 51002)}, doorway="praxis", verdict="approved", code="OK")

    ledger_raw = doorway_cidr_ledger.get_ledger_path().read_text(encoding="utf-8")
    assert "10.20.30.40" not in ledger_raw
    assert "10.20.30.41" not in ledger_raw

    radar = doorway_cidr_ledger.build_cidr_radar_payload()
    by_cidr = {row["cidr"]: row for row in radar["cidrs"]}
    assert set(by_cidr.keys()) == {"198.51.100.0/24", "10.20.30.0/24"}
    ext_row = by_cidr["198.51.100.0/24"]
    assert ext_row["country"] == "US"
    assert ext_row["asn"] == "AS15169"
    assert [ip["ip"] for ip in ext_row["ips"]] == ["198.51.100.42"]
    assert [ip["ip"] for ip in by_cidr["10.20.30.0/24"]["ips"]] == ["10.20.30.99"]


def test_prune_trusted_proxy_entries_and_in_memory_radar_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    now_ts = 1798750000.0

    # Pre-configuration: proxy IPs recorded directly before AGY_TRUSTED_PROXIES was set.
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    for idx, verdict in enumerate(("approved", "approved", "denied")):
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": "10.20.30.40", "peer_ip": "10.20.30.40", "trusted_proxy": False, "has_cf_header": True},
            doorway="nexus", verdict=verdict, now_ts=now_ts + idx,
        )
    doorway_cidr_ledger.record_doorway_event(
        {"client_ip": "10.20.30.41", "peer_ip": "10.20.30.41", "trusted_proxy": False, "has_cf_header": False},
        doorway="web", verdict="handshake", now_ts=now_ts + 10,
    )
    # Non-proxy LAN client sharing 10.20.30.0/24
    for idx in range(3):
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": "10.20.30.99", "peer_ip": "10.20.30.99", "trusted_proxy": False, "has_cf_header": False},
            doorway="praxis", verdict="approved", now_ts=now_ts + 20 + idx,
        )
    # Dedicated proxy CIDR that will become empty and should be dropped upon pruning
    doorway_cidr_ledger.record_doorway_event(
        {"client_ip": "10.20.40.40", "peer_ip": "10.20.40.40", "trusted_proxy": False, "has_cf_header": False},
        doorway="nexus", verdict="denied", now_ts=now_ts + 30,
    )
    # Blocked CIDR must always be preserved
    blk = doorway_cidr_ledger.set_cidr_block_state("203.0.113.0/24", "block", mode="local_flagged", note="keep blocked", now_ts=now_ts)
    assert blk["ok"] is True

    # Configure trusted proxies after historical events were recorded.
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.20.30.40/32,10.20.30.41/32,10.20.40.40/32")

    # build_cidr_radar_payload() filters active proxy IPs in-memory even before prune_trusted_proxy_entries() runs.
    pre_prune_radar = doorway_cidr_ledger.build_cidr_radar_payload(now_ts=now_ts + 60)
    assert pre_prune_radar["proxy_setup_hints"] == []
    by_cidr_mem = {row["cidr"]: row for row in pre_prune_radar["cidrs"]}
    assert "10.20.40.0/24" not in by_cidr_mem
    assert "203.0.113.0/24" in by_cidr_mem
    mixed_mem = by_cidr_mem["10.20.30.0/24"]
    assert mixed_mem["ip_count"] == 1
    assert [ip["ip"] for ip in mixed_mem["ips"]] == ["10.20.30.99"]
    assert mixed_mem["total_hits"] == 3
    assert mixed_mem["approved"] == 3
    assert mixed_mem["handshake"] == 0
    assert mixed_mem["denied"] == 0

    # Ledger file on disk still contains historical rows prior to pruning.
    pre_disk = json.loads(doorway_cidr_ledger.get_ledger_path().read_text(encoding="utf-8"))
    assert "10.20.40.0/24" in pre_disk["cidrs"]
    assert set(pre_disk["cidrs"]["10.20.30.0/24"]["ips"].keys()) == {"10.20.30.40", "10.20.30.41", "10.20.30.99"}

    # Prune on disk: drops emptied non-blocked CIDR, recalculates partial counts, preserves blocked_cidrs.
    removed = doorway_cidr_ledger.prune_trusted_proxy_entries()
    assert removed == 3
    assert doorway_cidr_ledger.prune_trusted_proxy_entries() == 0

    post_disk = json.loads(doorway_cidr_ledger.get_ledger_path().read_text(encoding="utf-8"))
    assert "10.20.40.0/24" not in post_disk["cidrs"]
    assert post_disk["untrusted_cf_peers"] == []
    assert "203.0.113.0/24" in post_disk["blocked_cidrs"]
    assert post_disk["blocked_cidrs"]["203.0.113.0/24"]["note"] == "keep blocked"

    kept_rec = post_disk["cidrs"]["10.20.30.0/24"]
    assert list(kept_rec["ips"].keys()) == ["10.20.30.99"]
    assert kept_rec["total_hits"] == 3
    assert kept_rec["approved"] == 3
    assert kept_rec["handshake"] == 0
    assert kept_rec["denied"] == 0
    assert kept_rec["first_seen"] == now_ts + 20
    assert kept_rec["last_seen"] == now_ts + 22
    assert kept_rec["doorways"] == {"praxis": 3}
    assert kept_rec["callers"] == {"LAN Praxis": 3}


def test_unlisted_lan_peer_has_cf_header_and_proxy_setup_hints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    now_ts = 1798751000.0

    spoof_or_untrusted_cf = {
        "cf-connecting-ip": "203.0.113.9",
        "cf-ipcountry": "GB",
        "cf-ipasn": "13335",
    }
    origin = recovery_auth.extract_request_origin(spoof_or_untrusted_cf, scope={"client": ("10.20.30.55", 52000)})
    assert origin["has_cf_header"] is True
    assert origin["trusted_proxy"] is False
    assert origin["client_ip"] == "10.20.30.55"
    assert origin["peer_ip"] == "10.20.30.55"
    assert origin["country"] == "LAN"
    assert origin["asn"] == "Local RFC1918 Network"

    doorway_cidr_ledger.record_doorway_event(origin, doorway="nexus", verdict="approved", now_ts=now_ts)
    radar_before = doorway_cidr_ledger.build_cidr_radar_payload(now_ts=now_ts + 5)
    assert radar_before["proxy_setup_hints"] == ["10.20.30.55/32"]
    assert [r["cidr"] for r in radar_before["cidrs"]] == ["10.20.30.0/24"]

    # Non-LAN peer sending CF-Connecting-IP must NOT populate proxy_setup_hints.
    pub_origin = recovery_auth.extract_request_origin(spoof_or_untrusted_cf, scope={"client": ("198.51.100.77", 52001)})
    assert pub_origin["has_cf_header"] is True
    assert pub_origin["trusted_proxy"] is False
    doorway_cidr_ledger.record_doorway_event(pub_origin, doorway="nexus", verdict="denied", now_ts=now_ts + 6)
    assert doorway_cidr_ledger.build_cidr_radar_payload(now_ts=now_ts + 7)["proxy_setup_hints"] == ["10.20.30.55/32"]

    # Adding 10.20.30.55/32 to AGY_TRUSTED_PROXIES clears the hint immediately.
    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.20.30.55/32")
    radar_after = doorway_cidr_ledger.build_cidr_radar_payload(now_ts=now_ts + 10)
    assert radar_after["proxy_setup_hints"] == []


def test_export_trusted_proxies_fallback_comment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    sample_cidrs = [{"cidr": "93.184.216.0/24", "approval_ratio_pct": 98.0, "is_suspect": False, "cf_blocked": False}]

    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "")
    exp_with_hint = cloudflare_cidr_sync.build_verified_cidr_export(
        {"cidrs": sample_cidrs, "proxy_setup_hints": ["10.20.30.55/32"]},
        mask=False,
    )
    assert "# Set AGY_TRUSTED_PROXIES=10.20.30.55/32\nTRUSTED_PROXIES=\n" in exp_with_hint["nexus_router"]["env"]

    exp_no_hint = cloudflare_cidr_sync.build_verified_cidr_export(
        {"cidrs": sample_cidrs, "proxy_setup_hints": []},
        mask=False,
    )
    assert "# Set AGY_TRUSTED_PROXIES=<proxy_ip>/32\nTRUSTED_PROXIES=\n" in exp_no_hint["nexus_router"]["env"]

    monkeypatch.setenv("AGY_TRUSTED_PROXIES", "10.20.30.40/32")
    exp_configured = cloudflare_cidr_sync.build_verified_cidr_export(
        {"cidrs": sample_cidrs, "proxy_setup_hints": ["10.20.30.55/32"]},
        mask=False,
    )
    env_txt = exp_configured["nexus_router"]["env"]
    assert "# Set AGY_TRUSTED_PROXIES=" not in env_txt
    assert "TRUSTED_PROXIES=10.20.30.40/32\n" in env_txt


def test_unblocked_denied_cidrs_threshold(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _isolate_env(tmp_path, monkeypatch)
    now_ts = 1798752000.0

    # 40 approved + 1 denied = 97.6% approved: must NOT count as unblocked_denied_cidrs.
    for i in range(40):
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": "198.51.100.10", "country": "US", "asn": "AS64512"},
            doorway="nexus", verdict="approved", now_ts=now_ts + i,
        )
    doorway_cidr_ledger.record_doorway_event(
        {"client_ip": "198.51.100.10", "country": "US", "asn": "AS64512"},
        doorway="nexus", verdict="denied", now_ts=now_ts + 45,
    )

    # 44 approved + 3 denied = 93.6% approved, external with denied>=3 & ratio<94 -> suspect unblocked (counted).
    for i in range(44):
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": "203.0.113.20", "country": "DE", "asn": "AS64513"},
            doorway="nexus", verdict="approved", now_ts=now_ts + 100 + i,
        )
    for j in range(3):
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": "203.0.113.20", "country": "DE", "asn": "AS64513"},
            doorway="nexus", verdict="denied", now_ts=now_ts + 150 + j,
        )

    # Denied but cf_blocked -> must NOT count as unblocked_denied_cidrs.
    for j in range(4):
        doorway_cidr_ledger.record_doorway_event(
            {"client_ip": "192.0.2.30", "country": "NL", "asn": "AS64514"},
            doorway="nexus", verdict="denied", now_ts=now_ts + 200 + j,
        )
    doorway_cidr_ledger.set_cidr_block_state("192.0.2.0/24", "block", mode="local_flagged", now_ts=now_ts + 210)

    radar = doorway_cidr_ledger.build_cidr_radar_payload(now_ts=now_ts + 220)
    by_cidr = {row["cidr"]: row for row in radar["cidrs"]}
    assert by_cidr["198.51.100.0/24"]["approval_ratio_pct"] == 97.6
    assert by_cidr["198.51.100.0/24"]["denied"] == 1
    assert by_cidr["198.51.100.0/24"]["outcome"] == "approved"
    assert by_cidr["198.51.100.0/24"]["is_suspect"] is False
    assert by_cidr["203.0.113.0/24"]["is_suspect"] is True
    assert by_cidr["192.0.2.0/24"]["cf_blocked"] is True
    assert radar["summary"]["unblocked_denied_cidrs"] == 1
    assert radar["summary"]["blocked_cidrs_count"] == 1

    # Adding a genuinely denied unblocked CIDR increments unblocked_denied_cidrs to 2.
    doorway_cidr_ledger.record_doorway_event(
        {"client_ip": "198.18.0.5", "country": "FR", "asn": "AS64515"},
        doorway="nexus", verdict="denied", now_ts=now_ts + 215,
    )
    radar2 = doorway_cidr_ledger.build_cidr_radar_payload(now_ts=now_ts + 220)
    assert radar2["summary"]["unblocked_denied_cidrs"] == 2


def test_v9_cidr_radar_dom_and_behavior_via_node_vm() -> None:
    node_probe = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

function matchesSimple(node, sel) {
  if (!node || typeof node !== "object" || node.nodeType !== 1) return false;
  sel = sel.trim();
  if (sel.startsWith(".")) return sel.split(".").filter(Boolean).every(c => node.classList.contains(c));
  const m = sel.match(/^([a-z0-9]+)?\[([^\]=]+)(?:="([^"]*)")?\]$/i);
  if (m) {
    if (m[1] && node.tagName !== m[1].toUpperCase()) return false;
    const val = node.getAttribute(m[2]);
    return val !== null && (m[3] === undefined || val === m[3]);
  }
  return /^[a-z0-9]+$/i.test(sel) ? node.tagName === sel.toUpperCase() : false;
}

function makeNode(tag, id, ns) {
  const attrs = {}, cls = new Set(), kids = [], listeners = {};
  let textVal = "";
  const node = {
    nodeType: 1, namespaceURI: ns || null, tagName: String(tag || "div").toUpperCase(), id: id || "",
    style: {}, hidden: false, disabled: false, open: false, clientWidth: 0,
    get children() { return kids.filter(k => k.nodeType === 1); },
    get childNodes() { return kids; },
    get textContent() { return kids.length ? kids.map(k => k.textContent).join("") : textVal; },
    set textContent(v) { kids.length = 0; textVal = v == null ? "" : String(v); },
    classList: {
      add: (...a) => a.forEach(c => cls.add(c)),
      remove: (...a) => a.forEach(c => cls.delete(c)),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
      contains: c => cls.has(c),
    },
    get className() { return Array.from(cls).join(" "); },
    set className(v) {
      cls.clear();
      String(v || "").split(/\s+/).filter(Boolean).forEach(c => cls.add(c));
    },
    setAttribute: (k, v) => {
      attrs[k] = String(v);
      if (k === "class") node.className = String(v);
      if (k === "id") node.id = String(v);
    },
    getAttribute: (k) => (k === "class" ? node.className : k === "id" ? node.id : (k in attrs ? attrs[k] : null)),
    removeAttribute: (k) => { delete attrs[k]; },
    append: (...items) => items.forEach(it => node.appendChild(it)),
    appendChild: (it) => {
      if (it && typeof it === "object") {
        if (it.parentNode && Array.isArray(it.parentNode.childNodes)) {
          const i = it.parentNode.childNodes.indexOf(it);
          if (i >= 0) it.parentNode.childNodes.splice(i, 1);
        }
        it.parentNode = node;
        kids.push(it);
      }
      return it;
    },
    remove: () => {},
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
    getBoundingClientRect: () => ({ left: 10, top: 10, right: 110, bottom: 30, width: 100, height: 20 }),
    querySelectorAll: (sel) => {
      const out = [];
      const walk = (n) => {
        for (const k of n.childNodes) {
          if (k.nodeType === 1) { if (matchesSimple(k, sel)) out.push(k); walk(k); }
        }
      };
      walk(node);
      return out;
    },
    querySelector: (sel) => node.querySelectorAll(sel)[0] || null,
    showModal: () => { node.open = true; },
    close: () => { node.open = false; },
  };
  return node;
}

const card = makeNode("section", "v9CidrRadarCard");
card.clientWidth = 800;
const doc = {
  body: makeNode("body"),
  getElementById: (id) => (id === "v9CidrRadarCard" ? card : null),
  createElement: (tag) => makeNode(tag),
  createElementNS: (ns, tag) => makeNode(tag, "", ns),
  createTextNode: (txt) => ({ nodeType: 3, textContent: String(txt || "") }),
  addEventListener: () => {},
};
const attachCalls = [];
const ctx = {
  window: null, document: doc, navigator: {}, location: { pathname: "/web" },
  Intl, Array, Object, Number, String, Boolean, Math, Date, JSON, RegExp, Error, Set, Map, Promise, setTimeout, clearTimeout,
  AgyV9: { PlotHelp: { attach: (key, titleEl) => attachCalls.push({ key, id: titleEl && titleEl.id, text: titleEl && titleEl.textContent }) } },
};
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);

// 1. Radii in [2.8, 5.2], hit halo r=11, zero false Denied badge on 97.6% block, PlotHelp attach count, proxy hint textContent
ctx.V9.CidrRadar.render({
  doorway_cidr_radar: {
    schema_version: 1,
    is_demo: false,
    proxy_setup_hints: ["10.20.30.55/32<script>alert(1)</script>"],
    summary: { observed_cidrs: 2, unique_ips: 4, approval_ratio_pct: 80.0, new_external_24h: 0, unblocked_denied_cidrs: 1, blocked_cidrs_count: 0 },
    cidrs: [
      {
        cidr: "198.51.100.0/24", is_lan: false, is_new_24h: false, is_suspect: false, cf_blocked: false,
        country: "US", asn: "AS64512", total_hits: 5010, approved: 4890, handshake: 119, denied: 1,
        approval_ratio_pct: 97.6, outcome: "approved", primary_doorway: "nexus", primary_caller: "Gemini Cloud",
        doorways: { nexus: 5010 }, minutes_ago: 1.0, ip_count: 3,
        ips: [
          { slot: 1, ip: "198.51.100.1", hits: 0, outcome: "approved", minutes_ago: 1.0 },
          { slot: 2, ip: "198.51.100.2", hits: 10, outcome: "approved", minutes_ago: 5.0 },
          { slot: 3, ip: "198.51.100.3", hits: 5000, outcome: "approved", minutes_ago: 15.0 },
        ],
      },
      {
        cidr: "203.0.113.0/24", is_lan: false, is_new_24h: false, is_suspect: true, cf_blocked: false,
        country: "DE", asn: "AS64513", total_hits: 10, approved: 2, handshake: 0, denied: 8,
        approval_ratio_pct: 20.0, outcome: "denied", primary_doorway: "nexus", primary_caller: "External Probe",
        doorways: { nexus: 10 }, minutes_ago: 2.0, ip_count: 1,
        ips: [{ slot: 1, ip: "203.0.113.9", hits: 10, outcome: "denied", minutes_ago: 2.0 }],
      },
    ],
  },
});

assert.strictEqual(attachCalls.length, 1);
assert.strictEqual(attachCalls[0].key, "cidr_radar");
assert.strictEqual(attachCalls[0].id, "v9CidrRadarTitle");
const headLeft = card.querySelector(".v9-cidr-head-left");
assert.strictEqual(headLeft.querySelectorAll("button").length, 0);

const hintEl = card.querySelector(".v9-cidr-proxy-hint");
assert(hintEl, "Expected .v9-cidr-proxy-hint");
assert.strictEqual(hintEl.children.length, 0);
assert(hintEl.textContent.includes("10.20.30.55/32<script>alert(1)</script>"));

const dotGroups = card.querySelectorAll(".v9-cidr-dot-g");
assert.strictEqual(dotGroups.length, 4);
const radii = [];
for (const dg of dotGroups) {
  assert.strictEqual(dg.tagName, "G");
  assert.strictEqual(dg.getAttribute("tabindex"), "0");
  assert.strictEqual(dg.getAttribute("role"), "button");
  const hit = dg.querySelector(".v9-cidr-dot-hit");
  const vis = dg.querySelector(".v9-cidr-dot");
  assert(hit && hit.tagName === "CIRCLE" && hit.getAttribute("r") === "11");
  assert(vis && vis.tagName === "CIRCLE");
  const rVal = Number(vis.getAttribute("r"));
  assert(rVal >= 2.8 && rVal <= 5.2, `Radius out of bounds: ${rVal}`);
  radii.push(rVal);
}
assert.strictEqual(radii[0], 2.8);
assert(radii[1] > 2.8 && radii[1] < 5.2);
assert.strictEqual(radii[2], 5.2);

const wrapFit = card.querySelector(".v9-cidr-plot-wrap");
assert(wrapFit && !wrapFit.classList.contains("is-scrollable"));

const deniedBadges = card.querySelectorAll(".v9-cidr-badge.is-denied");
assert.strictEqual(deniedBadges.length, 1);
const laneFlags = card.querySelectorAll(".v9-cidr-lane-flag").map(n => n.textContent);
assert.strictEqual(laneFlags.filter(t => t.includes("DEN")).length, 1);

// 2. Dense 30-lane overflow triggers .is-scrollable and empty proxy_setup_hints hides hint banner
const denseCidrs = Array.from({ length: 30 }, (_, idx) => ({
  cidr: `198.18.${idx}.0/24`, is_lan: false, is_new_24h: false, is_suspect: false, cf_blocked: false,
  country: "US", asn: "AS64512", total_hits: 5, approved: 5, handshake: 0, denied: 0,
  approval_ratio_pct: 100.0, outcome: "approved", primary_doorway: "nexus", primary_caller: "Gemini Cloud",
  doorways: { nexus: 5 }, minutes_ago: 1.0, ip_count: 1,
  ips: [{ slot: 1, ip: `198.18.${idx}.5`, hits: 5, outcome: "approved", minutes_ago: 1.0 }],
}));
ctx.V9.CidrRadar.render({ doorway_cidr_radar: { schema_version: 1, proxy_setup_hints: [], cidrs: denseCidrs } });
const wrapDense = card.querySelector(".v9-cidr-plot-wrap");
assert(wrapDense && wrapDense.classList.contains("is-scrollable"));
assert.strictEqual(card.querySelector(".v9-cidr-proxy-hint"), null);
assert.strictEqual(attachCalls.length, 2);

console.log("NODE_VM_WAVE3_OK");
"""
    proc = subprocess.run(
        ["node", "-e", node_probe, str(WEB_DIR / "v9" / "v9_cidr_radar.js")],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert proc.returncode == 0, f"Node VM check failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "NODE_VM_WAVE3_OK" in proc.stdout


def test_v9_cidr_radar_asset_hygiene() -> None:
    for rel in ("v9_cidr_radar.js", "v9_cidr_radar.css"):
        text = (WEB_DIR / "v9" / rel).read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 500, f"{rel} exceeded 500 lines"
        assert "!important" not in text
        assert "innerHTML" not in text
        assert not _EMOJI_RE.search(text)
        assert not _MODEL_WORDS_RE.search(text)
