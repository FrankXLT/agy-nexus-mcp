/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Snapshot Demo Adapter (Uses DEMO_SNAPSHOT & Existing Static Thumbs Only) */
(() => {
  const V9 = window.AgyV9;
  const cloneJson = (obj) => JSON.parse(JSON.stringify(obj));
  const SNAP_SPECS = {
    "month:to_date": { key: "current_month", canPrev: true, canNext: false }, "month:rolling": { key: "last_30d", canPrev: false, canNext: false },
    "quarter:to_date": { key: "qtd", canPrev: false, canNext: false }, "quarter:rolling": { key: "last_90d", canPrev: false, canNext: false },
    "year:to_date": { key: "ytd", canPrev: false, canNext: false }, "year:rolling": { key: "last_year", canPrev: false, canNext: false },
  };
  function resolveDemoSnapshotSpec(timeframe, mode, offset) {
    const tf = timeframe || "month", hm = mode || "to_date";
    if (tf === "month" && hm === "to_date" && Number(offset || 0) < 0) return { key: "last_month", canPrev: false, canNext: true };
    return SNAP_SPECS[`${tf}:${hm}`] || { key: "current_month", canPrev: false, canNext: false };
  }
  const isPresetAvailable = (timeframe, mode) => Boolean(window.DEMO_SNAPSHOT?.bundles?.[resolveDemoSnapshotSpec(timeframe, mode, 0).key]);

  function buildDemoBurndownPoints(el, rem, prevRem, winSec, resetIso) {
    const r = Number(Math.max(0, Math.min(100, rem)).toFixed(1)), e = Number(Math.max(0, Math.min(100, el)).toFixed(1));
    const endMs = resetIso ? Date.parse(resetIso) - ((100 - e) / 100) * winSec * 1000 : Date.now();
    const isoAt = (pEl) => new Date(endMs - ((e - pEl) / 100) * winSec * 1000).toISOString();
    if (e <= 0.1) return [{ ts: isoAt(0), elapsed_pct: 0, remaining_pct: r >= 99.9 ? 100 : r }];
    if (r >= 99.9 || (e > 5 && r >= 99.5)) return [{ ts: isoAt(e), elapsed_pct: e, remaining_pct: r }];
    const rawPv = prevRem != null && Number.isFinite(Number(prevRem)) ? Math.max(r, Math.min(100, Number(prevRem))) : r + (100 - r) * 0.22;
    const pv = 100 - rawPv < (100 - r) * 0.2 ? r + (100 - r) * 0.25 : rawPv;
    const x0 = e <= 5 ? 0 : Math.max(0, e * 0.15), y0 = e <= 5 ? 100 : pv + (100 - pv) * 0.85, span = e - x0;
    return [[x0, y0], [x0 + span * 0.25, pv + (100 - pv) * 0.62], [x0 + span * 0.54, pv + (100 - pv) * 0.3], [x0 + span * 0.82, pv], [e, r]].map(([px, py]) => ({
      ts: isoAt(Number(px.toFixed(1))), elapsed_pct: Number(px.toFixed(1)), remaining_pct: Number(Math.max(r, Math.min(100, py)).toFixed(1)),
    }));
  }

  function enrichDemoQuotaAndBurndown(bundle) {
    const qp = bundle && bundle.quota_and_pools;
    if (!qp || !qp.pools) return;
    const specs = [
      ["google", "bucket_5h", "5h", 18000, "cobalt", "Gemini 5h", 8.4],
      ["google", "bucket_weekly", "7d", 604800, "cerulean", "Gemini 7d", 6.8],
      ["claude", "bucket_5h", "5h", 18000, "vermilion", "Partner 5h", 5.2],
      ["claude", "bucket_weekly", "7d", 604800, "gold", "Partner 7d", 4.6],
    ];
    const bdWin = { "5h": [], "7d": [] };
    specs.forEach(([pk, bkKey, winKey, defSec, hueKey, label, defDelta]) => {
      const bkt = qp.pools[pk] && qp.pools[pk][bkKey];
      if (!bkt) return;
      const winSec = Number(bkt.window_seconds || defSec);
      bkt.window_seconds = winSec;
      if (bkt.has_active_reset && bkt.offset_seconds) {
        bkt.reset_time = new Date(Date.now() + Number(bkt.offset_seconds) * 1000).toISOString();
        bkt.elapsed_pct = Number((((winSec - Math.max(0, Math.min(winSec, Number(bkt.offset_seconds)))) / winSec) * 100).toFixed(1));
      } else if (!bkt.has_active_reset) bkt.elapsed_pct = 0;
      const rem = bkt.remaining_pct != null ? Number(bkt.remaining_pct) : Number((100 - Number(bkt.used_pct || 0)).toFixed(1));
      bkt.remaining_pct = Number(Math.max(0, Math.min(100, rem)).toFixed(1));
      if (bkt.previous_remaining_pct == null) {
        bkt.previous_remaining_pct = bkt.remaining_pct < 99.9 ? Number(Math.min(100, bkt.remaining_pct + defDelta).toFixed(1)) : bkt.remaining_pct;
      }
      const pts = buildDemoBurndownPoints(bkt.elapsed_pct || 0, bkt.remaining_pct, bkt.previous_remaining_pct, winSec, bkt.reset_time);
      bdWin[winKey].push({
        id: `${pk}_${winKey}`, label, pool: pk, window: winKey, hue_key: hueKey,
        reset_time: bkt.reset_time || null, elapsed_pct: Number((bkt.elapsed_pct || 0).toFixed(1)),
        remaining_pct: bkt.remaining_pct, previous_remaining_pct: bkt.previous_remaining_pct,
        sample_count: pts.length, points: pts, convergence_target: [100.0, 0.0],
      });
    });
    const exBd = qp.burndown && qp.burndown.windows;
    if (!(exBd && ((exBd["5h"] && exBd["5h"].length) || (exBd["7d"] && exBd["7d"].length)))) {
      qp.burndown = {
        schema_version: 1, windows: bdWin,
        palette_contract: { google: ["cobalt", "amethyst", "cerulean", "viridian"], claude: ["vermilion", "gold", "crimson"] },
      };
    }
  }

  function ensureDemoCalibratorAlerts(bundle) {
    const uc = bundle.usage_calibrator && typeof bundle.usage_calibrator === "object"
      ? bundle.usage_calibrator
      : (bundle.usage_calibrator = { schema_version: 1, clean_seam_steps: 320 });
    const existing = Array.isArray(uc.alerts) ? uc.alerts : [];
    uc.alerts = existing.length ? existing.map((al, i) => {
      const code = String((al && al.code) || "MODEL_SUNSET").trim();
      const cycle_key = String((al && (al.cycle_key || al.sunset_date || al.reset_time)) || `demo:${code.toLowerCase()}:${i + 1}`).trim();
      return Object.assign({}, al, { code, cycle_key });
    }) : [{
      code: "MODEL_SUNSET", severity: "WARNING", title: "Model sunset notice for Gemini 3.8 Flash",
      summary: "Gemini 3.8 Flash sunsets on 2026-11-30 -> Gemini 4 Hydrogen",
      recommended_action: "Migrate flash-scout and flash-surgeon targets to Gemini 4 Hydrogen before 2026-11-30.",
      affected_models: ["flash_3_8"], replacements: ["hydrogen"], sunset_date: "2026-11-30", cycle_key: "flash_3_8:2026-11-30",
    }];
    uc.alert_count = uc.alerts.length;
  }

  const cleanDemoPool = (p) => { const s = String(p || "").trim(); return /^partner\b/i.test(s) ? "Partner" : (/^google\b/i.test(s) ? "Google" : s); };
  const RO_SUBAGENTS = new Set(["flash-scout", "flash-auditor", "argon-sentinel", "carbon-sentinel", "claude-sentinel", "argon-architect", "pool-failover"]);

  const ZERO_EFF_RS = { edit_ops: 0, unique_files_edited: 0, rework_loops: 0, read_bytes: 0, gross_edited_lines: 0, surviving_edited_lines: 0, sessions_with_edits: 0, rework_rate_pct: null, first_pass_clean_pct: null, edits_per_file: null, read_kb_per_edit: null, code_survival_pct: null, has_survival_data: true };

  function ensureDemoEfficiencyData(bundle) {
    if (!bundle) return;
    const numOk = (v) => v != null && Number.isFinite(Number(v)), k = bundle.kpis || {}, def = (o, key, val) => { if (!numOk(o[key])) o[key] = val; };
    const fillRwEff = (o, cDef, eDef, rDef) => {
      def(o, "first_pass_clean_pct", cDef); def(o, "edits_per_file", eDef); def(o, "read_kb_per_edit", rDef);
      def(o, "unique_files_edited", Math.max(1, Math.round(o.edit_ops / Math.max(0.5, o.edits_per_file))));
      def(o, "rework_loops", Math.round(o.edit_ops * ((100 - o.first_pass_clean_pct) / 100))); def(o, "read_bytes", Math.round(o.edit_ops * o.read_kb_per_edit * 1024));
    };
    const steps = Number(k.window_steps || k.period_steps || 0), tCalls = Number(k.window_tool_calls || (steps > 0 ? Math.round(steps * 0.62) : 0));
    const rs = (bundle.rework_summary && typeof bundle.rework_summary === "object") ? bundle.rework_summary : (bundle.rework_summary = {});
    def(rs, "edit_ops", steps > 0 ? Math.max(1, Math.round(tCalls * 0.24)) : 0);
    const failed = numOk(rs.failed_tool_steps) ? Number(rs.failed_tool_steps) : (tCalls > 0 ? Math.round(tCalls * 0.024) : 0);
    if (steps <= 0 || Number(rs.edit_ops) <= 0) {
      Object.assign(rs, ZERO_EFF_RS, { failed_tool_steps: steps > 0 ? failed : 0, tool_success_pct: tCalls > 0 ? Number((((tCalls - failed) / tCalls) * 100).toFixed(1)) : null });
    } else {
      def(rs, "unique_files_edited", Math.max(1, Math.round(rs.edit_ops / 1.48))); def(rs, "rework_loops", Math.round(rs.edit_ops * 0.216));
      def(rs, "read_bytes", Math.max(1024, Math.round(Math.max(1, Math.round(tCalls * 0.46)) * 16.4 * 1024))); def(rs, "failed_tool_steps", failed);
      def(rs, "gross_edited_lines", Math.max(1, Math.round(rs.edit_ops * 28))); def(rs, "surviving_edited_lines", Math.round(rs.gross_edited_lines * 0.846));
      def(rs, "sessions_with_edits", Math.max(1, Math.round((Number(k.total_conversations || 0) || Math.max(1, Math.round(rs.edit_ops / 10))) * 0.72)));
      def(rs, "rework_rate_pct", Number(((rs.rework_loops / rs.edit_ops) * 100).toFixed(1))); def(rs, "first_pass_clean_pct", Number((100 - rs.rework_rate_pct).toFixed(1)));
      def(rs, "edits_per_file", rs.unique_files_edited > 0 ? Number((rs.edit_ops / rs.unique_files_edited).toFixed(2)) : null);
      def(rs, "read_kb_per_edit", Number(((rs.read_bytes / 1024) / rs.edit_ops).toFixed(1)));
      def(rs, "code_survival_pct", rs.gross_edited_lines > 0 ? Number(((rs.surviving_edited_lines / rs.gross_edited_lines) * 100).toFixed(1)) : null);
      def(rs, "tool_success_pct", tCalls > 0 ? Number((((tCalls - rs.failed_tool_steps) / tCalls) * 100).toFixed(1)) : 100); rs.has_survival_data = true;
    }
    (Array.isArray(bundle.subagent_list) ? bundle.subagent_list : []).forEach((r, idx) => {
      if (!r) return;
      const roleKey = String(r.role || r.subagent || r.agent || r.name || r.id || "").toLowerCase();
      const isRo = r.is_read_only != null ? Boolean(r.is_read_only) : (r.role_mode ? String(r.role_mode).toUpperCase() === "RO" : RO_SUBAGENTS.has(roleKey));
      r.is_read_only = isRo; if (!r.role_mode) r.role_mode = isRo ? "RO" : "RW"; const rSteps = Number(r.steps || 0);
      if (isRo) { def(r, "read_kb_per_step", Number((18.5 + (idx % 4) * 3.2).toFixed(1))); def(r, "read_bytes", Math.round(Math.max(1, rSteps) * r.read_kb_per_step * 1024)); } else {
        def(r, "edit_ops", rSteps > 0 ? Math.max(1, Math.round(rSteps * 0.16)) : 0);
        if (r.edit_ops <= 0) Object.assign(r, { edit_ops: 0, unique_files_edited: 0, rework_loops: 0, read_bytes: 0, first_pass_clean_pct: null, edits_per_file: null, read_kb_per_edit: null });
        else fillRwEff(r, Number((81.5 - (idx % 4) * 2.1).toFixed(1)), Number((1.32 + (idx % 3) * 0.14).toFixed(2)), Number((34.2 + (idx % 4) * 4.6).toFixed(1)));
      }
    });
    (bundle.project_hierarchy && Array.isArray(bundle.project_hierarchy.top_projects) ? bundle.project_hierarchy.top_projects : []).forEach((p, idx) => {
      if (!p) return;
      const pSteps = p.window_steps != null ? Number(p.window_steps) : (p.total_steps != null ? Number(p.total_steps) : null);
      if (Boolean(p.is_idle) || (pSteps != null && pSteps <= 0) || (numOk(p.edit_ops) && Number(p.edit_ops) <= 0)) { Object.assign(p, ZERO_EFF_RS); return; }
      def(p, "edit_ops", Math.max(1, Math.round((pSteps || 100) * 0.15)));
      fillRwEff(p, Number((80.2 - (idx % 4) * 2.4).toFixed(1)), Number((1.38 + (idx % 3) * 0.16).toFixed(2)), Number((31.5 + (idx % 4) * 4.2).toFixed(1)));
      def(p, "code_survival_pct", Number((86.2 - (idx % 4) * 1.8).toFixed(1))); def(p, "gross_edited_lines", Math.max(1, Math.round(p.edit_ops * 28)));
      def(p, "surviving_edited_lines", Math.round(p.gross_edited_lines * (p.code_survival_pct / 100))); p.has_survival_data = true;
    });
  }

  function getDemoStatsBundle(timeframe, mode, offset) {
    const snap = window.DEMO_SNAPSHOT;
    if (!snap || !snap.bundles) return null;
    const spec = resolveDemoSnapshotSpec(timeframe, mode, offset);
    const raw = snap.bundles[spec.key] || snap.bundles.current_month || Object.values(snap.bundles)[0];
    if (!raw) return null;
    const bundle = cloneJson(raw);
    [bundle.model_usage_vs_target, bundle.model_balance].forEach((rows) => {
      if (Array.isArray(rows)) rows.forEach((m) => { if (m && m.pool != null) m.pool = cleanDemoPool(m.pool); });
    });
    enrichDemoQuotaAndBurndown(bundle);
    ensureDemoCalibratorAlerts(bundle);
    ensureDemoEfficiencyData(bundle);
    if (V9.DemoQuota && typeof V9.DemoQuota.decorate === "function") V9.DemoQuota.decorate(bundle);
    if (window.V9DemoRecent && typeof window.V9DemoRecent.decorate === "function") window.V9DemoRecent.decorate(bundle);
    if (!bundle.code_health && snap.code_health) bundle.code_health = cloneJson(snap.code_health);
    return bundle;
  }

  const getDemoBounds = (timeframe, mode, offset) => resolveDemoSnapshotSpec(timeframe, mode, offset);
  const getDemoWorkspaceTree = () => (window.DEMO_SNAPSHOT?.workspace_tree ? cloneJson(window.DEMO_SNAPSHOT.workspace_tree) : { ok: true, version: "4.4.0", queue: { staged_count: 0, tickets: [] }, projects: [] });
  const getDemoSessionBucket = (sessionId) => (V9.DemoDocs ? V9.DemoDocs.getDemoSessionBucket(sessionId, V9.state.wsTree || getDemoWorkspaceTree()) : Promise.resolve({ ok: true, conversation_id: sessionId || "demo-session", artifacts: [], uploads: [], visual_artifacts: [], repo_visual_assets: [] }));
  const getDemoDocFile = (relPath, bucket) => (V9.DemoDocs ? V9.DemoDocs.getDemoDocFile(relPath, bucket) : Promise.resolve({ ok: true, rel_path: relPath || "session-summary.md", content: "", raw_content: "", size: 0 }));

  function hierarchyProjects(h) {
    if (!h) return [];
    const other = Array.isArray(h.other_projects) ? h.other_projects : (h.other_projects && typeof h.other_projects === "object" ? [h.other_projects] : []);
    return [...(h.top_projects || []), ...other, ...(h.idle_projects || [])];
  }

  function enrichHierarchy(h) {
    if (!h) return;
    let total = 0, bestId = "", bestTs = -1;
    for (const p of hierarchyProjects(h)) {
      const list = p.sessions || [];
      total += list.length;
      for (const s of list) {
        if (!s.last_updated_ts && s.last_updated) { const parsed = Date.parse(s.last_updated); if (Number.isFinite(parsed)) s.last_updated_ts = parsed / 1000; }
        const ts = Number(s.last_updated_ts || 0);
        if (s.conversation_id && (!bestId || ts >= bestTs)) { bestTs = ts; bestId = s.conversation_id; }
      }
    }
    const snapProjs = (typeof window !== "undefined" && window.DEMO_SNAPSHOT?.workspace_tree?.projects) || [];
    const wsTotal = snapProjs.reduce((sum, p) => sum + ((p.sessions && p.sessions.length) || 0), 0);
    if (!h.total_sessions_count) h.total_sessions_count = wsTotal || total;
    if (!h.latest_session_id && bestId) h.latest_session_id = bestId;
  }

  function buildScopedProjectSeries(proj, dates) {
    const winStepsOf = (s) => Number(s && s.window_steps != null ? s.window_steps : (proj.is_idle ? 0 : (s && s.step_count) || 0));
    const list = [...(proj.sessions || [])].sort((a, b) => winStepsOf(b) - winStepsOf(a) || Number((b && b.step_count) || 0) - Number((a && a.step_count) || 0));
    const n = dates.length, keys = [], labels = {}, colors = {}, layers = {}, tokenLayers = {}, roster = [];
    const pTotal = list.reduce((acc, s) => acc + winStepsOf(s), 0) || 1;
    const pSeriesSteps = Array.isArray(proj.steps_series) ? proj.steps_series : [], pSeriesToks = Array.isArray(proj.tokens_series) ? proj.tokens_series : [];
    const overflowSteps = new Array(n).fill(0), overflowTok = new Array(n).fill(0);
    let otherCount = 0, activeIdx = 0;
    list.forEach((s, idx) => {
      const cid = s.conversation_id || `sess-${idx}`, steps = winStepsOf(s), isAct = steps > 0;
      const share = isAct ? Number(((steps / pTotal) * 100).toFixed(1)) : 0, slot = isAct ? (activeIdx < 11 ? activeIdx : 11) : 11;
      const tokens = Number(s.window_tokens != null ? s.window_tokens : (proj.is_idle ? 0 : (s.tokens || 0)));
      const costUsd = Number(s.window_cost_usd || 0), status = s.status || (s.is_running ? "RUNNING" : "IDLE");
      roster.push(Object.assign({}, s, {
        short_id: cid.slice(0, 8), share_pct: share, color_slot: slot, window_steps: steps,
        window_tokens: tokens, window_cost_usd: costUsd, status,
        is_retired: Boolean(s.is_retired) || String(status).toUpperCase() === "RETIRED",
      }));
      if (!isAct) return;
      const weight = steps / pTotal;
      const ss = Array.isArray(s.steps_series) && s.steps_series.length ? s.steps_series : pSeriesSteps.map((v) => Math.round(Number(v || 0) * weight));
      const ts = Array.isArray(s.tokens_series) && s.tokens_series.length ? s.tokens_series : pSeriesToks.map((v) => Math.round(Number(v || 0) * weight));
      if (activeIdx < 11) {
        keys.push(cid); labels[cid] = s.title || cid.slice(0, 8); colors[cid] = activeIdx;
        layers[cid] = Array.from({ length: n }, (_, i) => Number(ss[i] || 0));
        tokenLayers[cid] = Array.from({ length: n }, (_, i) => Number(ts[i] || 0));
      } else {
        otherCount += 1;
        for (let i = 0; i < n; i += 1) { overflowSteps[i] += Number(ss[i] || 0); overflowTok[i] += Number(ts[i] || 0); }
      }
      activeIdx += 1;
    });
    const { costLayers } = finalizeScopedSessionLayers(proj, list, dates, keys, labels, colors, layers, tokenLayers, roster, overflowSteps, overflowTok, otherCount);
    return {
      dates, step_hours: String(dates[0] || "").length > 10 ? 1 : 24, resolution: String(dates[0] || "").length > 10 ? "1h base slots" : "24h daily",
      keys, layers, token_layers: tokenLayers, cost_layers: costLayers, labels, colors, sessions: roster,
    };
  }

  function finalizeScopedSessionLayers(proj, list, dates, keys, labels, colors, layers, tokenLayers, roster, overflowSteps, overflowTok, otherCount) {
    const n = dates.length, pCostTotal = Number(proj.window_cost_usd || 0);
    const pTokTotal = list.reduce((a, s) => a + Number((s && (s.window_tokens != null ? s.window_tokens : s.tokens)) || 0), 0) || Number(proj.window_tokens || 0);
    const pSeriesToks = Array.isArray(proj.tokens_series) ? proj.tokens_series : [], pSeriesCost = Array.isArray(proj.cost_series) ? proj.cost_series : [];
    const costPerTok = pTokTotal > 0 && pCostTotal > 0 ? pCostTotal / pTokTotal : 0, costLayers = {};
    for (const cid of keys) {
      if (cid === "__other_sessions__") continue;
      costLayers[cid] = (tokenLayers[cid] || []).map((tv, i) => costPerTok > 0
        ? Number((Number(tv || 0) * costPerTok).toFixed(4))
        : Number((Number(pSeriesCost[i] || 0) * (Number(pSeriesToks[i] || 0) > 0 ? Number(tv || 0) / Number(pSeriesToks[i]) : 0)).toFixed(4)));
    }
    const slotW = String(dates[0] || "").length > 10 ? Math.min(n, 24) : 1;
    const tailSum = (arr) => Array.isArray(arr) && arr.length ? arr.slice(-slotW).reduce((a, b) => a + Number(b || 0), 0) : 0;
    roster.forEach((r) => {
      if (r.has_last_24h == null) r.has_last_24h = proj.has_last_24h !== false;
      if (r.has_last_24h && r.last_24h_steps == null) {
        r.last_24h_steps = tailSum(layers[r.conversation_id]); r.last_24h_tokens = tailSum(tokenLayers[r.conversation_id]);
        r.last_24h_cost_usd = Number(tailSum(costLayers[r.conversation_id]).toFixed(4));
      }
    });
    if (otherCount > 0) {
      const ovf = proj.overflow_sessions_series || {}, hasOvfSteps = overflowSteps.some((v) => v > 0);
      keys.push("__other_sessions__"); labels.__other_sessions__ = `Other (${otherCount} sessions)`; colors.__other_sessions__ = 11;
      layers.__other_sessions__ = (hasOvfSteps || !Array.isArray(ovf.steps_series)) ? overflowSteps : ovf.steps_series.slice(0, n);
      tokenLayers.__other_sessions__ = (hasOvfSteps || !Array.isArray(ovf.tokens_series)) ? overflowTok : ovf.tokens_series.slice(0, n);
      costLayers.__other_sessions__ = Array.from({ length: n }, (_, i) => Number((Number(tokenLayers.__other_sessions__[i] || 0) * costPerTok).toFixed(4)));
    }
    return { costLayers };
  }

  const roundUsd = (val, digits = 2) => { const f = 10 ** digits; return Math.round(Number(val || 0) * f) / f; };

  function scaleLayerMap(dates, fleetSteps, pStepsArr, srcLayers, floatDigits = 0) {
    const out = {}, fleetSum = fleetSteps.reduce((a, b) => a + Number(b || 0), 0) || 1;
    const ratio = pStepsArr.reduce((a, b) => a + Number(b || 0), 0) / fleetSum;
    for (const [k, arr] of Object.entries(srcLayers || {})) {
      out[k] = (arr || []).map((v, i) => {
        const fs = Number(fleetSteps[i] || 0), slotRatio = fs > 0 && i < pStepsArr.length ? Number(pStepsArr[i] || 0) / fs : ratio;
        const scaled = Number(v || 0) * Math.max(0, Math.min(1, slotRatio));
        return floatDigits > 0 ? roundUsd(scaled, floatDigits) : Math.round(scaled);
      });
    }
    return out;
  }

  function scopeHeatmapForProject(raw, dates, pStepsArr, pTokArr, sessCount, projCostUsd, pTokTotal) {
    const dayMap = {};
    dates.forEach((d, i) => {
      const day = String(d || "").slice(0, 10);
      if (!day) return;
      if (!dayMap[day]) dayMap[day] = { steps: 0, tokens: 0 };
      dayMap[day].steps += Number(pStepsArr[i] || 0); dayMap[day].tokens += Number(pTokArr[i] || 0);
    });
    const maxDaySteps = Math.max(1, ...Object.values(dayMap).map((x) => x.steps)), costPerTok = pTokTotal > 0 ? Number(projCostUsd || 0) / pTokTotal : 0;
    let activeDays = 0, peakDay = { date: "", steps: 0 };
    if (Array.isArray(raw.heatmap_series)) {
      raw.heatmap_series.forEach((cell) => {
        const d = dayMap[cell.date] || { steps: 0, tokens: 0 };
        cell.steps = d.steps; cell.tokens = d.tokens; cell.cost_usd = roundUsd(d.tokens * costPerTok, 4);
        cell.tools = Math.round(d.steps * 0.62); cell.sessions = d.steps > 0 ? Math.max(1, sessCount) : 0;
        cell.level = d.steps <= 0 ? 0 : Math.min(4, Math.max(1, Math.ceil((d.steps / maxDaySteps) * 4)));
        if (d.steps > 0 && cell.in_window) activeDays += 1;
        if (cell.in_window && d.steps >= peakDay.steps) peakDay = { date: cell.date, steps: d.steps };
      });
    }
    return { activeDays, peakDay };
  }

  function buildDemoProjectScope(proj, wsProj, snap, opts) {
    const sessions = proj.sessions || [];
    const maxSess = sessions.reduce((best, s) => (Number(s.step_count || s.window_steps || 0) > Number(best.step_count || best.window_steps || 0) ? s : best), sessions[0] || {});
    const maxSteps = Number(maxSess.step_count || maxSess.window_steps || 0), runCnt = sessions.filter((s) => s.is_running).length;
    const ch = (snap && snap.code_health && snap.code_health.modular_hygiene) || {};
    return {
      project_id: proj.project_id, project_name: proj.project_name, color_slot: proj.color_slot || 0,
      workspace_path: (sessions[0] && sessions[0].workspace_path) || `/workspace/${proj.project_name}`,
      fleet_window_steps: opts.fleetSteps, share_of_workstation_pct: Number((proj.share_pct != null ? proj.share_pct : opts.shareRatio * 100).toFixed(1)),
      total_sessions: sessions.length, running_count: runCnt, idle_count: Math.max(0, sessions.length - runCnt),
      active_sessions_count: Number(proj.active_sessions_count != null ? proj.active_sessions_count : (proj.is_idle ? 0 : sessions.filter((s) => Number((s && s.window_steps) || 0) > 0).length)),
      window_cost_usd: roundUsd(opts.pCost, 2), avg_cost_per_session: roundUsd(opts.pCost / Math.max(1, sessions.length), 2),
      avg_tokens_per_session: Math.round(opts.pTok / Math.max(1, sessions.length)), active_days: opts.activeDays,
      staged_count: Number(proj.staged_count || (wsProj && wsProj.staged_count) || 0),
      in_work_handoff_count: Number(proj.in_work_handoff_count || (wsProj && wsProj.in_work_count) || 0),
      completed_count: Number((wsProj && wsProj.completed_count) || 0),
      staged_handoffs: proj.staged_handoffs || (wsProj && wsProj.staged_handoffs) || [],
      context_budget: {
        max_session_steps: maxSteps, rollover_seam_steps: 700, budget_pct: Math.min(100, Number(((maxSteps / 700) * 100).toFixed(1))),
        top_session_id: maxSess.conversation_id || "", top_session_title: maxSess.title || "", running_count: runCnt, idle_count: Math.max(0, sessions.length - runCnt),
      },
      code_health: {
        available: true, workspace_path: `/workspace/${proj.project_name}`, target_lines: 500, ceiling_lines: 650,
        total_modules: ch.total_modules || 24, compliant_500: ch.compliant_500 || 24, warning_501_650: ch.warning_501_650 || 0,
        violations_over_650: ch.violations_over_650 || 0, total_lines: ch.total_lines || 6400, modules: (ch.modules || []).slice(0, 14),
      },
    };
  }

  function synthesizeWsFallbackProject(projectId, wsProj, otherProjects) {
    if (!wsProj) return null;
    const ovfStepsArr = Array.isArray(otherProjects && otherProjects.steps_series) ? otherProjects.steps_series : [];
    const ovfTokArr = Array.isArray(otherProjects && otherProjects.tokens_series) ? otherProjects.tokens_series : [];
    const ovfSess = (otherProjects && Array.isArray(otherProjects.sessions)) ? otherProjects.sessions : [];
    const wsIds = new Set((wsProj.sessions || []).map((s) => s.conversation_id));
    const matched = ovfSess.filter((s) => s && wsIds.has(s.conversation_id));
    const ovfTotal = Math.max(1, Number((otherProjects && otherProjects.window_steps) || ovfStepsArr.reduce((a, b) => a + b, 0) || 1));
    const mSteps = matched.reduce((a, s) => a + Number(s.window_steps || 0), 0);
    const mTok = matched.reduce((a, s) => a + Number(s.window_tokens || 0), 0);
    const mCost = matched.reduce((a, s) => a + Number(s.window_cost_usd || 0), 0);
    const mRatio = mSteps > 0 ? mSteps / ovfTotal : 0;
    return {
      project_id: projectId, project_name: wsProj.project_name || projectId,
      sessions: matched.length ? matched : (wsProj.sessions || []).map((s) => Object.assign({}, s, { window_steps: 0, window_tokens: 0, window_cost_usd: 0 })),
      color_slot: 10, window_steps: mSteps, window_tokens: mTok, window_cost_usd: roundUsd(mCost, 2),
      active_sessions_count: matched.filter((s) => Number((s && s.window_steps) || 0) > 0).length,
      steps_series: mSteps > 0 && ovfStepsArr.length ? ovfStepsArr.map((v) => Math.round(Number(v || 0) * mRatio)) : [],
      tokens_series: mSteps > 0 && ovfTokArr.length ? ovfTokArr.map((v) => Math.round(Number(v || 0) * mRatio)) : [],
      is_idle: mSteps <= 0,
    };
  }

  function resolveScopedProject(projectId, snap, h, wsProj) {
    const allProjs = hierarchyProjects(h);
    const direct = allProjs.find((p) => p && p.project_id === projectId && !p.is_rollup);
    if (direct) return direct;
    if (h.other_projects && Array.isArray(h.other_projects.sessions)) {
      const mSess = h.other_projects.sessions.filter((s) => s && s.project_id === projectId);
      if (mSess.length) {
        return {
          project_id: projectId, project_name: mSess[0].project_name || (wsProj && wsProj.project_name) || projectId, sessions: mSess, color_slot: 10,
          window_steps: mSess.reduce((a, s) => a + Number(s.window_steps || 0), 0), window_tokens: mSess.reduce((a, s) => a + Number(s.window_tokens || 0), 0),
          window_cost_usd: roundUsd(mSess.reduce((a, s) => a + Number(s.window_cost_usd || 0), 0), 2),
          active_sessions_count: mSess.filter((s) => Number((s && s.window_steps) || 0) > 0).length,
        };
      }
    }
    const fallbackProj = wsProj || Object.values((snap && snap.bundles) || {}).reduce((hit, b) => hit || hierarchyProjects((b && b.project_hierarchy) || {}).find((p) => p && p.project_id === projectId && !p.is_rollup), null);
    return synthesizeWsFallbackProject(projectId, fallbackProj, h.other_projects) || {
      project_id: projectId, project_name: (fallbackProj && fallbackProj.project_name) || projectId,
      sessions: [], color_slot: 10, window_steps: 0, window_tokens: 0, active_sessions_count: 0, is_idle: true,
    };
  }

  function scopeCalibratorAndBilling(raw, proj, sessions, pSteps, pTok, pCost, pForeUsd, hm) {
    const avgCostDay = roundUsd(pCost / Math.max(1, hm.activeDays), 2), deltaUsd = roundUsd(pForeUsd - pCost, 2);
    const deltaPct = pCost > 0 ? Number((((pForeUsd - pCost) / pCost) * 100).toFixed(1)) : 0, tokPerStd = pForeUsd > 0 ? Number((pTok / pForeUsd).toFixed(1)) : 0;
    if (raw.billing_comparison) {
      const bc = raw.billing_comparison;
      raw.billing_comparison = Object.assign({}, bc, {
        historical_usd: pCost, forecast_usd: pForeUsd, promo_usd: pCost, standard_usd: pForeUsd, avg_usd_per_active_day: avgCostDay,
        active_days: Math.max(1, hm.activeDays), forecast_delta_usd: deltaUsd, forecast_delta_pct: deltaPct,
        standard_delta_usd: deltaUsd, standard_delta_pct: deltaPct, tokens_per_standard_dollar: tokPerStd,
        tiers: (bc.tiers || []).map((t) => { const sw = Number(t.window_cost_usd || t.monthly_usd || 0); return Object.assign({}, t, { net_savings_usd: roundUsd(pCost - sw, 2), value_multiplier: sw > 0 ? roundUsd(pCost / sw, 2) : 0 }); }),
      });
    }
    const uc = raw.usage_calibrator && typeof raw.usage_calibrator === "object" ? raw.usage_calibrator : {};
    const fa = uc.fleet_session_averages && typeof uc.fleet_session_averages === "object" ? uc.fleet_session_averages : {};
    const sessCnt = sessions.length, seamSteps = Number(fa.clean_seam_steps || uc.clean_seam_steps || (proj && proj.clean_seam_steps) || 320);
    const avgSteps = sessCnt > 0 ? Number((pSteps / sessCnt).toFixed(1)) : 0, prevAlerts = Array.isArray(uc.alerts) ? uc.alerts : [];
    raw.usage_calibrator = {
      schema_version: 1, clean_seam_steps: seamSteps,
      standard_rate_comparison: { promo_usd: pCost, standard_usd: pForeUsd, standard_delta_usd: deltaUsd, standard_delta_pct: deltaPct, tokens_per_standard_dollar: tokPerStd, total_tokens: pTok },
      fleet_session_averages: {
        sessions_count: sessCnt, total_steps: pSteps, total_tokens: pTok, avg_steps: avgSteps, avg_tokens: sessCnt > 0 ? Number((pTok / sessCnt).toFixed(1)) : 0,
        avg_touched_files: sessCnt > 0 ? Number(Number(fa.avg_touched_files || 0).toFixed(1)) : 0, avg_diff_lines: sessCnt > 0 ? Number(Number(fa.avg_diff_lines || 0).toFixed(1)) : 0,
        clean_seam_steps: seamSteps, clean_seam_pct: Number(((avgSteps / Math.max(1, seamSteps)) * 100).toFixed(1)),
      },
      quota_projection: { calibration_status: "UNINITIALIZED", windows: {}, samples_total: 0 }, alerts: prevAlerts, alert_count: prevAlerts.length, relay_notices: { ok: true, emitted_count: 0 },
    };
    ensureDemoCalibratorAlerts(raw);
  }

  function scopeReworkSummary(raw, proj, pSteps, shareRatio) {
    const rs = raw.rework_summary || {}, pr = proj && proj.rework_summary && typeof proj.rework_summary === "object" ? proj.rework_summary : null;
    if (pSteps <= 0) { raw.rework_summary = Object.assign({}, rs, ZERO_EFF_RS, { failed_tool_steps: 0, tool_success_pct: null }); return; }
    const pick = (k, d) => (pr && pr[k] != null ? Number(pr[k]) : (proj && proj[k] != null ? Number(proj[k]) : d));
    const tCalls = Number((raw.kpis && raw.kpis.window_tool_calls) || Math.round(pSteps * 0.62)), failedSteps = pick("failed_tool_steps", Math.round(Number(rs.failed_tool_steps || 0) * shareRatio));
    const editOps = pick("edit_ops", Number(rs.edit_ops || 0) > 0 ? Math.max(1, Math.round(Number(rs.edit_ops) * shareRatio)) : 0);
    const toolSucc = tCalls > 0 ? Number((((tCalls - failedSteps) / tCalls) * 100).toFixed(1)) : 100;
    if (editOps <= 0) { raw.rework_summary = Object.assign({}, rs, ZERO_EFF_RS, { failed_tool_steps: failedSteps, tool_success_pct: toolSucc }); return; }
    const epfHint = pick("edits_per_file", Number(rs.edits_per_file || 1.48)), uniqFiles = pick("unique_files_edited", Math.max(1, Math.round(editOps / Math.max(0.5, epfHint))));
    const cleanHint = pick("first_pass_clean_pct", Number(rs.first_pass_clean_pct || 78.4)), reworkLoops = pick("rework_loops", Math.round(editOps * ((100 - cleanHint) / 100)));
    const readBytes = pick("read_bytes", Math.max(1024, Math.round(Number(rs.read_bytes || 0) * shareRatio)));
    const grossLines = pick("gross_edited_lines", Math.max(1, Math.round(Number(rs.gross_edited_lines || editOps * 28) * (rs.gross_edited_lines ? shareRatio : 1))));
    const survLines = pick("surviving_edited_lines", Math.min(grossLines, Math.round(grossLines * (pick("code_survival_pct", Number(rs.code_survival_pct || 84.6)) / 100))));
    const sessEdits = pick("sessions_with_edits", Math.max(1, Math.round(Number(rs.sessions_with_edits || 1) * shareRatio))), reworkRate = Number(((reworkLoops / editOps) * 100).toFixed(1));
    raw.rework_summary = Object.assign({}, rs, {
      edit_ops: editOps, unique_files_edited: uniqFiles, rework_loops: reworkLoops, read_bytes: readBytes, failed_tool_steps: failedSteps,
      gross_edited_lines: grossLines, surviving_edited_lines: survLines, sessions_with_edits: sessEdits, rework_rate_pct: reworkRate,
      first_pass_clean_pct: pr && pr.first_pass_clean_pct != null ? Number(pr.first_pass_clean_pct) : Number((100 - reworkRate).toFixed(1)),
      edits_per_file: uniqFiles > 0 ? Number((editOps / uniqFiles).toFixed(2)) : null, read_kb_per_edit: Number(((readBytes / 1024) / editOps).toFixed(1)),
      code_survival_pct: grossLines > 0 ? Number(((survLines / grossLines) * 100).toFixed(1)) : null, tool_success_pct: toolSucc, has_survival_data: true,
    });
  }

  function getScopedDemoStatsBundle(timeframe, mode, offset, projectId) {
    const raw = getDemoStatsBundle(timeframe, mode, offset);
    if (!raw) return raw;
    enrichHierarchy(raw.project_hierarchy);
    if (!projectId) return raw;
    const snap = window.DEMO_SNAPSHOT || null;
    const wsProj = ((snap && snap.workspace_tree && snap.workspace_tree.projects) || []).find((p) => p && p.project_id === projectId);
    const h = raw.project_hierarchy || {}, proj = resolveScopedProject(projectId, snap, h, wsProj);
    const dates = h.dates || (raw.velocity_series && raw.velocity_series.dates) || [];
    const pStepsArr = Array.isArray(proj.steps_series) && proj.steps_series.length ? proj.steps_series : dates.map(() => 0);
    const pTokArr = Array.isArray(proj.tokens_series) && proj.tokens_series.length ? proj.tokens_series : dates.map(() => 0);
    const sessions = proj.sessions || [], fleetSteps = Number((raw.kpis && (raw.kpis.window_steps || raw.kpis.period_steps)) || 1);
    const pSteps = Number(proj.window_steps != null ? proj.window_steps : pStepsArr.reduce((a, b) => a + b, 0));
    const pTok = Number(proj.window_tokens != null ? proj.window_tokens : pTokArr.reduce((a, b) => a + b, 0));
    const fleetSeries = (raw.velocity_series && raw.velocity_series.values) || [], shareRatio = fleetSteps > 0 ? pSteps / fleetSteps : 0;
    const pCost = proj.window_cost_usd != null ? Number(proj.window_cost_usd) : roundUsd(Number((raw.kpis && raw.kpis.window_cost_usd) || 0) * shareRatio, 2);
    const fleetCost = Number((raw.kpis && raw.kpis.window_cost_usd) || 0), costRatio = fleetCost > 0 ? pCost / fleetCost : shareRatio;
    const pForeUsd = roundUsd(Number((raw.kpis && raw.kpis.forecast_cost_usd) || fleetCost) * costRatio, 2);
    const hm = scopeHeatmapForProject(raw, dates, pStepsArr, pTokArr, sessions.length, pCost, pTok), costPerTok = pTok > 0 ? pCost / pTok : 0;
    if (raw.velocity_series) {
      const vLen = (raw.velocity_series.dates || []).length;
      raw.velocity_series.values = pStepsArr.slice(0, vLen); raw.velocity_series.token_values = pTokArr.slice(0, vLen);
      raw.velocity_series.cost_values = pTokArr.slice(0, vLen).map((tk) => roundUsd(Number(tk || 0) * costPerTok, 4));
    }
    if (raw.model_series) {
      raw.model_series.layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.model_series.layers);
      raw.model_series.token_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.model_series.token_layers);
      if (raw.model_series.cost_layers) raw.model_series.cost_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.model_series.cost_layers, 4);
    }
    if (Array.isArray(raw.model_usage_vs_target)) {
      raw.model_usage_vs_target = raw.model_usage_vs_target.map((m) => Object.assign({}, m, {
        calls: Math.round((m.calls || 0) * shareRatio), actual_calls: Math.round((m.actual_calls != null ? m.actual_calls : (m.calls || 0)) * shareRatio),
        tokens: Math.round((m.tokens || 0) * shareRatio), est_tokens: Math.round((m.est_tokens != null ? m.est_tokens : (m.tokens || 0)) * shareRatio),
        est_cost_usd: roundUsd((m.est_cost_usd || 0) * costRatio, 2), forecast_cost_usd: roundUsd((m.forecast_cost_usd || 0) * costRatio, 2),
        last_24h_steps: m.last_24h_steps != null ? Math.round(m.last_24h_steps * shareRatio) : null,
        last_24h_tokens: m.last_24h_tokens != null ? Math.round(m.last_24h_tokens * shareRatio) : null,
        last_24h_cost_usd: m.last_24h_cost_usd != null ? roundUsd(m.last_24h_cost_usd * costRatio, 4) : null,
        share_pct: Number((m.share_pct || 0).toFixed(1)),
      }));
    }
    const subRuns = sessions.reduce((acc, s) => acc + Number(s.subagent_runs || 0), 0);
    if (subRuns <= 0) {
      if (raw.subagent_series) { raw.subagent_series.keys = []; raw.subagent_series.layers = {}; raw.subagent_series.token_layers = {}; raw.subagent_series.cost_layers = {}; }
      raw.subagent_list = [];
    } else {
      const subRatio = subRuns / Math.max(1, Number((raw.kpis && raw.kpis.total_subagents_spawned) || subRuns));
      if (raw.subagent_series) {
        raw.subagent_series.layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.subagent_series.layers);
        raw.subagent_series.token_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.subagent_series.token_layers);
        if (raw.subagent_series.cost_layers) raw.subagent_series.cost_layers = scaleLayerMap(dates, fleetSeries, pStepsArr, raw.subagent_series.cost_layers, 4);
      }
      if (Array.isArray(raw.subagent_list)) {
        const sc = (v) => Math.max(0, Math.round((v || 0) * subRatio));
        raw.subagent_list = raw.subagent_list.map((r) => {
          const newRuns = sc(r.runs), scaled = { runs: newRuns, steps: sc(r.steps), tokens: sc(r.tokens), est_cost_usd: roundUsd((r.est_cost_usd || 0) * subRatio, 2), over_120_runs: Math.min(newRuns, sc(r.over_120_runs)), read_bytes: r.read_bytes != null ? sc(r.read_bytes) : 0, last_24h_steps: r.last_24h_steps != null ? sc(r.last_24h_steps) : null, last_24h_tokens: r.last_24h_tokens != null ? sc(r.last_24h_tokens) : null, last_24h_cost_usd: r.last_24h_cost_usd != null ? roundUsd(r.last_24h_cost_usd * subRatio, 4) : null };
          if (!r.is_read_only || r.edit_ops != null) Object.assign(scaled, { edit_ops: sc(r.edit_ops), unique_files_edited: sc(r.unique_files_edited), rework_loops: sc(r.rework_loops) });
          return Object.assign({}, r, scaled);
        }).filter((r) => r.runs > 0);
      }
    }
    raw.project_sessions_series = buildScopedProjectSeries(proj, dates);
    raw.kpis = Object.assign({}, raw.kpis, {
      total_conversations: sessions.length, total_subagents_spawned: subRuns, window_steps: pSteps, period_steps: pSteps,
      window_tool_calls: Math.round(Number((raw.kpis && raw.kpis.window_tool_calls) || 0) * shareRatio),
      window_tokens: pTok, window_cost_usd: pCost, forecast_cost_usd: pForeUsd, cost_per_day_usd: roundUsd(pCost / Math.max(1, hm.activeDays), 2), active_days: hm.activeDays,
      avg_daily_steps: Number((pSteps / Math.max(1, hm.activeDays)).toFixed(1)), tok_per_day: Math.round(pTok / Math.max(1, hm.activeDays)), peak_day: hm.peakDay,
    });
    scopeCalibratorAndBilling(raw, proj, sessions, pSteps, pTok, pCost, pForeUsd, hm);
    scopeReworkSummary(raw, proj, pSteps, shareRatio);
    raw.hourly_whiskers = null; raw.project_scope = buildDemoProjectScope(proj, wsProj, snap, { fleetSteps, pTok, pCost, shareRatio, activeDays: hm.activeDays });
    return raw;
  }

  V9.DemoAdapter = { getDemoStatsBundle: getScopedDemoStatsBundle, getDemoBounds, isPresetAvailable, getDemoWorkspaceTree, getDemoSessionBucket, getDemoDocFile };
})();
