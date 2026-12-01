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

  const api = { decorate };
  if (typeof window !== "undefined") {
    window.V9DemoRecent = api;
    window.AgyV9 = window.AgyV9 || {};
    window.AgyV9.DemoRecent = api;
  }
})();
