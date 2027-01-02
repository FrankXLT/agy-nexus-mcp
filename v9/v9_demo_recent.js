/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 - Deterministic Synthetic Rolling 5h/7d Decorator for Demo Snapshots */
(() => {
  const SHORT_LABELS = {
    carbon: "Carbon 4", neon: "Neon 4", argon: "Argon 4", hydrogen: "Hydrogen 4", helium: "Helium",
    flash_3_8: "Flash 3.8", claude_opus_5_5: "Opus 5.5", claude_sonnet_5_5: "Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120",
  };
  const CANON_MODELS = {
    carbon: "Gemini 4 Carbon", neon: "Gemini 4 Neon", argon: "Gemini 4 Argon", hydrogen: "Gemini 4 Hydrogen", helium: "Gemini Helium",
    flash_3_8: "Gemini 3.8 Flash", claude_opus_5_5: "Claude Opus 5.5", claude_sonnet_5_5: "Claude Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B",
  };
  const CANON_RULES = [
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?hydrogen(?:\s*4)?$/i, "Gemini 4 Hydrogen"],
    [/^(?:gemini[\s_.-]*)?helium(?:\s*4)?$/i, "Gemini Helium"],
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?carbon(?:\s*4)?$/i, "Gemini 4 Carbon"],
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?neon(?:\s*4)?$/i, "Gemini 4 Neon"],
    [/^(?:gemini[\s_.-]*4[\s_.-]*)?argon(?:\s*(?:4|pro))?$/i, "Gemini 4 Argon"],
    [/^(?:gemini[\s_.-]*3[\s_.-]*8[\s_.-]*flash|flash[\s_.-]*3[\s_.-]*8|flash)$/i, "Gemini 3.8 Flash"],
    [/^(?:claude[\s_.-]*)?(?:sonnet[\s_.-]*5[\s_.-]*5|5[\s_.-]*5[\s_.-]*sonnet|sonnet)$/i, "Claude Sonnet 5.5"],
    [/^(?:claude[\s_.-]*)?(?:opus[\s_.-]*5[\s_.-]*5|5[\s_.-]*5[\s_.-]*opus|opus)$/i, "Claude Opus 5.5"],
    [/^(?:gpt[\s_.-]*oss(?:[\s_.-]*120b)?|gpt[\s_.-]*120b|gpt_oss_120b)$/i, "GPT-OSS 120B"],
  ];
  const GOOGLE_KEYS = new Set(["carbon", "neon", "argon", "hydrogen", "helium", "flash_3_8"]);
  const DEPRECATED_MODEL_KEYS = new Set(["argon", "flash_3_8", "gpt_oss_120b"]);
  const MODEL_5H_WEIGHT = { carbon: 1.9, hydrogen: 2.2, helium: 1.55, neon: 1.4, argon: 0.72, flash_3_8: 1.15, claude_sonnet_5_5: 1.35, claude_opus_5_5: 0.9, gpt_oss_120b: 0.0 };
  const MODEL_7D_WEIGHT = { carbon: 1.3, hydrogen: 1.5, helium: 1.3, neon: 1.25, argon: 0.92, flash_3_8: 1.05, claude_sonnet_5_5: 1.2, claude_opus_5_5: 1.0, gpt_oss_120b: 0.8 };
  const ROLE_MODELS = {
    "gemini-surgeon": { "5h": ["helium"], "7d": ["helium", "neon"] },
    "repo-scout": { "5h": ["helium"], "7d": ["helium", "hydrogen"] },
    "test-auditor": { "5h": ["helium"], "7d": ["helium"] },
    "gemini-specialist": { "5h": ["neon"], "7d": ["neon", "helium"] },
    "lead-architect": { "5h": [], "7d": ["carbon"] },
    "swarm-orchestrator": { "5h": ["carbon"], "7d": ["carbon", "neon"] },
    "primary-sentinel": { "5h": ["carbon"], "7d": ["carbon", "argon"] },
    "secondary-sentinel": { "5h": ["neon"], "7d": ["neon", "carbon"] },
    "partner-specialist": { "5h": ["claude_sonnet_5_5"], "7d": ["claude_sonnet_5_5"] },
    "partner-backup": { "5h": [], "7d": ["claude_sonnet_5_5"] },
    "partner-sentinel": { "5h": ["claude_sonnet_5_5"], "7d": ["claude_sonnet_5_5", "carbon"] },
  };
  const r1 = (v) => Number((Number(v || 0)).toFixed(1));
  const r2 = (v) => Number((Number(v || 0)).toFixed(2));
  const r4 = (v) => Number((Number(v || 0)).toFixed(4));
  const hashStr = (s) => {
    let h = 2166136261;
    for (let i = 0; i < String(s || "").length; i += 1) { h ^= String(s).charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  };
  function canonModelLabel(raw, keyHint) {
    const cleaned = String(raw == null ? "" : raw).replace(/\s*\((?:inherit|inherited)\)\s*/gi, " ").replace(/\s+/g, " ").trim();
    const probe = cleaned || String(keyHint || "").trim();
    if (!probe) return "";
    if (CANON_MODELS[probe.toLowerCase()]) return CANON_MODELS[probe.toLowerCase()];
    for (let i = 0; i < CANON_RULES.length; i += 1) if (CANON_RULES[i][0].test(probe)) return CANON_RULES[i][1];
    return cleaned || probe;
  }

  function resolveLiveFlag(payload) {
    if (payload.live === false || (payload.period && payload.period.live === false)) return false;
    const p = payload.period || {}, tf = String(p.timeframe || "").trim().toLowerCase(), off = Number(p.offset || 0), key = String(p.key || "").trim().toLowerCase();
    if (tf === "month" && off < 0) return false;
    if (key === "last_month" || /^month_\d{4}_\d{2}$/.test(key)) return false;
    return true;
  }

  function makeWindowObj(st, tk, cm, totSt, totTk, totCm, isLive) {
    return {
      steps: Math.round(st), tokens: Math.round(tk), cost_micros: Math.round(cm), cost_usd: r4(cm / 1e6),
      steps_pct: totSt > 0 ? r1((st / totSt) * 100) : 0, tokens_pct: totTk > 0 ? r1((tk / totTk) * 100) : 0,
      cost_pct: totCm > 0 ? r1((cm / totCm) * 100) : 0, share_pct: totSt > 0 ? r1((st / totSt) * 100) : 0, live: isLive,
    };
  }

  function attachWindowTriples(rows, rawList, isLive) {
    const t5 = rawList.reduce((a, r) => [a[0] + r.s5, a[1] + r.t5, a[2] + r.c5], [0, 0, 0]);
    const t7 = rawList.reduce((a, r) => [a[0] + r.s7, a[1] + r.t7, a[2] + r.c7], [0, 0, 0]);
    // Deterministic prior-window scale per row (0.55x..1.35x) so prev -> now carets visibly move in demos.
    const prevScale = (idx, salt) => 0.55 + (((idx + 1) * 37 + salt * 11) % 9) * 0.1;
    const prevRaw = rawList.map((r, idx) => {
      const k5 = prevScale(idx, 1), k7 = prevScale(idx, 2);
      return { s5: Math.round(r.s5 * k5), t5: Math.round(r.t5 * k5), c5: Math.round(r.c5 * k5), s7: Math.round(r.s7 * k7), t7: Math.round(r.t7 * k7), c7: Math.round(r.c7 * k7) };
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
      const w5 = MODEL_5H_WEIGHT[mk] != null ? MODEL_5H_WEIGHT[mk] : 1.0, w7 = MODEL_7D_WEIGHT[mk] != null ? MODEL_7D_WEIGHT[mk] : 1.0;
      const f7 = Math.min(0.45, 0.24 * w7), f5 = w5 > 0 ? Math.min(f7 * 0.72, 0.032 * w5) : 0;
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
      model_key: mk, label: canonModelLabel(mk),
      steps: Math.max(1, Math.round(st * weights[idx])), tokens: Math.round(tk * weights[idx]), cost_micros: Math.round(cm * weights[idx]), pct: r1(weights[idx] * 100),
    }));
  }

  function decorateSubagents(rows, isLive) {
    if (!Array.isArray(rows) || !rows.length) return;
    const raw = rows.map((s) => {
      const role = String(s.role || ""), st = Math.max(0, Number(s.steps || 0)), tk = Math.max(0, Number(s.tokens || 0)), cm = Math.max(0, Math.round(Number(s.est_cost_usd || 0) * 1e6));
      if (st <= 0) return { s5: 0, t5: 0, c5: 0, s7: 0, t7: 0, c7: 0 };
      const spec = ROLE_MODELS[role], h = hashStr(role), active5h = spec ? spec["5h"].length > 0 : (h % 3 !== 0 && Number(s.runs || 0) >= 2);
      const f7 = 0.22 + ((h % 13) * 0.012), f5 = active5h ? (0.025 + ((h % 9) * 0.004)) : 0;
      return {
        s5: f5 > 0 ? Math.max(1, Math.round(st * f5)) : 0, t5: f5 > 0 ? Math.round(tk * f5) : 0, c5: f5 > 0 ? Math.round(cm * f5) : 0,
        s7: Math.max(1, Math.round(st * f7)), t7: Math.round(tk * f7), c7: Math.round(cm * f7),
      };
    });
    attachWindowTriples(rows, raw, isLive);
    rows.forEach((s) => {
      const role = String(s.role || ""), dom = String(s.dominant_model_key || "argon");
      s.dominant_model_label = canonModelLabel(s.dominant_model_label || dom, dom);
      const spec = ROLE_MODELS[role] || { "5h": [dom], "7d": dom === "argon" ? ["argon", "carbon"] : [dom] };
      s.recent_models = { "5h": buildRecentModelsWindow(spec["5h"], s.last_5h), "7d": buildRecentModelsWindow(spec["7d"], s.last_7d) };
    });
  }

  function buildPoolSplitWin(winObj, pid, winName, isIdle) {
    const st = Number(winObj.steps || 0), tk = Number(winObj.tokens || 0), cm = Number(winObj.cost_micros || 0);
    if (isIdle || st <= 0) {
      return { google_pct: 0, partner_pct: 0, google_steps: 0, partner_steps: 0, google_tokens: 0, partner_tokens: 0, google_cost_micros: 0, partner_cost_micros: 0, top_models: [] };
    }
    const h = hashStr(`${pid}:${winName}`), gRatio = winName === "5h" ? [1.0, 0.88, 0.76, 0.65][h % 4] : [0.92, 0.82, 0.71, 0.62][h % 4];
    const gPct = r1(gRatio * 100), pPct = r1(Math.max(0, 100 - gPct)), gPool = ["carbon", "hydrogen", "helium", "neon", "argon", "flash_3_8"];
    const m1 = gPool[h % gPool.length], m2 = gPool[(h + 2) % gPool.length];
    const pairs = pPct > 0 ? [[m1, r1(gPct * 0.68)], ["claude_sonnet_5_5", pPct], [m2, r1(gPct - r1(gPct * 0.68))]] : [[m1, 70.0], [m2, 30.0]];
    const topModels = pairs.filter(([, pct]) => pct > 0).map(([mk, pct]) => {
      const isG = GOOGLE_KEYS.has(mk);
      return { model_key: mk, label: SHORT_LABELS[mk] || mk, steps: Math.max(1, Math.round((st * pct) / 100)), tokens: Math.round((tk * pct) / 100), cost_micros: Math.round((cm * pct) / 100), pct, pool_key: isG ? "google" : "partner", pool: isG ? "Google" : "Partner" };
    }).sort((a, b) => b.pct - a.pct);
    return {
      google_pct: gPct, partner_pct: pPct, google_steps: Math.round(st * gRatio), partner_steps: Math.max(0, st - Math.round(st * gRatio)),
      google_tokens: Math.round(tk * gRatio), partner_tokens: Math.max(0, tk - Math.round(tk * gRatio)),
      google_cost_micros: Math.round(cm * gRatio), partner_cost_micros: Math.max(0, cm - Math.round(cm * gRatio)), top_models: topModels,
    };
  }

  function decorateProjects(projHier, isLive) {
    if (!projHier || typeof projHier !== "object") return;
    const allProjs = [...(projHier.top_projects || []), ...(projHier.idle_projects || [])].filter(Boolean);
    if (!allProjs.length) return;
    const raw = allProjs.map((p, idx) => {
      const st = Math.max(0, Number(p.window_steps || 0)), tk = Math.max(0, Number(p.window_tokens || 0)), cm = Math.max(0, Math.round(Number(p.window_cost_usd || 0) * 1e6));
      if (p.is_idle || st <= 0) return { s5: 0, t5: 0, c5: 0, s7: 0, t7: 0, c7: 0 };
      const h = hashStr(p.project_id || p.project_name || String(idx)), has5h = idx < 6 || (h % 3 === 0);
      const f7 = 0.24 + ((h % 11) * 0.015), f5 = has5h ? (0.024 + ((h % 7) * 0.006)) : 0;
      return {
        s5: f5 > 0 ? Math.max(1, Math.round(st * f5)) : 0, t5: f5 > 0 ? Math.round(tk * f5) : 0, c5: f5 > 0 ? Math.round(cm * f5) : 0,
        s7: Math.max(1, Math.round(st * f7)), t7: Math.round(tk * f7), c7: Math.round(cm * f7),
      };
    });
    attachWindowTriples(allProjs, raw, isLive);
    allProjs.forEach((p) => {
      const idle = Boolean(p.is_idle) || Number(p.window_steps || 0) <= 0, pid = String(p.project_id || p.project_name || "");
      p.recent_pool_split = { "5h": buildPoolSplitWin(p.last_5h, pid, "5h", idle), "7d": buildPoolSplitWin(p.last_7d, pid, "7d", idle) };
    });
  }

  function buildDemoModelBreakdown(payload) {
    if (!payload.project_scope) return;
    const rows = Array.isArray(payload.model_usage_vs_target) ? payload.model_usage_vs_target : [];
    const totSt = rows.reduce((a, r) => a + Math.max(0, Number(r.actual_calls || 0)), 0);
    const totTk = rows.reduce((a, r) => a + Math.max(0, Number(r.est_tokens || 0)), 0);
    const totCost = rows.reduce((a, r) => a + Math.max(0, Number(r.est_cost_usd || 0)), 0);
    const breakdown = rows.map((r) => {
      const st = Math.max(0, Number(r.actual_calls || 0)), tk = Math.max(0, Number(r.est_tokens || 0)), usd = Math.max(0, Number(r.est_cost_usd || 0)), cm = Math.round(usd * 1e6);
      const stPct = totSt > 0 ? r1((st / totSt) * 100) : r1(r.actual_pct || 0), tkPct = totTk > 0 ? r1((tk / totTk) * 100) : r1(r.token_share_pct || 0), csPct = totCost > 0 ? r1((usd / totCost) * 100) : r1(r.cost_share_pct || 0);
      const mk = String(r.model_key || r.key || ""), isDep = r.deprecated != null ? Boolean(r.deprecated) : DEPRECATED_MODEL_KEYS.has(mk);
      const pk = r.pool_key || (String(r.pool || "").toLowerCase().includes("partner") ? "partner" : "google");
      return {
        model_key: r.model_key, label: r.label, short_label: r.short_label || SHORT_LABELS[r.model_key] || r.label,
        pool: pk === "partner" ? "Partner" : "Google", pool_key: pk, steps: st, actual_calls: st, tokens: tk, est_tokens: tk,
        cost_micros: cm, cost_usd: r4(usd), steps_pct: stPct, tokens_pct: tkPct, cost_pct: csPct, share_pct: stPct,
        deprecated: isDep, sunset_date: isDep ? (r.sunset_date || "2026-11-30") : null, last_5h: r.last_5h, last_7d: r.last_7d,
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
    normalizeCanonicalModels(b);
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

  const WIRE_PRODUCTS = ["Antigravity IDE", "Gemini Web / Cloud"];
  const WIRE_SEED = [
    [0, "agy-praxis-mcp", "polyglot_outline", 12, 1.15], [1, "gemini-api-docs", "query_docs", 28, 2.10], [0, "serena", "replace_symbol_body", 36, 3.10],
    [1, "gemini-web", "url_context", 195, 4.30], [0, "agy-praxis-mcp", "praxis_handoff_inbox", 15, 2.30], [1, "agy-nexus-mcp", "cloud_review", 2400, 18.60],
    [0, "portainer", "StackList", 112, 7.20], [1, "gemini-web", "web_search", 1950, 17.60], [0, "agy-praxis-mcp", "polyglot_search", 142, 9.60],
    [1, "gemini-api-docs", "query_docs", 92, 5.60], [0, "serena", "find_symbol", 82, 4.80], [1, "gemini-web", "url_context", 740, 10.80],
    [0, "chrome-devtools", "take_screenshot", 1340, 18.20], [1, "agy-nexus-mcp", "cloud_review", 920, 12.10], [0, "agy-praxis-mcp", "polyglot_outline", 64, 5.40],
    [1, "gemini-web", "web_search", 640, 11.20], [0, "serena", "replace_symbol_body", 168, 6.75], [1, "gemini-api-docs", "query_docs", 310, 9.80],
    [0, "agy-praxis-mcp", "praxis_handoff_inbox", 52, 4.95], [1, "agy-nexus-mcp", "cloud_review", 1680, 16.50], [0, "portainer", "StackList", 520, 14.60],
    [1, "gemini-web", "url_context", 1520, 16.20], [0, "serena", "find_symbol", 225, 10.50], [1, "gemini-web", "web_search", 1180, 15.40],
    [0, "agy-praxis-mcp", "polyglot_search", 46, 4.25], [0, "chrome-devtools", "take_screenshot", 410, 13.80], [1, "gemini-web", "web_search", 260, 5.80],
    [0, "serena", "find_symbol", 24, 1.60], [1, "agy-nexus-mcp", "cloud_review", 480, 6.90], [0, "agy-praxis-mcp", "polyglot_search", 18, 1.85],
  ];
  function buildTopSubtools(calls) {
    const totB = calls.reduce((s, r) => s + Number(r.bytes || 0), 0), totC = calls.length, acc = new Map();
    calls.forEach((r) => {
      const srv = String(r.server || "agy-nexus"), sub = String(r.subtool || r.tool || "call"), key = `${srv}\0${sub}`;
      let g = acc.get(key);
      if (!g) { g = { server: srv, subtool: sub, calls: 0, bytes: 0, kb: 0, mkb: 0, ms: 0, mms: 0, u20: 0, durs: [], prods: new Map() }; acc.set(key, g); }
      const b = Number(r.bytes || 0), kb = Number(r.kb || 0), ms = Number(r.duration_ms || 0), prod = String(r.product || WIRE_PRODUCTS[0]);
      g.calls += 1; g.bytes += b; g.kb += kb; g.mkb = Math.max(g.mkb, kb); g.ms += ms; g.mms = Math.max(g.mms, ms);
      g.durs.push(ms); g.u20 += r.under_20kb_budget === false ? 0 : 1; g.prods.set(prod, (g.prods.get(prod) || 0) + 1);
    });
    return Array.from(acc.values()).map((g) => {
      const sorted = g.durs.slice().sort((a, b) => a - b), p95 = sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(sorted.length * 0.95) - 1))] || 0;
      const topProd = Array.from(g.prods.entries()).sort((a, b) => b[1] - a[1])[0][0];
      return {
        server: g.server, subtool: g.subtool, display_name: `${g.server}:${g.subtool}`, product: topProd, calls: g.calls, bytes: g.bytes,
        wire_share_pct: r1(totB > 0 ? (g.bytes / totB) * 100 : (g.calls / Math.max(1, totC)) * 100),
        avg_kb: r2(g.kb / g.calls), max_kb: r2(g.mkb), avg_ms: r1(g.ms / g.calls), p95_ms: r1(p95), max_ms: r1(g.mms), under_20kb_pct: r1((g.u20 / g.calls) * 100),
      };
    }).sort((a, b) => (b.calls - a.calls) || (b.bytes - a.bytes) || a.display_name.localeCompare(b.display_name));
  }
  function decorateWireTelemetry(b) {
    const prev = b.wire_telemetry && typeof b.wire_telemetry === "object" ? b.wire_telemetry : {};
    const p = b.period || {}, tf = String(p.timeframe || "").toLowerCase();
    const sMs = p.start_date ? Date.parse(`${String(p.start_date).slice(0, 10)}T00:00:00Z`) : NaN;
    const eMs = p.end_date ? Date.parse(`${String(p.end_date).slice(0, 10)}T23:59:59Z`) : NaN;
    const spanDays = Number(p.total_days || p.window_days || (Number.isFinite(sMs) && Number.isFinite(eMs) ? Math.max(1, Math.round((eMs - sMs) / 86400000) + 1) : 0))
      || (tf === "year" ? 180 : (tf === "quarter" ? 75 : (tf === "month" ? 21 : 7)));
    const targetN = spanDays <= 7 ? 48 : (spanDays <= 35 ? 160 : (spanDays <= 100 ? 420 : 900));
    if (Array.isArray(prev.window_calls) && prev.window_calls.length >= targetN && Array.isArray(prev.top_subtools) && prev.top_subtools.length > 0) {
      if (!Array.isArray(prev.recent_calls) || prev.recent_calls.length < targetN) prev.recent_calls = prev.window_calls.slice().reverse();
      if (prev.plotted_calls_count == null) prev.plotted_calls_count = prev.window_calls.length;
      if (prev.truncated == null) prev.truncated = false;
      return;
    }
    const spanEndMs = Number.isFinite(eMs) ? eMs : Date.UTC(2026, 11, 8, 22, 45, 0);
    const spanStartMs = Number.isFinite(sMs) && sMs <= spanEndMs ? sMs : spanEndMs - Math.max(1, spanDays) * 86400000;
    const spanDurMs = Math.max(60000, spanEndMs - spanStartMs), winCalls = [], byProd = {};
    let kbSum = 0, maxKb = 0, totTok = 0, u20 = 0;
    for (let i = 0; i < targetN; i += 1) {
      const [pi, srv, sub, baseMs, baseKb] = WIRE_SEED[i % WIRE_SEED.length];
      const h1 = hashStr(`${tf}:${spanDays}:${i}:${srv}:${sub}`), h2 = hashStr(`w:${i}:${baseMs}:${baseKb}`);
      const u1 = (h1 % 10000) / 10000, u2 = ((h1 >>> 14) % 10000) / 10000, u3 = (h2 % 10000) / 10000;
      const ms = Math.max(8, Math.round(baseMs * (0.65 + u1 * 0.85)));
      const rawKb = baseKb > 17 && (i % 53 === 0) ? 20.6 + u2 * 2.8 : Math.min(19.8, Math.max(0.45, baseKb * (0.72 + u2 * 0.56)));
      const bytes = Math.round(rawKb * 1024), cKb = r2(bytes / 1024), under20 = cKb <= 20, estTok = Math.max(1, Math.round(bytes / 4));
      const ts = new Date(Math.round(spanStartMs + ((i + 0.1 + u3 * 0.8) / targetN) * spanDurMs)).toISOString(), prod = WIRE_PRODUCTS[pi];
      if (under20) u20 += 1;
      kbSum += cKb; maxKb = Math.max(maxKb, cKb); totTok += estTok;
      const bp = byProd[prod] || (byProd[prod] = { calls: 0, tokens: 0, bytes: 0, kb: 0 });
      bp.calls += 1; bp.tokens += estTok; bp.bytes += bytes; bp.kb = r2(bp.bytes / 1024);
      winCalls.push({ ts, rpc: "tools/call", server: srv, subtool: sub, tool: sub, product: prod, bytes, kb: cKb, est_tokens: estTok, under_20kb_budget: under20, duration_ms: ms });
    }
    b.wire_telemetry = Object.assign({}, prev, {
      total_recorded_calls: winCalls.length, plotted_calls_count: winCalls.length, truncated: false,
      avg_kb: r2(kbSum / winCalls.length), max_kb: r2(maxKb), total_mcp_tokens: totTok,
      budget_compliance_pct: r1((u20 / winCalls.length) * 100), by_product: byProd, protocol_handshakes: prev.protocol_handshakes || {},
      schema_servers: prev.schema_servers || prev.protocol_handshakes?.schema_servers || [],
      top_subtools: buildTopSubtools(winCalls), window_calls: winCalls, recent_calls: winCalls.slice().reverse(),
    });
  }
  function normalizeCanonicalModels(b) {
    const normRow = (r, keys) => {
      if (!r || typeof r !== "object") return;
      const mk = r.model_key || r.dominant_model_key || "";
      keys.forEach((k) => { if (r[k] != null && String(r[k]).trim()) r[k] = canonModelLabel(r[k], mk); });
      if (mk && r.model_label == null && !keys.includes("label")) r.model_label = canonModelLabel(mk, mk);
    };
    (Array.isArray(b.subagent_list) ? b.subagent_list : []).forEach((s) => normRow(s, ["dominant_model_label", "model_label"]));
    (Array.isArray(b.home_billing?.role_cost_rows) ? b.home_billing.role_cost_rows : []).forEach((r) => normRow(r, ["dominant_model_label", "model_label"]));
    (Array.isArray(b.recent_activity) ? b.recent_activity : []).forEach((r) => normRow(r, ["model_label", "model", "dominant_model_label", "label"]));
    if (b.api_digest && typeof b.api_digest === "object") {
      if (b.api_digest.model_label || b.api_digest.model_key) b.api_digest.model_label = canonModelLabel(b.api_digest.model_label || b.api_digest.model_key, b.api_digest.model_key);
      (Array.isArray(b.api_digest.error_probe_split?.active_samples) ? b.api_digest.error_probe_split.active_samples : []).forEach((s) => normRow(s, ["model_label"]));
    }
    const es = b.error_summary && typeof b.error_summary === "object" ? b.error_summary : null;
    if (!es) return;
    (Array.isArray(es.by_category) ? es.by_category : []).forEach((c) => (Array.isArray(c?.top_models) ? c.top_models : []).forEach((tm) => normRow(tm, ["label", "model_label"])));
    (Array.isArray(es.stream_drops?.recent_drops) ? es.stream_drops.recent_drops : []).forEach((d) => normRow(d, ["model_label"]));
    (Array.isArray(es.canceled_interrupted?.recent) ? es.canceled_interrupted.recent : []).forEach((c) => normRow(c, ["model_label"]));
    (Array.isArray(es.active_run_errors?.samples) ? es.active_run_errors.samples : []).forEach((s) => normRow(s, ["model_label"]));
  }

  function decorateSpeed(payload) {
    return (typeof window !== "undefined" && (window.V9DemoSpeed || window.AgyV9?.DemoSpeed)?.decorateSpeed || ((p) => p))(payload);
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
    decorateWireTelemetry(payload);
    normalizeCanonicalModels(payload);
    decorateSpeed(payload);
    return payload;
  }

  const api = { decorate, decorateInsights, scopeInsights, decorateSpeed };
  if (typeof window !== "undefined") {
    window.V9DemoRecent = api;
    window.AgyV9 = window.AgyV9 || {};
    window.AgyV9.DemoRecent = api;
  }
})();
