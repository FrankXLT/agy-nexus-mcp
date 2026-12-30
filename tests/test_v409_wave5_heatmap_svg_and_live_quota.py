"""tests/test_v409_wave5_heatmap_svg_and_live_quota.py — AGY-Nexus v4.0.9 Wave 5 Regression Suite."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import stat
import subprocess
import sys
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, SCRIPTS_DIR, WEB_V9 = REPO_ROOT / "src", REPO_ROOT / "scripts", REPO_ROOT / "web" / "v9"
for p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path: sys.path.insert(0, p)

from agy_nexus import ascii_rich, ls_quota_probe, stats_metrics
import build_github_showcase


def test_wave5_ls_sanitize_filters_untouched_resets_and_strips_pii() -> None:
    """Verify untouched 100% rolling timers are suppressed and PII/secrets never enter snapshots."""
    now_ep = 1795600000.0  # 2026-11-25T09:46:40Z
    rolling_5h = datetime.fromtimestamp(now_ep + 5 * 3600 + 60, tz=timezone.utc).isoformat()
    real_5h = datetime.fromtimestamp(now_ep + 10200, tz=timezone.utc).isoformat()
    real_wk = datetime.fromtimestamp(now_ep + 345600, tz=timezone.utc).isoformat()

    raw_status = {
        "userStatus": {
            "email": "private-user@example.invalid",
            "apiKey": "secret-token-should-drop",
            "userTier": {"id": "g1-ultra-tier", "description": "Google AI Ultra (20x)", "availableCredits": [{"creditAmount": "2500"}]},
            "planStatus": {"planInfo": {"planName": "Ultra"}, "availablePromptCredits": 1000, "availableFlowCredits": 500},
            "cascadeModelConfigData": {
                "clientModelConfigs": [
                    {
                        "label": "Gemini 4 Carbon",
                        "modelOrAlias": {"model": "MODEL_PLACEHOLDER_M427"},
                        "quotaInfo": {"remainingFraction": 0.968, "resetTime": real_5h},
                    },
                    {
                        "label": "Claude Sonnet 5.5",
                        "modelOrAlias": {"model": "MODEL_PLACEHOLDER_M405"},
                        "quotaInfo": {"remainingFraction": 1.0, "resetTime": rolling_5h},
                    },
                ]
            },
        }
    }
    raw_summary = {
        "groups": [
            {
                "displayName": "Gemini Models",
                "buckets": [
                    {"bucketId": "gemini-5h", "window": "5h", "remainingFraction": 0.968, "resetTime": real_5h, "description": "Active 5h"},
                    {"bucketId": "gemini-weekly", "window": "weekly", "remainingFraction": 0.553, "resetTime": real_wk, "description": "Weekly pool"},
                ],
            },
            {
                "displayName": "Claude and GPT models",
                "buckets": [
                    {"bucketId": "3p-5h", "window": "5h", "remainingFraction": 1.0, "resetTime": rolling_5h, "description": ""},
                    {"bucketId": "3p-weekly", "window": "weekly", "remainingFraction": 1.0, "resetTime": real_wk, "description": "Weekly pool"},
                ],
            },
        ]
    }
    snap = ls_quota_probe.sanitize_ls_responses(raw_status, raw_summary, transport="https://127.0.0.1:44361", now_epoch=now_ep)
    dumped = json.dumps(snap)
    assert "private-user@example.invalid" not in dumped
    assert "secret-token-should-drop" not in dumped

    g5 = snap["pools"]["google"]["bucket_5h"]
    gw = snap["pools"]["google"]["bucket_weekly"]
    p5 = snap["pools"]["claude"]["bucket_5h"]
    pw = snap["pools"]["claude"]["bucket_weekly"]
    assert g5["used_pct"] == 3.2 and g5["has_active_reset"] is True
    assert gw["used_pct"] == 44.7 and gw["has_active_reset"] is True
    assert p5["used_pct"] == 0.0 and p5["has_active_reset"] is False and p5["reset_time"] is None
    assert pw["used_pct"] == 0.0 and pw["has_active_reset"] is True  # has explicit description -> kept


def test_wave5_snapshot_persistence_0600_stale_and_offline_preservation(tmp_path: Path) -> None:
    """Verify atomic 0600 persistence, offline bucket preservation, stale detection, and enrichment."""
    now_ep = 1795600000.0
    bg_dir = tmp_path / "bg"
    live = {
        "schema_version": 1,
        "captured_epoch": now_ep,
        "last_live_epoch": now_ep,
        "last_live_at": "2026-11-25T09:46:40+00:00",
        "ls_alive": True,
        "source": "antigravity_ls",
        "user_tier": {"id": "g1-ultra-tier", "description": "Google AI Ultra (20x)", "available_credits": 2500},
        "plan_status": {"available_prompt_credits": 1000, "available_flow_credits": 500},
        "pools": {
            "google": {"bucket_5h": {"used_pct": 12.5, "remaining_pct": 87.5, "has_active_reset": True, "reset_time": "2026-11-25T13:00:00+00:00"}},
            "claude": {"bucket_5h": {"used_pct": 0.0, "remaining_pct": 100.0, "has_active_reset": False}},
        },
        "client_model_configs": [{"model_key": "carbon", "label": "Gemini 4 Carbon"}],
    }
    ls_quota_probe.write_quota_snapshot(bg_dir, live, now_epoch=now_ep)
    snap_file = bg_dir / ls_quota_probe.SNAPSHOT_FILENAME
    assert snap_file.exists()
    assert stat.S_IMODE(snap_file.stat().st_mode) == 0o600

    fresh_read = ls_quota_probe.read_quota_snapshot(bg_dir, now_epoch=now_ep + 120)
    assert fresh_read["state"] == "LIVE" and fresh_read["is_fresh"] is True

    stale_read = ls_quota_probe.read_quota_snapshot(bg_dir, now_epoch=now_ep + 1200)
    assert stale_read["state"] == "STALE" and stale_read["is_fresh"] is False

    # When IDE exits (live_payload=None), last known buckets survive with ls_alive=False
    ls_quota_probe.write_quota_snapshot(bg_dir, None, now_epoch=now_ep + 1300)
    offline_read = ls_quota_probe.read_quota_snapshot(bg_dir, now_epoch=now_ep + 1320)
    assert offline_read["state"] == "IDE_OFFLINE" and offline_read["ls_alive"] is False
    assert offline_read["pools"]["google"]["bucket_5h"]["used_pct"] == 12.5

    pools_out = {"google": {"status": "HEALTHY"}, "claude": {"status": "HEALTHY"}}
    with mock.patch.object(ls_quota_probe, "_probe_host_bridge_quota", return_value=None):
        lq = ls_quota_probe.enrich_quota_and_pools(pools_out, bg_dir=bg_dir, allow_subprocess=False, now_epoch=now_ep + 1320)
    assert lq["state"] == "IDE_OFFLINE" and lq["credits"]["ai_credits"] == 2500
    assert pools_out["google"]["bucket_5h"]["used_pct"] == 12.5


def test_wave5_probe_prefers_https_or_falls_back_to_http() -> None:
    """Verify loopback probe handles self-signed HTTPS and falls back to HTTP without TLS errors."""
    now_ep = 1795600000.0
    sample_status = {"userStatus": {"cascadeModelConfigData": {"clientModelConfigs": []}}}
    sample_summary = {"groupQuota": []}

    def fake_rpc(scheme: str, port: int, method: str, csrf: str, timeout: float = 1.5) -> dict | None:
        assert csrf == "csrf-test"
        if scheme == "https":
            return None  # simulate TLS handshake closed -> falls back to http
        return sample_summary if "Summary" in method else sample_status

    with mock.patch.object(ls_quota_probe, "_discover_ls_listeners", return_value=("csrf-test", [44361, 46519])):
        with mock.patch.object(ls_quota_probe, "_post_loopback_rpc", side_effect=fake_rpc):
            res = ls_quota_probe.probe_local_language_server(now_epoch=now_ep)
    assert res is not None and res["ls_alive"] is True and res["transport"].startswith("http://127.0.0.1:")

    # Masked ss -tlnp Process column (ProtectHome=read-only systemd user unit) falls back to ephemeral 127.0.0.1 ports; other UIDs/system.slice filtered out
    ps_mock = mock.Mock(stdout="language_server_linux --csrf_token tok123 --extension_server_port 41234\n")
    ss_masked = mock.Mock(stdout="LISTEN 0 4096 127.0.0.1:44361 0.0.0.0:* uid:999999\nLISTEN 0 128 127.0.0.1:45123 0.0.0.0:* cgroup:/system.slice/foo.service\nLISTEN 0 4096 127.0.0.1:44362 0.0.0.0:*\nLISTEN 0 128 127.0.0.1:8765 0.0.0.0:*\n")
    with mock.patch("agy_nexus.ls_quota_probe.subprocess.run", side_effect=[ps_mock, ss_masked]):
        tok, found_ports = ls_quota_probe._discover_ls_listeners()
    assert tok == "tok123" and found_ports[0] == 44362 and 44361 not in found_ports and 45123 not in found_ports and 8765 not in found_ports and 41234 in found_ports

    # Real loopback server returning 200 {} (non-LS) must never receive X-Codeium-Csrf-Token
    import http.server, threading
    seen_hdrs: list[str] = []
    class _StubH(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            seen_hdrs.append(str(self.headers.get("X-Codeium-Csrf-Token") or ""))
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
        def log_message(self, *a: object) -> None:
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubH)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    try:
        assert ls_quota_probe._post_loopback_rpc("http", srv.server_address[1], "GetUserStatus", "csrf-secret") is None
        assert seen_hdrs == [""], f"CSRF token leaked to non-LS listener: {seen_hdrs}"
    finally:
        srv.shutdown(); srv.server_close()


def test_wave5_pool_window_burn_and_ascii_rich_width() -> None:
    """Verify 5h/7d pool burn calculation and 76-col render_ascii_rich quota layout."""
    tz = timezone.utc
    now_loc = datetime(2026, 11, 25, 10, 0, tzinfo=tz)
    now_ep = now_loc.timestamp()
    win_start_5h = now_ep - 2 * 3600
    quota_info = {
        "live_quota": {"is_fresh": True, "state": "LIVE", "ls_alive": True},
        "pools": {
            "google": {
                "status": "HEALTHY", "call_share_pct": 85.0,
                "bucket_5h": {"used_pct": 14.2, "remaining_pct": 85.8, "has_active_reset": True, "window_start_epoch": win_start_5h, "reset_time": "2026-11-25T13:00:00+00:00"},
                "bucket_weekly": {"used_pct": 44.7, "remaining_pct": 55.3, "has_active_reset": True, "window_start_epoch": now_ep - 3 * 86400, "reset_time": "2026-11-29T10:00:00+00:00"},
            },
            "claude": {
                "status": "HEALTHY", "call_share_pct": 15.0,
                "bucket_5h": {"used_pct": 0.0, "remaining_pct": 100.0, "has_active_reset": False},
                "bucket_weekly": {"used_pct": 18.0, "remaining_pct": 82.0, "has_active_reset": True, "reset_time": "2026-11-29T10:00:00+00:00"},
            },
        },
    }
    cache = {
        "c1": {
            "last_conv_model": "carbon",
            "slot_1h_steps": {"2026-11-25T09": 120, "2026-11-23T15": 300},
            "slot_1h_tokens": {"2026-11-25T09": 1_000_000, "2026-11-23T15": 2_000_000},
            "slot_1h_cost_micros": {"2026-11-25T09": 2_500_000, "2026-11-23T15": 5_000_000},
        }
    }
    burns = stats_metrics.compute_pool_window_burn(
        cache, {"c1": {"is_subagent": False}}, quota_info, now_loc,
        specs={"carbon": {"pool_key": "google"}, "sonnet": {"pool_key": "claude"}},
        classify_fn=lambda k: k,
        compute_cost_fn=lambda *a, **kw: 0,
        split_fn=lambda t: (t // 2, t // 2, 0),
        resolve_root_fn=lambda c, _d: c,
        resolve_subagent_fn=lambda *a: ("carbon", "default"),
        parent_model_map={}, main_mk="carbon", main_switch_date="", agent_target_map={}, display_tz=tz, bg_dir=None,
    )
    assert burns["google"]["burn_5h"]["steps"] == 120 and burns["google"]["burn_5h"]["window_source"] == "reset_window"
    assert burns["google"]["burn_7d"]["steps"] == 420 and burns["google"]["burn_7d"]["cost_usd"] == 7.5

    bundle = {
        "period": {"label": "91d", "start_date": "2026-08-27", "end_date": "2026-11-25", "total_days": 91},
        "kpis": {"window_steps": 1200, "window_tool_calls": 400, "avg_daily_steps": 60, "active_days": 20, "total_conversations": 5, "total_subagents_spawned": 12, "window_tokens": 5000000, "window_cost_usd": 12.34, "tok_per_day": 250000, "cost_per_day_usd": 0.62},
        "quota_and_pools": quota_info,
        "code_health": {"version": {"installed": "4.3.0", "remote_latest": "4.3.0", "status": "up_to_date"}, "files_total": 10, "files_compliant": 10, "polyglot_total_symbols": 100},
        "wire_telemetry": {"pct_under_20kb": 100.0, "avg_inner_kb": 4.2, "max_inner_kb": 12.1, "total_calls": 10, "total_tokens": 5000, "client_breakdown": []},
        "heatmap_series": [], "sub_daily_series": [], "model_usage_vs_target": [], "top_workspaces": [], "subagent_list": [],
    }
    rich_out = ascii_rich.render_ascii_rich(bundle)
    assert "QUOTA & RESETS & POOL SPLIT" in rich_out
    assert "G 5h: 86% lft" in rich_out
    assert "P:Wk 82%" in rich_out and "G85/15" in rich_out
    for ln in rich_out.splitlines():
        assert len(ln) == 76, f"Rich box line not 76 cols ({len(ln)}): {ln!r}"

    from agy_nexus.model_pricing import get_pool_target_split
    s20 = get_pool_target_split("ultra-20x")
    s5 = get_pool_target_split("ultra-5x")
    assert s20["google_target_pct"] == 90.0 and s20["partner_target_pct"] == 10.0 and s20["label"] == "90/10"
    assert s5["google_target_pct"] == 75.0 and s5["partner_target_pct"] == 25.0 and s5["label"] == "75/25"


_WAVE5_UI_PROBE_CJS = """
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

function noop() {}
const kpiGrid = { innerHTML: "" }, liveQuotaCard = { innerHTML: "", attrs: {}, setAttribute(k, v) { this.attrs[k] = String(v); } }, modelTbody = { innerHTML: "", querySelectorAll: () => [] };
const heatHost = {
  _html: "", clientWidth: 1360, dataset: {},
  set innerHTML(v) { this._html = v; },
  get innerHTML() { return this._html; },
  querySelector: () => null,
};
const ctx = {
  window: { innerWidth: 1440, AgyV9: {} },
  document: {
    documentElement: { getAttribute: () => "white" },
    addEventListener: noop,
    querySelector: () => null,
    getElementById: (id) => ({
      v9HeatHost: heatHost, v9KpiGrid: kpiGrid, v9LiveQuotaCard: liveQuotaCard, v9ModelTableBody: modelTbody,
      v9HeatInspect: { innerHTML: "", textContent: "" },
      v9HeatSummary: { textContent: "" },
      v9HeatWeeksBtn: { dataset: {}, classList: { toggle: noop }, addEventListener: noop, textContent: "" },
    }[id] || null),
  },
  setTimeout, clearTimeout, Date, Math, Number, String, Array, Object, Set, Map, JSON, RegExp, Intl,
};
ctx.window.AgyV9 = {
  state: { metric: "steps", theme: "white", heatWeeks: 53, heatPinned: false, heatSelectedDate: "", heatPeriodKey: "" },
  escHtml: (s) => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;"),
  fmtNum: (n) => Math.round(Number(n || 0)).toLocaleString("en-US"),
  fmtUsd: (n) => `$${Number(n || 0).toFixed(2)}`, getSeriesColor: () => "#2563eb",
};
vm.runInNewContext(fs.readFileSync("web/v9/v9_spark_bars.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_quota_cards.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_pacer_math.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_burndown.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_budget_limits.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_live_quota.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_heatmap.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_workload_tables.js", "utf-8"), ctx);
vm.runInNewContext(fs.readFileSync("web/v9/v9_analytics.js", "utf-8"), ctx);

const HM = ctx.window.AgyV9.Heatmap;
const AN = ctx.window.AgyV9.Analytics;

const g1440 = HM.resolveGridGeometry(53, { clientWidth: 1360 });
assert.strictEqual(g1440.cellPx, 18);
assert.strictEqual(g1440.gapPx, 4);
assert.strictEqual(g1440.gridH, 150);
const g1440Pinned = HM.resolveGridGeometry(53, { clientWidth: 1100 });
assert.strictEqual(g1440Pinned.cellPx, 16);
assert.strictEqual(g1440Pinned.gapPx, 3);

ctx.window.innerWidth = 900;
const g900 = HM.resolveGridGeometry(53, { clientWidth: 840 });
assert.strictEqual(g900.cellPx, 13);
assert.strictEqual(g900.gapPx, 3);

ctx.window.innerWidth = 390;
const g390 = HM.resolveGridGeometry(26, { clientWidth: 360 });
assert.strictEqual(g390.cellPx, 11);
assert.strictEqual(g390.gapPx, 3);

ctx.window.innerWidth = 1440;
const series = [];
const start = new Date(Date.UTC(2025, 10, 24));
for (let i = 0; i < 371; i++) {
  const d = new Date(start.getTime() + i * 86400000);
  const iso = d.toISOString().slice(0, 10);
  const future = iso > "2026-11-25";
  series.push({ date: iso, weekday: i % 7, steps: future ? 0 : 800, tokens: 100000, cost_usd: 1.5, future, in_window: !future && iso >= "2026-11-01" });
}
const { cols } = HM.buildWeeksMatrix(series, 53);
const labels = HM.buildMonthLabels(cols);
assert.strictEqual(labels[49], "Nov");
assert.strictEqual(labels[48], "");
const dPath = HM.buildMonthDividerPath(cols, g1440.cellPx, g1440.gapPx);
assert.ok(dPath.includes("M") && dPath.includes("L"));
const segCoords = Array.from(dPath.matchAll(/[ML]([0-9.]+) ([0-9.]+)/g)).map((m) => [Number(m[1]), Number(m[2])]);
assert.ok(segCoords.length >= 20, "Expected stepped month divider coordinates");
const halfGap = g1440.gapPx / 2;
const expectHalf = Math.abs((halfGap % 1) - 0.5) < 1e-6;
for (const [x, y] of segCoords) {
  const xHalf = Math.abs((x % 1) - 0.5) < 1e-6;
  const yHalf = Math.abs((y % 1) - 0.5) < 1e-6;
  assert.ok(xHalf || Number.isInteger(x), `Unexpected x coordinate ${x}`);
  assert.ok(yHalf || Number.isInteger(y), `Unexpected y coordinate ${y}`);
  if (x > 0 && x < g1440.gridW) {
    assert.ok(
      expectHalf ? xHalf : (Number.isInteger(x) && (x + halfGap) % g1440.pitch === 0),
      `Inner divider x=${x} must snap to gutter center`,
    );
  }
}
HM.renderHeatmap({ period: { key: "current_month", start_date: "2026-11-01", end_date: "2026-11-25" }, heatmap_series: series });
assert.ok(!heatHost.innerHTML.includes("has-month-left"));
assert.ok(!heatHost.innerHTML.includes("Upcoming calendar day"));
assert.ok(heatHost.innerHTML.includes(`style="inset-inline-start:${49 * g1440.pitch}px">Nov</span>`));
assert.ok(heatHost.innerHTML.includes(`viewBox="0 0 ${g1440.gridW} ${g1440.gridH}"`));
assert.ok(heatHost.innerHTML.includes(`--v9-heat-cell:${g1440.cellPx}px;--v9-heat-gap:${g1440.gapPx}px`));

const sampleModels20x = [
  { model_key: "carbon", label: "Gemini 4 Carbon", pool: "Google 20x", pool_key: "google", actual_calls: 900, actual_pct: 90.0, est_tokens: 9000000, est_cost_usd: 10.0, target_pct: 90.0, last_24h_steps: 90, last_24h_tokens: 900000, last_24h_cost_usd: 1.0 },
  { model_key: "claude_sonnet_5_5", label: "Claude Sonnet 5.5", pool: "Partner 1x", pool_key: "claude", actual_calls: 100, actual_pct: 10.0, est_tokens: 1000000, est_cost_usd: 10.0, target_pct: 10.0, last_24h_steps: 10, last_24h_tokens: 100000, last_24h_cost_usd: 4.0 },
];
const future5h = new Date(Date.now() + 10080000).toISOString(); // 2h48m left -> 44% clk
const futureWk = new Date(Date.now() + 352512000).toISOString(); // 41.7% wk clk
const bundleCoolAndWarm = {
  period: { total_days: 30 },
  kpis: { active_days: 10, window_steps: 1000, window_tokens: 10000000, window_cost_usd: 20.0 },
  quota_and_pools: {
    active_tier_profile: "ultra-20x",
    active_mainchat_model: { model_key: "carbon", label: "Gemini 4 Carbon" },
    tier_target_split: { google_target_pct: 90.0, partner_target_pct: 10.0, label: "90/10" },
    live_quota: { state: "LIVE", ls_alive: true, is_fresh: true, snapshot_age_seconds: 5 },
    pools: {
      google: {
        status: "HEALTHY", call_share_pct: 90.0, total_429_count: 0,
        bucket_5h: { window: "5h", window_seconds: 18000, used_pct: 15.0, remaining_pct: 85.0, has_active_reset: true, reset_time: future5h },
        bucket_weekly: { window: "weekly", window_seconds: 604800, used_pct: 47.3, remaining_pct: 52.7, has_active_reset: true, reset_time: futureWk },
        burn_5h: { steps: 120, tokens: 900000, cost_usd: 3.2 },
        burn_7d: { steps: 1500, tokens: 12000000, cost_usd: 42.1 },
      },
      claude: {
        status: "HEALTHY", call_share_pct: 10.0, total_429_count: 0,
        bucket_5h: { window: "5h", window_seconds: 18000, used_pct: 0.0, remaining_pct: 100.0, has_active_reset: false },
        bucket_weekly: { window: "weekly", window_seconds: 604800, used_pct: 0.0, remaining_pct: 100.0, has_active_reset: true, reset_time: futureWk },
        burn_5h: { steps: 0, tokens: 0, cost_usd: 0.0 },
        burn_7d: { steps: 0, tokens: 0, cost_usd: 0.0 },
      },
    },
  },
  model_usage_vs_target: sampleModels20x,
  pool_split_recent: {
    live: true,
    "5h": { steps: { google_pct: 92, partner_pct: 8 }, tokens: { google_pct: 91, partner_pct: 9 }, cost: { google_pct: 64, partner_pct: 36 } },
    "7d": { steps: { google_pct: 90, partner_pct: 10 }, tokens: { google_pct: 88, partner_pct: 12 }, cost: { google_pct: 58, partner_pct: 42 } },
  },
};
const QC = ctx.window.AgyV9.QuotaCards;
const LQ = ctx.window.AgyV9.LiveQuota;
const assertNoLegacyPacing = (html) => { assert.ok(!html.includes("Quota Pacing") && !html.includes("ON PACE") && !html.includes(">WARM<") && !html.includes(">HOT<"), "Legacy Quota Pacing text leaked"); };
ctx.window.AgyV9.state.metric = "steps";
AN.renderAnalytics(bundleCoolAndWarm, noop, {});
LQ.render(bundleCoolAndWarm);
assert.strictEqual((kpiGrid.innerHTML.match(/class="[^"]*v9-kpi-card[^"]*"/g) || []).length, 4, "Row 1 KPI grid must render 4 summary tiles");
assert.ok(kpiGrid.innerHTML.includes("Steps and Tools") && kpiGrid.innerHTML.includes("Tokens and Cache") && kpiGrid.innerHTML.includes("Live Pool Headroom") && kpiGrid.innerHTML.includes("Active IDE Model"), "4-tile summary headers present");
assert.ok(!kpiGrid.innerHTML.includes("Quota &amp; Resets") && !kpiGrid.innerHTML.includes("Pool Split") && !kpiGrid.innerHTML.includes("API Retail Equivalent"), "Quota & Resets, Pool Split, and API Retail Equivalent must not appear in Analytics Row 1 KPI grid");
const headroomTileHtml = kpiGrid.innerHTML.split('data-tile="headroom"')[1].split('data-tile="use_in_ide"')[0];
const ideTileHtml = kpiGrid.innerHTML.split('data-tile="use_in_ide"')[1];
assert.ok(headroomTileHtml.includes("Live Pool Headroom") && headroomTileHtml.includes("Gemini 53%") && headroomTileHtml.includes("Partner 100%") && headroomTileHtml.includes(">OK<"));
assert.ok(kpiGrid.innerHTML.includes('id="v9UseInIdeCard"') && ideTileHtml.includes("Active IDE Model") && ideTileHtml.includes("Gemini 4 Carbon") && ideTileHtml.includes("Gemini IDE Pool"));
assert.ok(!ideTileHtml.includes("Launch Card") && !ideTileHtml.includes("v9UseInIdeBtn") && !ideTileHtml.includes("v9UseInIdePopover"));
assert.ok(liveQuotaCard.innerHTML.includes("Live Quota &amp; Burndown") && !liveQuotaCard.innerHTML.includes("v9LiveQuotaStatus") && !liveQuotaCard.innerHTML.includes(">OK<"));
assert.ok(!liveQuotaCard.innerHTML.includes("v9-qr-prog") && liveQuotaCard.attrs["data-state"] === "nominal");
assert.ok(liveQuotaCard.innerHTML.includes("5-Hour Pacer") && liveQuotaCard.innerHTML.includes("7-Day Pacer"));
assert.ok(liveQuotaCard.innerHTML.includes("v9-pacer-legend") && liveQuotaCard.innerHTML.includes("Actual") && liveQuotaCard.innerHTML.includes("Active Avg") && liveQuotaCard.innerHTML.includes("Expected"));
assert.ok(!liveQuotaCard.innerHTML.includes("v9-pacer-exp-chip") && !liveQuotaCard.innerHTML.includes("v9-pacer-bars") && !liveQuotaCard.innerHTML.includes("v9-pacer-track") && !liveQuotaCard.innerHTML.includes("v9PacerStatus"));
assert.strictEqual((liveQuotaCard.innerHTML.match(/class="v9-pacer-svg"/g) || []).length, 2);
assert.ok(liveQuotaCard.innerHTML.includes("Gemini Pool") && liveQuotaCard.innerHTML.includes("53%") && liveQuotaCard.innerHTML.includes("Partner Pool") && liveQuotaCard.innerHTML.includes("100%"));
const pacer5Cool = ctx.window.AgyV9.PacerMath.computeWindowProjection("5h", null, bundleCoolAndWarm, "steps");
assert.strictEqual(pacer5Cool.pools.google.curRem, 85);
assert.ok(pacer5Cool.pools.partner.curRem === 100 && pacer5Cool.pools.partner.isStandby === true);
assert.ok(/data-col="calls"[^>]*>100</.test(modelTbody.innerHTML) && /data-col="steps"[^>]*>100</.test(modelTbody.innerHTML) && !modelTbody.innerHTML.includes('data-col="cost"') && !modelTbody.innerHTML.includes('data-col="pool"') && !modelTbody.innerHTML.includes("Partner 1x"));
ctx.window.AgyV9.state.metric = "tokens";
AN.renderAnalytics(bundleCoolAndWarm, noop, {});
assert.ok(/data-col="calls"[^>]*>100</.test(modelTbody.innerHTML) && /data-col="tokens"[^>]*>1,000,000</.test(modelTbody.innerHTML));
ctx.window.AgyV9.state.metric = "steps";
const bStandby = JSON.parse(JSON.stringify(bundleCoolAndWarm)); bStandby.quota_and_pools.pools.claude.bucket_weekly.has_active_reset = false;
bStandby.pool_split_recent.live = false;
AN.renderKpiCards(bStandby);
LQ.render(bStandby);
assert.ok(!kpiGrid.innerHTML.includes("Pool Split") && kpiGrid.innerHTML.includes('data-tile="use_in_ide"'), "Standby render must preserve Use in IDE tile without Pool Split");
assert.strictEqual((liveQuotaCard.innerHTML.match(/class="v9-pacer-svg"/g) || []).length, 2);
assert.strictEqual(ctx.window.AgyV9.PacerMath.computeWindowProjection("7d", null, bStandby, "steps").pools.partner.curRem, 100);
assert.ok(liveQuotaCard.innerHTML.includes("Partner Pool") && liveQuotaCard.innerHTML.includes("100% \u00b7 Standby"), "Standby render must display 100% · Standby footer pill");
assertNoLegacyPacing(kpiGrid.innerHTML + liveQuotaCard.innerHTML);

ctx.window.AgyV9.state.metric = "cost";
AN.renderKpiCards(bundleCoolAndWarm);
assert.ok(kpiGrid.innerHTML.includes('data-tile="headroom" data-state="nominal"') && kpiGrid.innerHTML.includes('data-tile="use_in_ide"') && !kpiGrid.innerHTML.includes("Pool Split") && !kpiGrid.innerHTML.includes("API Retail Equivalent"), "Cost metric must preserve Live Pool Headroom and Use in IDE without API Retail Equivalent");

ctx.window.AgyV9.state.metric = "steps";
const bundlePartnerActive = JSON.parse(JSON.stringify(bundleCoolAndWarm));
bundlePartnerActive.quota_and_pools.active_tier_profile = "ultra-5x";
bundlePartnerActive.quota_and_pools.tier_target_split = { google_target_pct: 75.0, partner_target_pct: 25.0, label: "75/25" };
bundlePartnerActive.model_usage_vs_target = [
  Object.assign({}, sampleModels20x[0], { target_pct: 75.0 }),
  Object.assign({}, sampleModels20x[1], { target_pct: 25.0 }),
];
bundlePartnerActive.run_advisor = {
  recommended_setup: { model: "claude_sonnet_5_5", pool: "Partner", ide_mode: "Plan", branch: "develop" },
  launch_card: "**Session & Branch:** Open a New IDE Chat · Keep Worktree OFF · `develop`\\n**Model & Mode:** Claude Sonnet 5.5 · Plan · hydrogen-surgeon\\n**Quota Pools:** Google 80% wk · Partner 82% wk · Staged IDE Build\\n**Prompt:** `Run handoff p-01`",
};
bundlePartnerActive.quota_and_pools.pools.google.bucket_weekly.used_pct = 20.0;
bundlePartnerActive.quota_and_pools.pools.google.bucket_weekly.remaining_pct = 80.0;
bundlePartnerActive.quota_and_pools.pools.claude.bucket_weekly.used_pct = 18.5;
bundlePartnerActive.quota_and_pools.pools.claude.bucket_weekly.remaining_pct = 81.5;
AN.renderKpiCards(bundlePartnerActive);
LQ.render(bundlePartnerActive);
assert.ok(kpiGrid.innerHTML.includes('data-tile="use_in_ide"') && !kpiGrid.innerHTML.includes("data-schema-warn") && !kpiGrid.innerHTML.includes("&gt;50K MCP"));
assert.ok(kpiGrid.innerHTML.includes("Claude Sonnet 5.5") && kpiGrid.innerHTML.includes("Partner IDE Pool"));
assert.ok(QC.buildUseInIdeModel(bundlePartnerActive, false).launchCard.includes("Session & Branch"));
assert.ok(liveQuotaCard.innerHTML.includes("Live Quota &amp; Burndown") && !liveQuotaCard.innerHTML.includes("v9LiveQuotaStatus") && kpiGrid.innerHTML.includes(">OK<") && kpiGrid.innerHTML.includes("Partner 82%"));
assert.strictEqual(ctx.window.AgyV9.PacerMath.computeWindowProjection("7d", null, bundlePartnerActive, "steps").pools.partner.curRem, 81.5);
assertNoLegacyPacing(kpiGrid.innerHTML + liveQuotaCard.innerHTML);

const bundleLow = JSON.parse(JSON.stringify(bundleCoolAndWarm));
bundleLow.quota_and_pools.pools.google.bucket_5h.used_pct = 78.0;
bundleLow.quota_and_pools.pools.google.bucket_5h.remaining_pct = 22.0;
LQ.render(bundleLow);
assert.ok(liveQuotaCard.innerHTML.includes("Live Quota &amp; Burndown") && liveQuotaCard.attrs["data-state"] === "warn" && QC.computeOverallQuotaStatus(bundleLow).pillHtml === "LOW LEFT");
assertNoLegacyPacing(liveQuotaCard.innerHTML);

const bundleLow18 = JSON.parse(JSON.stringify(bundleCoolAndWarm));
bundleLow18.quota_and_pools.pools.google.bucket_5h.used_pct = 82.0;
bundleLow18.quota_and_pools.pools.google.bucket_5h.remaining_pct = 18.0;
LQ.render(bundleLow18);
assert.ok(!liveQuotaCard.innerHTML.includes("NEAR LIMIT") && liveQuotaCard.attrs["data-state"] === "warn" && liveQuotaCard.innerHTML.includes("#B91C1C"));
assertNoLegacyPacing(liveQuotaCard.innerHTML);

const bundleNear = JSON.parse(JSON.stringify(bundleCoolAndWarm));
bundleNear.quota_and_pools.pools.google.bucket_5h.used_pct = 94.0;
bundleNear.quota_and_pools.pools.google.bucket_5h.remaining_pct = 6.0;
LQ.render(bundleNear);
assert.ok(!liveQuotaCard.innerHTML.includes("NEAR LIMIT") && liveQuotaCard.attrs["data-state"] === "warn" && liveQuotaCard.innerHTML.includes("#B91C1C"));
assertNoLegacyPacing(liveQuotaCard.innerHTML);

const bundleCachedOff = JSON.parse(JSON.stringify(bundleCoolAndWarm));
bundleCachedOff.quota_and_pools.live_quota = { state: "IDE_OFFLINE", ls_alive: false, is_fresh: false, snapshot_age_seconds: null };
LQ.render(bundleCachedOff);
assert.ok(!liveQuotaCard.innerHTML.includes("· offline"), "Must never append '· offline' when snapshot_age_seconds is null");
assert.ok(liveQuotaCard.innerHTML.includes("v9-pacer-panel is-dimmed"));

const bundleOfflineNoSamples = {
  period: { total_days: 30 }, kpis: {},
  quota_and_pools: { live_quota: { state: "IDE_OFFLINE", ls_alive: false }, pools: { google: { status: "HEALTHY", call_share_pct: 90 }, claude: { status: "HEALTHY", call_share_pct: 10 } } },
  model_usage_vs_target: [],
};
LQ.render(bundleOfflineNoSamples);
assert.ok(liveQuotaCard.innerHTML.includes("Live Quota &amp; Burndown") && liveQuotaCard.innerHTML.includes("IDE offline") && !liveQuotaCard.innerHTML.includes("No active cycle samples") && QC.computeOverallQuotaStatus(bundleOfflineNoSamples).pillAria === "IDE OFFLINE");
console.log("V409_WAVE5_UI_OK");
"""


def test_wave5_heatmap_svg_dividers_and_kpi_quota_dom(tmp_path: Path) -> None:
    """Verify SVG stepped divider geometry, future-cell clipping, Monday headers, 4-tile Use in IDE & Live Quota KPIs, and demo countdown shift."""
    probe = tmp_path / "wave5_ui_probe.cjs"
    probe.write_text(_WAVE5_UI_PROBE_CJS, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "V409_WAVE5_UI_OK" in proc.stdout


def test_wave5_malformed_ls_values_and_demo_sanitizer_budget() -> None:
    """Verify malformed LS credit/non-dict shapes fail closed safely and demo files obey <=500L budgets."""
    bad = ls_quota_probe.sanitize_ls_responses(
        {
            "userStatus": {
                "userTier": {"availableCredits": [{"creditAmount": "NaN"}, {"creditAmount": "bad"}]},
                "planStatus": {"availablePromptCredits": "not-an-int", "availableFlowCredits": True},
                "cascadeModelConfigData": "not-a-dict",
            }
        },
        {"groups": [{"displayName": "Gemini Models", "buckets": [{"window": "5h", "remainingFraction": "NaN"}]}]},
        now_epoch=1795600000.0,
    )
    assert bad["user_tier"]["available_credits"] == 0
    assert bad["plan_status"]["available_prompt_credits"] == 0 and bad["plan_status"]["available_flow_credits"] == 0
    assert bad["pools"]["google"]["bucket_5h"]["used_pct"] == 0.0

    sanitized = build_github_showcase.sanitize_demo_quota_and_pools({
        "active_tier_profile": "ultra-20x", "secret_host_Leak": "expanse.lan",
        "active_mainchat_model": {"model_key": "carbon", "label": "Gemini 4 Carbon", "secret": "drop"},
        "pools": {"google": {"call_share_pct": 88.2, "bucket_5h": {"used_pct": 9.5, "reset_time": "2026-11-25T15:00:00Z"}}},
    }, [])
    raw_dump = json.dumps(sanitized)
    assert "secret_host_Leak" not in raw_dump and "expanse.lan" not in raw_dump and "drop" not in raw_dump
    assert "2026-11-25T15:00:00Z" not in raw_dump
    assert sanitized["pools"]["google"]["bucket_5h"]["offset_seconds"] == 10320
    assert sanitized["tier_target_split"]["label"] == "90/10"
    assert sanitized["pools"]["google"]["bucket_5h"]["window_seconds"] == 18000

    for rel in ("v9_analytics.css", "v9_quota_cards.css", "v9_live_quota.css", "v9_shell.css", "v9_heatmap.js", "v9_quota_cards.js", "v9_live_quota.js", "v9_budget_limits.js", "v9_demo_quota.js", "v9_analytics.js", "v9_demo_adapter.js", "v9_app.js"):
        p = WEB_V9 / rel
        lines = p.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500L ({len(lines)})"
        assert "!important" not in p.read_text(encoding="utf-8"), f"!important found in {rel}"

    an_css = (WEB_V9 / "v9_analytics.css").read_text(encoding="utf-8")
    assert "stroke-width: 1; stroke-linecap: butt; stroke-linejoin: miter;" in an_css
    assert "outline: 2px solid Highlight; outline-offset: -2px;" in an_css
    assert ":is(.v9-card, .va-card):has(#v9HeatHost)" in an_css
    assert "--v9-heat-cell: 16px; --v9-heat-gap: 3px;" in an_css
    assert "--v9-heat-cell: 11px; --v9-heat-gap: 3px;" in an_css
    assert "window.innerWidth <= 560" not in (WEB_V9 / "v9_app.js").read_text(encoding="utf-8")
    assert "V9.Heatmap?.reset" in (WEB_V9 / "v9_app.js").read_text(encoding="utf-8")
    assert "function reset()" in (WEB_V9 / "v9_heatmap.js").read_text(encoding="utf-8")

    # Zero-activity window must yield 0/0 split (never 0/100), and falsy 0.0 partner share must stay 0.0 in showcase sanitizer
    zero_lines = ascii_rich._format_rich_quota_lines(
        {"live_quota": {"is_fresh": False, "state": "IDE_OFFLINE"}, "pools": {"google": {}, "claude": {}}},
        [{"pool_key": "google", "actual_pct": 0.0, "target_pct": 90.0}, {"pool_key": "claude", "actual_pct": 0.0, "target_pct": 10.0}],
        1795600000.0,
    )
    assert "Split   0/0 %" in zero_lines[0], zero_lines
    zero_demo = build_github_showcase.sanitize_demo_quota_and_pools(
        {"pools": {"google": {"call_share_pct": 100.0}, "claude": {"call_share_pct": 0.0}}}, []
    )
    assert zero_demo["pools"]["claude"]["call_share_pct"] == 0.0

    # Unmapped private repo names and titles must fail closed in ShowcaseDepersonalizer
    import export_depersonalized_showcase as eds
    dp = eds.ShowcaseDepersonalizer()
    p_alias = dp.alias_project_name("priv-id", "Ultra Secret Internal Project", "ultra-secret-internal-repo")
    t_alias = dp.alias_title("Secret Internal Milestone Title", "telemetry-ingestor", "k-priv")
    assert "Secret" not in p_alias and "Ultra" not in p_alias
    assert "Secret" not in t_alias and "Milestone" not in t_alias
    for py_p in (SRC_DIR / "agy_nexus" / "ls_quota_probe.py", SRC_DIR / "agy_nexus" / "stats.py", SRC_DIR / "agy_nexus" / "ascii_rich.py", SCRIPTS_DIR / "export_depersonalized_showcase.py", SCRIPTS_DIR / "build_github_showcase.py"):
        assert len(py_p.read_text(encoding="utf-8").splitlines()) <= 500, f"{py_p.name} > 500L"
