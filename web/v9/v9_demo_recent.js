/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Deterministic Synthetic Rolling 5h/7d Decorator for Demo Snapshots */
(() => {
  const SHORT_LABELS = {
    carbon: "Carbon 4",
    neon: "Neon 4",
    argon: "Argon 4",
    hydrogen: "Hydrogen 4",
    flash_3_8: "Flash 3.8",
    claude_opus_5_5: "Opus 5.5",
    claude_sonnet_5_5: "Sonnet 5.5",
    gpt_oss_120b: "GPT-OSS 120",
  };
  const GOOGLE_KEYS = new Set(["carbon", "neon", "argon", "hydrogen", "flash_3_8"]);
  const DEPRECATED_MODEL_KEYS = new Set(["argon", "flash_3_8", "gpt_oss_120b"]);
  const MODEL_5H_WEIGHT = { carbon: 1.9, hydrogen: 2.2, neon: 1.4, argon: 0.72, flash_3_8: 1.15, claude_sonnet_5_5: 1.35, claude_opus_5_5: 0.9, gpt_oss_120b: 0.0 };
  const MODEL_7D_WEIGHT = { carbon: 1.3, hydrogen: 1.5, neon: 1.25, argon: 0.92, flash_3_8: 1.05, claude_sonnet_5_5: 1.2, claude_opus_5_5: 1.0, gpt_oss_120b: 0.8 };
  const ROLE_MODELS = {
    "flash-surgeon": { "5h": ["flash_3_8"], "7d": ["flash_3_8", "hydrogen"] },
    "hydrogen-surgeon": { "5h": ["hydrogen"], "7d": ["hydrogen", "claude_sonnet_5_5"] },
    "neon-surgeon": { "5h": ["neon"], "7d": ["neon", "hydrogen"] },
    "argon-surgeon": { "5h": ["argon"], "7d": ["argon", "carbon"] },
    "argon-sentinel": { "5h": ["argon"], "7d": ["argon", "carbon"] },
    "carbon-sentinel": { "5h": ["carbon"], "7d": ["carbon", "argon"] },
    "claude-sentinel": { "5h": ["claude_sonnet_5_5"], "7d": ["claude_sonnet_5_5", "argon"] },
    "claude-specialist": { "5h": ["claude_sonnet_5_5"], "7d": ["claude_sonnet_5_5"] },
    "flash-scout": { "5h": ["flash_3_8"], "7d": ["flash_3_8", "hydrogen"] },
    "flash-auditor": { "5h": ["flash_3_8"], "7d": ["flash_3_8"] },
    "argon-architect": { "5h": [], "7d": ["argon"] },
    "pool-failover": { "5h": [], "7d": ["gpt_oss_120b"] },
  };
  const r1 = (v) => Number((Number(v || 0)).toFixed(1));
  const r4 = (v) => Number((Number(v || 0)).toFixed(4));
  const hashStr = (s) => {
    let h = 2166136261;
    for (let i = 0; i < String(s || "").length; i += 1) {
      h ^= String(s).charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  };

  function resolveLiveFlag(payload) {
    if (payload.live === false || (payload.period && payload.period.live === false)) return false;
    const p = payload.period || {};
    const tf = String(p.timeframe || "").trim().toLowerCase();
    const off = Number(p.offset || 0);
    const key = String(p.key || "").trim().toLowerCase();
    if (tf === "month" && off < 0) return false;
    if (key === "last_month" || /^month_\d{4}_\d{2}$/.test(key)) return false;
    return true;
  }

  function makeWindowObj(st, tk, cm, totSt, totTk, totCm, isLive) {
    return {
      steps: Math.round(st), tokens: Math.round(tk), cost_micros: Math.round(cm),
      cost_usd: r4(cm / 1e6),
      steps_pct: totSt > 0 ? r1((st / totSt) * 100) : 0,
      tokens_pct: totTk > 0 ? r1((tk / totTk) * 100) : 0,
      cost_pct: totCm > 0 ? r1((cm / totCm) * 100) : 0,
      share_pct: totSt > 0 ? r1((st / totSt) * 100) : 0,
      live: isLive,
    };
  }

  function attachWindowTriples(rows, rawList, isLive) {
    const t5 = rawList.reduce((a, r) => [a[0] + r.s5, a[1] + r.t5, a[2] + r.c5], [0, 0, 0]);
    const t7 = rawList.reduce((a, r) => [a[0] + r.s7, a[1] + r.t7, a[2] + r.c7], [0, 0, 0]);
    // Deterministic prior-window scale per row (0.55x..1.35x) so prev -> now carets visibly move in demos.
    const prevScale = (idx, salt) => 0.55 + (((idx + 1) * 37 + salt * 11) % 9) * 0.1;
    const prevRaw = rawList.map((r, idx) => {
      const k5 = prevScale(idx, 1), k7 = prevScale(idx, 2);
      return {
        s5: Math.round(r.s5 * k5), t5: Math.round(r.t5 * k5), c5: Math.round(r.c5 * k5),
        s7: Math.round(r.s7 * k7), t7: Math.round(r.t7 * k7), c7: Math.round(r.c7 * k7),
      };
    });
    const p5 = prevRaw.reduce((a, r) => [a[0] + r.s5, a[1] + r.t5, a[2] + r.c5], [0, 0, 0]);
    const p7 = prevRaw.reduce((a, r) => [a[0] + r.s7, a[1] + r.t7, a[2] + r.c7], [0, 0, 0]);
    rows.forEach((row, idx) => {
      const x = rawList[idx], y = prevRaw[idx];
      row.last_5h = makeWindowObj(x.s5, x.t5, x.c5, t5[0], t5[1], t5[2], isLive);
      row.last_7d = makeWindowObj(x.s7, x.t7, x.c7, t7[0], t7[1], t7[2], isLive);
      row.prev_5h = makeWindowObj(y.s5, y.t5, y.c5, p5[0], p5[1], p5[2], isLive);
      row.prev_7d = makeWindowObj(y.s7, y.t7, y.c7, p7[0], p7[1], p7[2], isLive);
    });
  }

  function decorateModels(rows, isLive) {
    if (!Array.isArray(rows) || !rows.length) return;
    const raw = rows.map((m) => {
      const mk = String(m.model_key || m.key || "");
      if (m.deprecated == null) m.deprecated = DEPRECATED_MODEL_KEYS.has(mk);
      m.sunset_date = m.deprecated ? (m.sunset_date || "2026-11-30") : null;
      const st = Math.max(0, Number(m.actual_calls != null ? m.actual_calls : (m.calls || 0)));
      const tk = Math.max(0, Number(m.est_tokens != null ? m.est_tokens : (m.tokens || 0)));
      const cm = Math.max(0, Math.round(Number(m.est_cost_usd || 0) * 1e6));
      if (st <= 0 && tk <= 0) return { s5: 0, t5: 0, c5: 0, s7: 0, t7: 0, c7: 0 };
      const w5 = MODEL_5H_WEIGHT[mk] != null ? MODEL_5H_WEIGHT[mk] : 1.0;
      const w7 = MODEL_7D_WEIGHT[mk] != null ? MODEL_7D_WEIGHT[mk] : 1.0;
      const f7 = Math.min(0.45, 0.24 * w7);
      const f5 = w5 > 0 ? Math.min(f7 * 0.72, 0.032 * w5) : 0;
      return {
        s5: f5 > 0 ? Math.max(1, Math.round(st * f5)) : 0, t5: f5 > 0 ? Math.round(tk * f5) : 0, c5: f5 > 0 ? Math.round(cm * f5) : 0,
        s7: Math.max(1, Math.round(st * f7)), t7: Math.round(tk * f7), c7: Math.round(cm * f7),
      };
    });
    attachWindowTriples(rows, raw, isLive);
  }

  function buildRecentModelsWindow(keys, winObj) {
    const st = Number(winObj.steps || 0), tk = Number(winObj.tokens || 0), cm = Number(winObj.cost_micros || 0);
    if (st <= 0 && tk <= 0) return [];
    const list = (Array.isArray(keys) && keys.length ? keys : ["argon"]).slice(0, 3);
    const weights = list.length === 1 ? [1.0] : (list.length === 2 ? [0.72, 0.28] : [0.58, 0.27, 0.15]);
    return list.map((mk, idx) => ({
      model_key: mk,
      label: SHORT_LABELS[mk] || mk,
      steps: Math.max(1, Math.round(st * weights[idx])),
      tokens: Math.round(tk * weights[idx]),
      cost_micros: Math.round(cm * weights[idx]),
      pct: r1(weights[idx] * 100),
    }));
  }

  function decorateSubagents(rows, isLive) {
    if (!Array.isArray(rows) || !rows.length) return;
    const raw = rows.map((s) => {
      const role = String(s.role || "");
      const st = Math.max(0, Number(s.steps || 0)), tk = Math.max(0, Number(s.tokens || 0));
      const cm = Math.max(0, Math.round(Number(s.est_cost_usd || 0) * 1e6));
      if (st <= 0) return { s5: 0, t5: 0, c5: 0, s7: 0, t7: 0, c7: 0 };
      const spec = ROLE_MODELS[role];
      const h = hashStr(role);
      const active5h = spec ? spec["5h"].length > 0 : (h % 3 !== 0 && Number(s.runs || 0) >= 2);
      const f7 = 0.22 + ((h % 13) * 0.012);
      const f5 = active5h ? (0.025 + ((h % 9) * 0.004)) : 0;
      return {
        s5: f5 > 0 ? Math.max(1, Math.round(st * f5)) : 0, t5: f5 > 0 ? Math.round(tk * f5) : 0, c5: f5 > 0 ? Math.round(cm * f5) : 0,
        s7: Math.max(1, Math.round(st * f7)), t7: Math.round(tk * f7), c7: Math.round(cm * f7),
      };
    });
    attachWindowTriples(rows, raw, isLive);
    rows.forEach((s) => {
      const role = String(s.role || "");
      const dom = String(s.dominant_model_key || "argon");
      const spec = ROLE_MODELS[role] || { "5h": [dom], "7d": dom === "argon" ? ["argon", "carbon"] : [dom] };
      s.recent_models = {
        "5h": buildRecentModelsWindow(spec["5h"], s.last_5h),
        "7d": buildRecentModelsWindow(spec["7d"], s.last_7d),
      };
    });
  }

  function buildPoolSplitWin(winObj, pid, winName, isIdle) {
    const st = Number(winObj.steps || 0), tk = Number(winObj.tokens || 0), cm = Number(winObj.cost_micros || 0);
    if (isIdle || st <= 0) {
      return { google_pct: 0, partner_pct: 0, google_steps: 0, partner_steps: 0, google_tokens: 0, partner_tokens: 0, google_cost_micros: 0, partner_cost_micros: 0, top_models: [] };
    }
    const h = hashStr(`${pid}:${winName}`);
    const gRatio = winName === "5h" ? [1.0, 0.88, 0.76, 0.65][h % 4] : [0.92, 0.82, 0.71, 0.62][h % 4];
    const gPct = r1(gRatio * 100), pPct = r1(Math.max(0, 100 - gPct));
    const gPool = ["carbon", "hydrogen", "neon", "argon", "flash_3_8"];
    const m1 = gPool[h % gPool.length], m2 = gPool[(h + 2) % gPool.length];
    const topModels = [];
    if (pPct > 0) {
      const g1Pct = r1(gPct * 0.68), g2Pct = r1(gPct - g1Pct);
      [ [m1, g1Pct], ["claude_sonnet_5_5", pPct], [m2, g2Pct] ].forEach(([mk, pct]) => {
        if (pct <= 0) return;
        const isG = GOOGLE_KEYS.has(mk);
        topModels.push({ model_key: mk, label: SHORT_LABELS[mk] || mk, steps: Math.max(1, Math.round((st * pct) / 100)), tokens: Math.round((tk * pct) / 100), cost_micros: Math.round((cm * pct) / 100), pct, pool_key: isG ? "google" : "partner", pool: isG ? "Google" : "Partner" });
      });
    } else {
      const g1Pct = 70.0, g2Pct = 30.0;
      [ [m1, g1Pct], [m2, g2Pct] ].forEach(([mk, pct]) => {
        topModels.push({ model_key: mk, label: SHORT_LABELS[mk] || mk, steps: Math.max(1, Math.round((st * pct) / 100)), tokens: Math.round((tk * pct) / 100), cost_micros: Math.round((cm * pct) / 100), pct, pool_key: "google", pool: "Google" });
      });
    }
    topModels.sort((a, b) => b.pct - a.pct);
    return {
      google_pct: gPct, partner_pct: pPct,
      google_steps: Math.round(st * gRatio), partner_steps: Math.max(0, st - Math.round(st * gRatio)),
      google_tokens: Math.round(tk * gRatio), partner_tokens: Math.max(0, tk - Math.round(tk * gRatio)),
      google_cost_micros: Math.round(cm * gRatio), partner_cost_micros: Math.max(0, cm - Math.round(cm * gRatio)),
      top_models: topModels,
    };
  }

  function decorateProjects(projHier, isLive) {
    if (!projHier || typeof projHier !== "object") return;
    const allProjs = [...(projHier.top_projects || []), ...(projHier.idle_projects || [])].filter(Boolean);
    if (!allProjs.length) return;
    const raw = allProjs.map((p, idx) => {
      const st = Math.max(0, Number(p.window_steps || 0)), tk = Math.max(0, Number(p.window_tokens || 0));
      const cm = Math.max(0, Math.round(Number(p.window_cost_usd || 0) * 1e6));
      if (p.is_idle || st <= 0) return { s5: 0, t5: 0, c5: 0, s7: 0, t7: 0, c7: 0 };
      const h = hashStr(p.project_id || p.project_name || String(idx));
      const has5h = idx < 6 || (h % 3 === 0);
      const f7 = 0.24 + ((h % 11) * 0.015);
      const f5 = has5h ? (0.024 + ((h % 7) * 0.006)) : 0;
      return {
        s5: f5 > 0 ? Math.max(1, Math.round(st * f5)) : 0, t5: f5 > 0 ? Math.round(tk * f5) : 0, c5: f5 > 0 ? Math.round(cm * f5) : 0,
        s7: Math.max(1, Math.round(st * f7)), t7: Math.round(tk * f7), c7: Math.round(cm * f7),
      };
    });
    attachWindowTriples(allProjs, raw, isLive);
    allProjs.forEach((p) => {
      const idle = Boolean(p.is_idle) || Number(p.window_steps || 0) <= 0;
      const pid = String(p.project_id || p.project_name || "");
      p.recent_pool_split = {
        "5h": buildPoolSplitWin(p.last_5h, pid, "5h", idle),
        "7d": buildPoolSplitWin(p.last_7d, pid, "7d", idle),
      };
    });
  }

  function buildDemoModelBreakdown(payload) {
    if (!payload.project_scope) return;
    const rows = Array.isArray(payload.model_usage_vs_target) ? payload.model_usage_vs_target : [];
    const totSt = rows.reduce((a, r) => a + Math.max(0, Number(r.actual_calls || 0)), 0);
    const totTk = rows.reduce((a, r) => a + Math.max(0, Number(r.est_tokens || 0)), 0);
    const totCost = rows.reduce((a, r) => a + Math.max(0, Number(r.est_cost_usd || 0)), 0);
    const breakdown = rows.map((r) => {
      const st = Math.max(0, Number(r.actual_calls || 0));
      const tk = Math.max(0, Number(r.est_tokens || 0));
      const usd = Math.max(0, Number(r.est_cost_usd || 0));
      const cm = Math.round(usd * 1e6);
      const stPct = totSt > 0 ? r1((st / totSt) * 100) : r1(r.actual_pct || 0);
      const tkPct = totTk > 0 ? r1((tk / totTk) * 100) : r1(r.token_share_pct || 0);
      const csPct = totCost > 0 ? r1((usd / totCost) * 100) : r1(r.cost_share_pct || 0);
      const mk = String(r.model_key || r.key || "");
      const isDep = r.deprecated != null ? Boolean(r.deprecated) : DEPRECATED_MODEL_KEYS.has(mk);
      const poolStr = String(r.pool || "");
      const pk = r.pool_key || (poolStr.toLowerCase().includes("partner") ? "partner" : "google");
      return {
        model_key: r.model_key, label: r.label, short_label: r.short_label || SHORT_LABELS[r.model_key] || r.label,
        pool: pk === "partner" ? "Partner" : "Google", pool_key: pk,
        steps: st, actual_calls: st, tokens: tk, est_tokens: tk,
        cost_micros: cm, cost_usd: r4(usd),
        steps_pct: stPct, tokens_pct: tkPct, cost_pct: csPct, share_pct: stPct,
        deprecated: isDep, sunset_date: isDep ? (r.sunset_date || "2026-11-30") : null,
        last_5h: r.last_5h, last_7d: r.last_7d,
      };
    }).filter((x) => x.steps > 0 || x.tokens > 0 || x.cost_micros > 0 || (x.last_5h && x.last_5h.steps > 0) || (x.last_7d && x.last_7d.steps > 0));
    breakdown.sort((a, b) => (b.steps - a.steps) || (b.tokens - a.tokens) || (b.cost_micros - a.cost_micros) || String(a.model_key).localeCompare(String(b.model_key)));
    payload.model_breakdown = breakdown;
    if (typeof payload.project_scope === "object") payload.project_scope.model_breakdown = breakdown;
  }

  const HOTSPOT_MODULES = ["src/agy_nexus/api_digest.py", "web/v9/v9_charts.js", "src/core/pipeline.py", "web/ui/chart_panel.js"];
  const CORE_ACTIVE_MCPS = new Set(["agy-nexus-mcp", "agy-praxis-mcp", "serena", "gemini-api_gemini-api-docs", "searxng", "service-mcp-09", "service-mcp-10", "service-mcp-11", "service-mcp-12", "service-mcp-13", "npm", "uptime-kuma", "nginx-proxy-manager", "firewalla"]);
  const KPI_REPEAT_RE = /first[- ]?pass\s*clean|tool\s*success|\b\d+(?:\.\d+)?%\s*(?:rate|clean|first[- ]?pass|tool\s*success)/i;
  const cleanTakeaway = (txt) => { const s = String(txt || "").trim(); return (!s || KPI_REPEAT_RE.test(s)) ? "" : (s.length > 280 ? `${s.slice(0, 277).trimEnd()}...` : s); };
  const addPathTokens = (set, rawPath) => { const n = String(rawPath || "").trim().replace(/\/+$/, "").toLowerCase(), b = n ? n.split("/").pop() : ""; if (n) set.add(n); if (b) set.add(b); };

  function buildHotspotItem(proj, sess, idx, rwFallback) {
    const pid = String(proj?.project_id || "").trim(), pname = String(proj?.project_name || pid).trim();
    const sid = String(sess?.conversation_id || sess?.session_id || sess?.id || "").trim(), sidShort = String(sess?.short_id || sid.slice(0, 8) || "session").trim();
    const modLbl = HOTSPOT_MODULES[idx % HOTSPOT_MODULES.length], editOps = Math.max(0, Number(proj?.edit_ops ?? proj?.rework_summary?.edit_ops ?? rwFallback?.edit_ops ?? 0));
    const rwLoops = Math.max(0, Number(proj?.rework_loops ?? proj?.rework_summary?.rework_loops ?? rwFallback?.rework_loops ?? 0));
    const failRaw = Math.max(0, Number(proj?.failed_tool_steps ?? proj?.rework_summary?.failed_tool_steps ?? rwFallback?.failed_tool_steps ?? 0));
    return { project_id: pid, project_name: pname, session_id: sid, session_short_id: sidShort, session_title: String(sess?.title || sess?.session_title || sidShort), module: modLbl, module_label: modLbl, edit_count: Math.max(4, Math.min(28, Math.round(rwLoops * 0.35 + 4))), failed_steps: failRaw > 0 ? Math.max(1, Math.round(failRaw * 0.25)) : 0, edit_ops: editOps, rework_loops: rwLoops, first_pass_clean_pct: editOps > 0 ? r1(Math.max(0, 100 - (rwLoops / editOps) * 100)) : null };
  }
  function normalizeUnusedMcpRow(r) {
    const out = { server: String(r?.server || r?.name || r?.key || "").trim(), scope: String(r?.scope || "global").toLowerCase() === "workspace" ? "workspace" : "global", tool_count: Math.max(0, Math.round(Number(r?.tool_count || 0))), schema_kb: r?.schema_kb != null ? r1(r.schema_kb) : r1(Number(r?.schema_bytes || 0) / 1024) };
    ["project_ids", "workspace_names", "workspaces"].forEach((k) => { if (Array.isArray(r?.[k])) out[k] = r[k].slice(); });
    if (r?.project_id) out.project_id = String(r.project_id);
    return out;
  }
  function syncUnusedMcps(b, ad) {
    let list = (Array.isArray(ad.unused_mcps) ? ad.unused_mcps.filter((r) => r && (r.server || r.name || r.key)) : []).map(normalizeUnusedMcpRow);
    if (!list.length) {
      const hs = b.wire_telemetry?.protocol_handshakes || b.wire_telemetry || {}, rawServers = [hs.mcp_servers, b.wire_telemetry?.mcp_servers].find(Array.isArray) || [];
      const hasCalls = rawServers.some((s) => s && (s.calls != null || s.used_calls != null));
      list = rawServers.filter((s) => {
        if (!s || s.enabled === false) return false;
        const name = String(s.server || s.name || s.key || "").trim().toLowerCase();
        return Boolean(name) && (hasCalls ? Number(s.calls ?? s.used_calls ?? 0) === 0 : !CORE_ACTIVE_MCPS.has(name));
      }).map(normalizeUnusedMcpRow).sort((a, x) => (x.schema_kb - a.schema_kb) || (x.tool_count - a.tool_count) || a.server.localeCompare(x.server));
    }
    ad.unused_mcps = list; ad.unused_count = list.length; ad.unused_schema_kb = r1(list.reduce((s, r) => s + Number(r.schema_kb || 0), 0));
  }
  function syncErrorSplit(b) {
    if (!b.error_summary || typeof b.error_summary !== "object") {
      const tc = Math.max(0, Number(b.kpis?.window_steps || 0));
      b.error_summary = { demo: true, total_errors: 0, total_calls: tc, success_rate_pct: tc > 0 ? 100 : null, daily_stacked: [], by_category: [], by_model: {} };
    }
    const es = b.error_summary, totalErr = Math.max(0, Math.round(Number(es.total_errors || 0)));
    let probeFromCats = 0;
    (Array.isArray(es.by_category) ? es.by_category : []).forEach((c) => {
      if (!c || c.key !== "auth_budget_offline") return;
      const srcs = Array.isArray(c.sources) ? c.sources.map((x) => String(x || "").toLowerCase()) : [];
      if (!srcs.some((x) => /launcher|probe|startup/.test(x))) return;
      const mCnt = (Array.isArray(c.top_models) ? c.top_models : []).reduce((s, tm) => s + Math.max(0, Number(tm?.count || 0)), 0);
      probeFromCats += srcs.every((x) => /launcher|probe|startup/.test(x)) ? Math.max(0, Number(c.count || 0)) : Math.max(0, Number(c.count || 0) - mCnt);
    });
    const hasPrb = es.startup_probes && typeof es.startup_probes === "object" && es.startup_probes.count != null;
    const hasAct = es.active_run_errors && typeof es.active_run_errors === "object" && es.active_run_errors.count != null;
    const prbCnt = hasPrb ? Math.max(0, Math.round(Number(es.startup_probes.count))) : (hasAct ? Math.max(0, totalErr - Math.round(Number(es.active_run_errors.count))) : Math.min(totalErr, Math.round(probeFromCats)));
    const actCnt = hasAct ? Math.max(0, Math.round(Number(es.active_run_errors.count))) : Math.max(0, totalErr - prbCnt);
    const fts = es.active_run_errors?.failed_tool_steps != null ? Math.max(0, Math.round(Number(es.active_run_errors.failed_tool_steps))) : Math.max(0, Math.round(Number(b.rework_summary?.failed_tool_steps || 0)));
    es.startup_probes = Object.assign({}, es.startup_probes || {}, { count: prbCnt, sources: es.startup_probes?.sources || (prbCnt > 0 ? ["agy_launcher"] : []), label: es.startup_probes?.label || "Localhost Startup Auth Probes" });
    es.active_run_errors = Object.assign({}, es.active_run_errors || {}, { count: actCnt, failed_tool_steps: fts, by_category: es.active_run_errors?.by_category || {}, samples: es.active_run_errors?.samples || [] });
  }
  function decorateInsights(b) {
    if (!b || typeof b !== "object") return b;
    const ad = (b.api_digest && typeof b.api_digest === "object") ? b.api_digest : (b.api_digest = {});
    syncErrorSplit(b); syncUnusedMcps(b, ad);
    if (!Array.isArray(ad.hotspots) || !ad.hotspots.length) {
      const tops = (Array.isArray(b.project_hierarchy?.top_projects) ? b.project_hierarchy.top_projects : []).filter((p) => p && !p.is_rollup && Number(p.rework_loops ?? p.rework_summary?.rework_loops ?? 0) > 0 && Array.isArray(p.sessions) && p.sessions.some((s) => s && (s.conversation_id || s.session_id || s.id)))
        .sort((a, x) => Number(x.rework_loops ?? x.rework_summary?.rework_loops ?? 0) - Number(a.rework_loops ?? a.rework_summary?.rework_loops ?? 0));
      ad.hotspots = tops.slice(0, 2).map((p, idx) => buildHotspotItem(p, p.sessions.find((s) => s && (s.conversation_id || s.session_id || s.id)), idx, b.rework_summary));
    }
    const rw = b.rework_summary || {}, editOps = Math.max(0, Math.round(Number(rw.edit_ops || 0))), rwLoops = Math.max(0, Math.round(Number(rw.rework_loops || 0)));
    ad.rework_takeaway = cleanTakeaway(ad.rework_takeaway) || cleanTakeaway(ad.rework_verdict) || (ad.hotspots.length ? `Edit churn concentrates in ${ad.hotspots[0].project_name} (${ad.hotspots[0].module_label}); ${rwLoops} rework loops across ${editOps.toLocaleString()} edits.` : (editOps > 0 ? `Planned iteration across ${editOps.toLocaleString()} edits (${rwLoops} rework loops) with churn bounded to active sessions.` : "No file edits or rework loops recorded in this window."));
    ad.rework_verdict = ad.rework_takeaway;
    const es = b.error_summary, act = Number(es.active_run_errors?.count || 0), fts = Number(es.active_run_errors?.failed_tool_steps || 0), prb = Number(es.startup_probes?.count || 0);
    if (act === 0 && fts === 0) { ad.error_takeaway = null; ad.top_error_pattern = null; }
    else {
      const legacyPrb = prb > 0 && /auth_budget_offline|X-Bridge-Token/i.test(String(ad.top_error_pattern || ""));
      ad.error_takeaway = cleanTakeaway(ad.error_takeaway) || (!legacyPrb ? cleanTakeaway(ad.top_error_pattern) : "") || `Active-run failures center on stream timeouts and 5xx drops (${act} active errors${fts > 0 ? `, ${fts.toLocaleString()} failed tool steps` : ""})${prb > 0 ? `; ${prb} launcher auth probes are localhost startup checks.` : "."}`;
      ad.top_error_pattern = ad.error_takeaway;
    }
    ad.mcp_takeaway = cleanTakeaway(ad.mcp_takeaway) || cleanTakeaway(ad.idle_mcp_summary) || (ad.unused_count > 0 ? `${ad.unused_count} enabled ${ad.unused_count === 1 ? "MCP" : "MCPs"} (${ad.unused_schema_kb.toFixed(1)} KB schema) had 0 calls, led by ${ad.unused_mcps.slice(0, 3).map((u) => u.server).join(", ")}.` : "All enabled MCP servers recorded tool calls in this window.");
    ad.idle_mcp_summary = ad.mcp_takeaway;
    return b;
  }
  function scopeInsights(raw, proj, sessions, pSteps, shareRatio) {
    if (!raw || typeof raw !== "object") return raw;
    if (!raw.api_digest || !raw.error_summary?.active_run_errors) decorateInsights(raw);
    const pid = String(proj?.project_id || "").trim(), pname = String(proj?.project_name || pid || "Project").trim();
    const ad = (raw.api_digest && typeof raw.api_digest === "object") ? raw.api_digest : (raw.api_digest = {});
    ad.project_id = pid;
    const es = raw.error_summary && typeof raw.error_summary === "object" ? raw.error_summary : null, ratio = pSteps <= 0 ? 0 : Math.max(0, Math.min(1, Number(shareRatio || 0)));
    if (es) {
      const prevAct = es.active_run_errors || {}, prevPrb = es.startup_probes || {};
      const nextPrb = pSteps <= 0 ? 0 : Math.round(Number(prevPrb.count || 0) * ratio), nextAct = pSteps <= 0 ? 0 : Math.round(Number(prevAct.count != null ? prevAct.count : (es.total_errors || 0)) * ratio);
      const nextFts = pSteps <= 0 ? 0 : (raw.rework_summary?.failed_tool_steps != null ? Math.max(0, Math.round(Number(raw.rework_summary.failed_tool_steps))) : Math.round(Number(prevAct.failed_tool_steps || 0) * ratio));
      es.startup_probes = Object.assign({}, prevPrb, { count: nextPrb, label: prevPrb.label || "Localhost Startup Auth Probes" });
      es.active_run_errors = Object.assign({}, prevAct, { count: nextAct, failed_tool_steps: nextFts });
      es.total_calls = pSteps <= 0 ? 0 : Math.max(0, Math.round(pSteps)); es.total_errors = nextAct + nextPrb;
      es.success_rate_pct = es.total_calls > 0 ? Number((((Math.max(0, es.total_calls - es.total_errors)) / es.total_calls) * 100).toFixed(2)) : (pSteps <= 0 ? null : 100);
      if (Array.isArray(es.by_category)) es.by_category = es.by_category.map((c) => { const cnt = pSteps <= 0 ? 0 : Math.round(Number(c?.count || 0) * ratio); return Object.assign({}, c, { count: cnt, last_5h: pSteps <= 0 ? 0 : Math.round(Number(c?.last_5h || 0) * ratio), last_7d: pSteps <= 0 ? 0 : Math.round(Number(c?.last_7d || 0) * ratio), pct_of_calls: es.total_calls > 0 ? Number(((cnt / es.total_calls) * 100).toFixed(2)) : 0 }); });
    }
    const sessList = Array.isArray(sessions) && sessions.length ? sessions : (Array.isArray(proj?.sessions) ? proj.sessions : []);
    const rwLoops = Math.max(0, Number(raw.rework_summary?.rework_loops ?? proj?.rework_loops ?? proj?.rework_summary?.rework_loops ?? 0));
    const editOps = Math.max(0, Number(raw.rework_summary?.edit_ops ?? proj?.edit_ops ?? proj?.rework_summary?.edit_ops ?? 0));
    if (pSteps <= 0) { ad.hotspots = []; ad.low_cache_sessions = []; }
    else {
      const matched = (Array.isArray(ad.hotspots) ? ad.hotspots : []).filter((h) => h && String(h.project_id || "").trim() === pid);
      const s0 = sessList[0] && (sessList[0].conversation_id || sessList[0].session_id || sessList[0].id) ? sessList[0] : null;
      ad.hotspots = matched.length ? matched : (s0 && rwLoops > 0 ? [buildHotspotItem(proj, s0, 0, raw.rework_summary)] : []);
      if (Array.isArray(ad.low_cache_sessions)) ad.low_cache_sessions = ad.low_cache_sessions.filter((c) => c && String(c.project_id || "").trim() === pid);
    }
    const tokens = new Set([pid, proj?.slug, proj?.repo_slug, pname].filter(Boolean).map((x) => String(x).trim().toLowerCase()));
    [...(proj?.workspaces || []), ...sessList.map((s) => s?.workspace_path || s?.workspace_short)].forEach((w) => addPathTokens(tokens, w));
    ad.unused_mcps = (Array.isArray(ad.unused_mcps) ? ad.unused_mcps : []).filter((u) => {
      if (!u) return false;
      if (String(u.scope || "global").toLowerCase() !== "workspace") return true;
      const wsToks = new Set(); (Array.isArray(u.workspaces) ? u.workspaces : []).forEach((w) => addPathTokens(wsToks, w));
      const hitArr = (arr) => (Array.isArray(arr) ? arr : []).some((x) => tokens.has(String(x || "").trim().toLowerCase()));
      return hitArr(u.project_ids) || hitArr(u.workspace_names) || Array.from(wsToks).some((t) => tokens.has(t)) || Boolean(u.project_id && tokens.has(String(u.project_id).trim().toLowerCase()));
    });
    ad.unused_count = ad.unused_mcps.length; ad.unused_schema_kb = r1(ad.unused_mcps.reduce((s, r) => s + Number(r.schema_kb || 0), 0));
    const piMap = ad.project_insights && typeof ad.project_insights === "object" ? ad.project_insights : {}, pi = (pid && piMap[pid]) || (proj?.slug && piMap[proj.slug]) || null;
    ad.rework_takeaway = (pi && cleanTakeaway(pi.rework_takeaway)) || (pSteps <= 0 || editOps <= 0 ? `${pname} recorded no file edits in this window.` : (ad.hotspots.length ? `${pname} logged ${rwLoops} rework loops across ${editOps.toLocaleString()} edits, led by ${ad.hotspots[0].session_short_id} (${ad.hotspots[0].module_label}).` : `${pname} logged ${rwLoops} rework loops across ${editOps.toLocaleString()} edits with churn well contained.`));
    ad.rework_verdict = ad.rework_takeaway;
    const act = Number(es?.active_run_errors?.count || 0), fts = Number(es?.active_run_errors?.failed_tool_steps || 0), prb = Number(es?.startup_probes?.count || 0);
    ad.error_takeaway = (pi && "error_takeaway" in pi) ? (pi.error_takeaway == null ? null : (cleanTakeaway(pi.error_takeaway) || null)) : ((act <= 0 && fts <= 0) ? null : `${pname} saw ${act} active-run errors${fts > 0 ? ` and ${fts} failed tool steps` : ""}${prb > 0 ? ` (${prb} startup probes separated)` : ""}.`);
    ad.top_error_pattern = ad.error_takeaway;
    ad.mcp_takeaway = (pi && cleanTakeaway(pi.mcp_takeaway)) || (ad.unused_count > 0 ? `${ad.unused_count} scoped ${ad.unused_count === 1 ? "MCP" : "MCPs"} (${ad.unused_schema_kb.toFixed(1)} KB schema) had 0 calls in ${pname}: ${ad.unused_mcps.slice(0, 3).map((u) => u.server).join(", ")}${ad.unused_count > 3 ? ` (+${ad.unused_count - 3} more)` : ""}.` : `All scoped MCP servers in ${pname} recorded tool calls in this window.`);
    ad.idle_mcp_summary = ad.mcp_takeaway;
    return raw;
  }

  function decorate(payload) {
    if (!payload || typeof payload !== "object") return payload;
    const isLive = resolveLiveFlag(payload);
    payload.live = isLive;
    if (payload.period && typeof payload.period === "object") payload.period.live = isLive;
    decorateModels(payload.model_usage_vs_target, isLive);
    decorateModels(payload.model_balance, isLive);
    decorateSubagents(payload.subagent_list, isLive);
    decorateProjects(payload.project_hierarchy, isLive);
    buildDemoModelBreakdown(payload);
    return payload;
  }

  const api = { decorate, decorateInsights, scopeInsights };
  if (typeof window !== "undefined") {
    window.V9DemoRecent = api;
    window.AgyV9 = window.AgyV9 || {};
    window.AgyV9.DemoRecent = api;
  }
})();
