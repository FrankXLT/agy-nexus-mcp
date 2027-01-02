/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 - Deterministic Synthetic Speed, Cache & Deprecated Model Decorator */
(() => {
  const CANON_MODELS = {
    carbon: "Gemini 4 Carbon", neon: "Gemini 4 Neon", argon: "Gemini 4 Argon", hydrogen: "Gemini 4 Hydrogen",
    helium: "Gemini Helium", flash_3_8: "Gemini 3.8 Flash", claude_opus_5_5: "Claude Opus 5.5",
    claude_sonnet_5_5: "Claude Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B",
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
  const ROLE_DEFAULT_MODEL = { "gemini-surgeon": "hydrogen", "repo-scout": "helium", "test-auditor": "hydrogen", "rapid-prototyper": "helium", "gemini-specialist": "neon", "lead-architect": "carbon", "swarm-orchestrator": "carbon", "primary-sentinel": "carbon", "secondary-sentinel": "neon", "partner-specialist": "claude_sonnet_5_5", "partner-backup": "claude_sonnet_5_5", "partner-sentinel": "claude_sonnet_5_5" };
  const ROLE_EFF = { "lead-architect": "H", "swarm-orchestrator": "M", "primary-sentinel": "H", "partner-sentinel": "H", "partner-specialist": "M", "gemini-surgeon": "H", "gemini-specialist": "M", "repo-scout": "M", "secondary-sentinel": "H", "test-auditor": "L", "rapid-prototyper": "H", "partner-backup": "M" };
  const EFF_LBL = { L: "Low", M: "Medium", H: "High" };
  const MODEL_CACHE_BASE = { carbon: 84.5, hydrogen: 82.0, neon: 81.0, helium: 79.5, claude_opus_5_5: 78.0, claude_sonnet_5_5: 76.5, argon: 74.0, flash_3_8: 72.5, gpt_oss_120b: 67.5 };
  const EFF_CACHE_DELTA = { H: 3.5, M: 0.5, L: -3.0 };
  const TIER_OFF = { L: { sps: 0.72, steps: 0.72, tok: 0.64, cache: -3.6, clean: 1.8, surv: -2.2, rw: -1.4 }, M: { sps: 1.0, steps: 1.0, tok: 1.0, cache: 0.0, clean: 0.0, surv: 0.0, rw: 0.0 }, H: { sps: 1.26, steps: 1.24, tok: 1.44, cache: 3.4, clean: -1.3, surv: 2.0, rw: 1.1 } };
  const ALL_MODELS = ["hydrogen", "carbon", "neon", "helium", "claude_sonnet_5_5", "claude_opus_5_5"];
  const USD_PER_1M = {
    helium: { in: 0.12, ca: 0.012, out: 0.5 }, gpt_oss_120b: { in: 0.25, ca: 0.05, out: 0.9 }, flash_3_8: { in: 0.35, ca: 0.035, out: 1.5 },
    hydrogen: { in: 1.0, ca: 0.1, out: 5.0 }, neon: { in: 2.0, ca: 0.2, out: 10.0 }, claude_sonnet_5_5: { in: 3.0, ca: 0.3, out: 15.0 },
    argon: { in: 3.5, ca: 0.35, out: 17.5 }, carbon: { in: 6.0, ca: 0.6, out: 30.0 }, claude_opus_5_5: { in: 15.0, ca: 1.5, out: 75.0 },
  };

  const r1 = (v) => Number((Number(v || 0)).toFixed(1));
  const r2 = (v) => Number((Number(v || 0)).toFixed(2));
  const r4 = (v) => Math.round(Number(v || 0) * 1e4) / 1e4 || 0;
  const r6 = (v) => Math.round(Number(v || 0) * 1e6) / 1e6 || 0;
  const r6OrNull = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? r6(v) : null);
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, Number(v || 0)));
  const safeCnt = (v) => { const n = Number(v); return Number.isFinite(n) && n > 0 ? Math.max(1, Math.round(n)) : 1; };
  const numOr = (v, d = 0) => (v != null && v !== "" && Number.isFinite(Number(v)) ? Number(v) : d);
  const parseTs = (o) => Number(o?.last_updated_ts || 0) || Math.floor((Date.parse(o?.last_updated || "") || 0) / 1000) || 0;
  function resolveUsdRate(mk) {
    const raw = String(mk || "").trim().toLowerCase().replace(/[\s.-]+/g, "_");
    if (USD_PER_1M[raw]) return USD_PER_1M[raw];
    const lbl = canonModelLabel(raw, raw).toLowerCase().replace(/-/g, " ");
    for (const k of Object.keys(USD_PER_1M)) if (lbl.includes(k.replace(/^claude_|_\d.*|_120b$/g, "").replace(/_/g, " "))) return USD_PER_1M[k];
    return USD_PER_1M.hydrogen;
  }
  function calcRunCost(mk, eff, tk, ch, isRo) {
    const tok = Math.max(0, Number(tk || 0)), pr = resolveUsdRate(mk);
    if (tok <= 0) return { cu: 0, cs: 0 };
    const outShare = isRo ? (eff === "H" ? 0.055 : 0.04) : (eff === "H" ? 0.09 : (eff === "L" ? 0.05 : 0.07));
    const inTok = tok * (1 - outShare), cached = inTok * (clamp(ch ?? 78, 0, 100) / 100), uncached = inTok - cached, outTok = tok - inTok;
    return { cu: r6((uncached * pr.in + cached * pr.ca + outTok * pr.out) / 1e6), cs: r6((cached * Math.max(0, pr.in - pr.ca)) / 1e6) };
  }
  const srcTokPerRun = (src, runs) => {
    if (!src || typeof src !== "object") return 0;
    const avg = Number(src.avg_tokens_per_run || 0);
    if (avg > 0) return avg;
    const tot = Number(src.window_tokens ?? src.tokens ?? src.est_tokens ?? 0);
    return tot > 0 && runs > 0 ? tot / runs : 0;
  };
  function attachShares(rows) {
    if (!Array.isArray(rows) || !rows.length) return rows;
    const sum5 = rows.reduce((s, x) => s + Math.max(0, Number(x?.runs_5h) || 0), 0), sum7 = rows.reduce((s, x) => s + Math.max(0, Number(x?.runs_7d) || 0), 0);
    rows.forEach((x) => { if (x && typeof x === "object") { x.share_5h_pct = sum5 > 0 ? r1((Math.max(0, Number(x.runs_5h) || 0) / sum5) * 100) : 0; x.share_7d_pct = sum7 > 0 ? r1((Math.max(0, Number(x.runs_7d) || 0) / sum7) * 100) : 0; } });
    return rows;
  }
  const hashStr = (s) => { let h = 2166136261, str = String(s || ""); for (let i = 0; i < str.length; i += 1) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
  function canonModelLabel(raw, keyHint) {
    const cleaned = String(raw == null ? "" : raw).replace(/\s*\((?:inherit|inherited)\)\s*/gi, " ").replace(/\s+/g, " ").trim(), probe = cleaned || String(keyHint || "").trim();
    if (!probe) return "";
    if (CANON_MODELS[probe.toLowerCase()]) return CANON_MODELS[probe.toLowerCase()];
    for (let i = 0; i < CANON_RULES.length; i += 1) if (CANON_RULES[i][0].test(probe)) return CANON_RULES[i][1];
    return cleaned || probe;
  }
  function resolveCtx(helpers) {
    const h = helpers && typeof helpers === "object" ? helpers : {};
    return {
      hashStr: typeof h.hashStr === "function" ? h.hashStr : hashStr, r1: typeof h.r1 === "function" ? h.r1 : r1, r2: typeof h.r2 === "function" ? h.r2 : r2,
      canonModelLabel: typeof h.canonModelLabel === "function" ? h.canonModelLabel : canonModelLabel,
      GOOGLE_KEYS: h.GOOGLE_KEYS instanceof Set ? h.GOOGLE_KEYS : GOOGLE_KEYS, DEPRECATED_MODEL_KEYS: h.DEPRECATED_MODEL_KEYS instanceof Set ? h.DEPRECATED_MODEL_KEYS : DEPRECATED_MODEL_KEYS,
    };
  }
  const computeCachePct = (mk, eff, seedKey, ctx) => ctx.r1(clamp((MODEL_CACHE_BASE[mk] != null ? MODEL_CACHE_BASE[mk] : 75.0) + (EFF_CACHE_DELTA[eff] != null ? EFF_CACHE_DELTA[eff] : 0) + (((ctx.hashStr(`${seedKey}:${mk}:${eff}`) % 11) - 5) * 0.6), 62, 92));
  function allocInts(total, weights, caps) {
    const out = weights.map(() => 0), totW = weights.reduce((s, w) => s + Math.max(0, w), 0), rem = Math.max(0, Math.round(Number(total || 0)));
    if (rem <= 0 || totW <= 0) return out;
    for (let i = 0; i < weights.length; i += 1) out[i] = Math.min(caps ? caps[i] : rem, Math.floor((rem * Math.max(0, weights[i])) / totW));
    let left = rem - out.reduce((s, v) => s + v, 0);
    for (let pass = 0; left > 0 && pass < weights.length * 2; pass += 1) { const idx = pass % weights.length; if (!caps || out[idx] < caps[idx]) { out[idx] += 1; left -= 1; } }
    return out;
  }
  function spRow(base, sps, dm, st, cl, sv, rw, c5, c7, ch, ctx, tokPerRun) {
    const round1 = ctx ? ctx.r1 : r1, round2 = ctx ? ctx.r2 : r2, hFn = ctx ? ctx.hashStr : hashStr, cp = clamp(ch != null ? ch : 78, 0, 100), runs = Math.max(0, Math.round(Number(base.runs || 0)));
    const rawTpr = Number(tokPerRun) > 0 ? Number(tokPerRun) : srcTokPerRun(base, Math.max(1, runs)), tpr = Math.max(800, Math.round(rawTpr > 0 ? rawTpr : st * (1800 + (hFn(String(base.key || base.label || "")) % 1400))));
    return Object.assign(base, {
      avg_steps: round1(st), sec_per_step: round2(sps), median_dur_min: round2(dm), clean_pct: round1(cl), clean_5h_pct: c5, clean_7d_pct: c7,
      survival_pct: round1(sv), rework_rate_pct: round1(rw), cache_pct: round1(cp), median_clean_pct: round1(cl), median_survival_pct: round1(sv),
      median_rework_pct: round1(rw), median_cache_pct: round1(cp), tokens_per_run: tpr, median_tokens: tpr, total_tokens: Math.round(tpr * runs),
      p25_tokens: Math.max(500, Math.round(tpr * 0.68)), p75_tokens: Math.round(tpr * 1.42), p25_sps: round2(sps * 0.78), p75_sps: round2(sps * 1.26),
      p25_dur_min: round2(dm * 0.72), p75_dur_min: round2(dm * 1.34), p25_steps: round1(Math.max(1, st * 0.75)), p75_steps: round1(st * 1.3),
      p25_clean_pct: round1(Math.max(0, cl - 8)), p75_clean_pct: round1(Math.min(100, cl + 6)), p25_survival_pct: round1(Math.max(0, sv - 7)),
      p25_rework_pct: round1(Math.max(0, rw - 4)), p75_rework_pct: round1(Math.min(100, rw + 6)), p75_survival_pct: round1(Math.min(100, sv + 5)),
      p25_cache_pct: round1(Math.max(0, cp - 7)), p75_cache_pct: round1(Math.min(100, cp + 5)),
    });
  }
  function buildHorizons(row, seed, ctx) {
    const round1 = ctx ? ctx.r1 : r1, round2 = ctx ? ctx.r2 : r2, hFn = ctx ? ctx.hashStr : hashStr, spanRuns = Math.max(0, Math.round(Number(row.runs || 0)));
    const spanTpr = Math.max(800, Math.round(Number(row.tokens_per_run || row.median_tokens || (row.avg_steps || 10) * 2200)));
    const span = { runs: spanRuns, clean_pct: round1(row.clean_pct), cache_pct: round1(row.cache_pct), survival_pct: round1(row.survival_pct), rework_rate_pct: round1(row.rework_rate_pct), sec_per_step: round2(row.sec_per_step), median_dur_min: round2(row.median_dur_min), avg_steps: round1(row.avg_steps), tokens_per_run: spanTpr, median_tokens: spanTpr, total_tokens: Math.round(spanTpr * spanRuns) };
    const driftWin = (winRuns, tag, base, mult) => {
      if (winRuns <= 0) return null;
      const h = hFn(`${seed}:${tag}`), nz = (v, fb) => (Math.abs(v) < 0.01 ? fb : v);
      const dSps = nz((((h % 7) - 3) * 0.032) * mult, 0.045 * mult), dSt = nz(((((h >>> 3) % 7) - 3.2) * 0.035) * mult, -0.05 * mult);
      const dCl = nz(((((h >>> 6) % 7) - 3) * 0.75) * mult, 1.15 * mult), dCa = nz(((((h >>> 9) % 7) - 3) * 0.85) * mult, 1.25 * mult);
      const dSv = nz(((((h >>> 12) % 7) - 3) * 0.7) * mult, -1.05 * mult), dTk = nz(((((h >>> 18) % 7) - 3.3) * 0.08) * mult, -0.14 * mult);
      const sps = round2(Math.max(0.4, base.sec_per_step * (1 + dSps))), st = round1(Math.max(1, base.avg_steps * (1 + dSt))), cl = round1(clamp(base.clean_pct + dCl, 25, 99.8));
      const rw = round1(clamp(base.rework_rate_pct - (cl - base.clean_pct) * 0.85 + nz((((h >>> 15) % 5) - 2) * 0.35, 0.4), 0, 48));
      const rawRatio = clamp((st / Math.max(1, base.avg_steps)) * (1 + dTk), 0.48, 1.85), tokRatio = Math.abs(Math.log10(rawRatio)) < 0.08 ? (rawRatio < 1 ? 0.78 : 1.28) : rawRatio;
      const tpr = Math.max(800, Math.round(base.tokens_per_run * tokRatio)), rInt = Math.round(winRuns);
      return { runs: rInt, clean_pct: cl, cache_pct: round1(clamp(base.cache_pct + dCa, 40, 99)), survival_pct: round1(clamp(base.survival_pct + dSv, 35, 99)), rework_rate_pct: rw, sec_per_step: sps, median_dur_min: round2((st * sps) / 60), avg_steps: st, tokens_per_run: tpr, median_tokens: tpr, total_tokens: Math.round(tpr * rInt) };
    };
    const h7 = driftWin(Number(row.runs_7d || 0), "7d", span, 1.0), h5 = driftWin(Number(row.runs_5h || 0), "5h", h7 || span, 1.35);
    return { span, "7d": h7, "5h": h5 };
  }
  function withHorizons(row, seed, ctx) {
    const hz = buildHorizons(row, seed, ctx);
    row.horizons = hz; row.clean_7d_pct = hz["7d"] ? hz["7d"].clean_pct : null; row.clean_5h_pct = hz["5h"] ? hz["5h"].clean_pct : null;
    return row;
  }
  function pickTierSplits(row, h) {
    const dom = EFF_LBL[row.effort] ? row.effort : "M", runs = Math.max(1, Math.round(Number(row.runs || 0)));
    if (runs < 3) return [{ tier: dom, runs }];
    const sec = dom === "H" ? "M" : (dom === "L" ? "M" : (h % 2 === 0 ? "H" : "L"));
    if (runs < 6) { const rDom = Math.max(2, Math.min(runs - 1, Math.round(runs * 0.65))); return [{ tier: dom, runs: rDom }, { tier: sec, runs: runs - rDom }]; }
    const tert = ["L", "M", "H"].find((t) => t !== dom && t !== sec), cDom = Math.max(1, Math.min(runs - 2, Math.round(runs * (0.52 + (h % 9) * 0.012)))), cSec = Math.max(1, Math.min(runs - cDom - 1, Math.round(runs * (0.25 + ((h >>> 4) % 7) * 0.012))));
    return [{ tier: dom, runs: cDom }, { tier: sec, runs: cSec }, { tier: tert, runs: runs - cDom - cSec }];
  }
  function buildEffortMediansDemo(entities, kind, ctx) {
    const out = [];
    entities.forEach((row) => {
      if (!row || row.runs <= 0) return;
      const h = ctx.hashStr(`${kind}:${row.key}`), dom = EFF_LBL[row.effort] ? row.effort : "M", splits = pickTierSplits(row, h), weights = splits.map((s) => s.runs), caps = splits.map((s) => s.runs);
      const r7s = allocInts(row.runs_7d || 0, weights, caps), r5s = allocInts(row.runs_5h || 0, weights, r7s.map((v, i) => Math.min(caps[i], v))), rwS = allocInts(row.rework_runs || 0, weights, caps);
      const dOff = TIER_OFF[dom], baseTpr = Math.max(800, Number(row.tokens_per_run || row.median_tokens || row.avg_steps * 2200));
      splits.forEach((sp, i) => {
        const t = sp.tier, off = TIER_OFF[t], th = ctx.hashStr(`${kind}:${row.key}:${t}`);
        const sps = ctx.r2(Math.max(0.4, row.sec_per_step * (off.sps / dOff.sps) * (1 + (((th % 5) - 2) * 0.014)))), st = ctx.r1(Math.max(1, row.avg_steps * (off.steps / dOff.steps) * (1 + ((((th >>> 3) % 5) - 2) * 0.014)))), dm = ctx.r2((st * sps) / 60);
        const tpr = Math.max(800, Math.round(baseTpr * (off.tok / dOff.tok) * (1 + ((((th >>> 6) % 5) - 2) * 0.018))));
        const ch = ctx.r1(clamp(row.cache_pct + (off.cache - dOff.cache), 45, 98)), cl = ctx.r1(clamp(row.clean_pct + (off.clean - dOff.clean), 35, 99.5)), sv = ctx.r1(clamp(row.survival_pct + (off.surv - dOff.surv), 40, 99));
        const rw = ctx.r1(clamp(row.rework_rate_pct + (off.rw - dOff.rw) * (row.is_read_only ? 0.5 : 1), 0.3, 45));
        const extra = kind === "models" ? { model_key: row.model_key, active_roles: row.active_roles || [] } : kind === "projects" ? { project_id: row.project_id } : kind === "sessions" ? { conversation_id: row.conversation_id, project_id: row.project_id, short_id: row.short_id } : { role: row.key, model_key: row.model_key, model_label: ctx.canonModelLabel(row.model_key, row.model_key), active_roles: [row.key] };
        const tRow = spRow(Object.assign({ key: row.key, label: `${row.label} (${t})`, effort: t, effort_label: EFF_LBL[t], runs: sp.runs, runs_5h: r5s[i], runs_7d: r7s[i], rework_runs: rwS[i], is_read_only: Boolean(row.is_read_only), deprecated: Boolean(row.deprecated), sunset_date: row.deprecated ? (row.sunset_date || "2026-11-30") : null }, extra), sps, dm, st, cl, sv, rw, null, null, ch, ctx, tpr);
        out.push(withHorizons(tRow, `eff:${kind}:${row.key}:${t}`, ctx));
      });
    });
    return out.sort((a, b) => b.runs - a.runs || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0) || ("LMH".indexOf(a.effort) - "LMH".indexOf(b.effort)));
  }

  function buildRoleRow(s, ctx) {
    const role = String(s.role || s.key || "subagent"), h = ctx.hashStr(role), isScout = role === "repo-scout";
    const mk = isScout ? "helium" : String(s.dominant_model_key || ROLE_DEFAULT_MODEL[role] || "hydrogen");
    const ml = isScout ? "Gemini Helium" : ctx.canonModelLabel(s.dominant_model_label || mk, mk);
    const eff = isScout ? "M" : (ROLE_EFF[role] || ["L", "M", "H"][h % 3]);
    const isRo = Boolean(s.is_read_only || isScout || role === "test-auditor" || role === "lead-architect");
    const runs = Math.max(1, Math.round(Number(s.runs || 0))), stTot = Math.max(runs, Math.round(Number(s.steps || runs * (12 + (h % 16)))));
    const r7 = Math.max(1, Math.min(runs, Math.round(runs * (Number(s.last_7d?.steps || 0) > 0 ? Math.max(0.28, Math.min(0.82, s.last_7d.steps / stTot)) : 0.45 + (h % 5) * 0.07))));
    const r5 = Number(s.last_5h?.steps || 0) > 0 || h % 3 !== 0 ? Math.max(1, Math.min(r7, Math.round(r7 * (0.16 + (h % 4) * 0.06)))) : 0;
    const avgSt = stTot / runs, sps = (eff === "L" ? 1.85 : eff === "M" ? 2.95 : 4.25) + (h % 15) * 0.13, dm = (avgSt * sps) / 60;
    const eo = isRo ? 0 : Math.max(runs, Math.round(Number(s.edit_ops ?? stTot * 0.36)));
    const rl = isRo ? 0 : Math.max(0, Math.round(Number(s.rework_loops ?? Math.max(1, Math.round(eo * (0.05 + (h % 6) * 0.016))))));
    const rwRuns = Math.min(runs, Math.max(rl > 0 ? 1 : 0, Math.round(runs * (isRo ? 0.04 + (h % 3) * 0.02 : 0.08 + (h % 5) * 0.035))));
    const rwPct = eo > 0 ? Math.min(45, (rl / eo) * 100) : (rwRuns / runs) * 100, clPct = clamp(100 - rwPct, 0, 100);
    const gross = isRo ? 0 : Math.max(eo * 6, Math.round(eo * (14 + (h % 9))));
    const svPct = isRo ? 88 + (h % 8) : clamp(92 - rwPct * 0.42 + ((h % 5) - 2) * 1.4, 58, 97);
    const ch = computeCachePct(mk, eff, role, ctx), isReg = s.is_registered !== undefined ? Boolean(s.is_registered) : (role !== "self" && role !== "swarm-orchestrator" && Boolean(ROLE_DEFAULT_MODEL[role]));
    return withHorizons(spRow({
      key: role, label: String(s.label || role), effort: eff, effort_label: EFF_LBL[eff], model_key: mk, model_label: ml, is_registered: isReg,
      target_model_key: mk, target_model_label: ml, extra_model_count: 0, recent_models: s.recent_models || { "5h": [], "7d": [] },
      pool: ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner", deprecated: false, sunset_date: null, is_read_only: isRo, runs, runs_5h: r5, runs_7d: r7,
      rework_runs: rwRuns, rework_loops: rl, failed_steps: Math.max(0, Math.round(Number(s.failed_tool_steps ?? Math.floor(stTot * (0.01 + (h % 3) * 0.008))))),
      edit_ops: eo, gross_lines: gross, surv_lines: isRo ? 0 : Math.round((gross * svPct) / 100), survival_is_fallback: isRo || gross <= 0,
    }, sps, dm, avgSt, clPct, svPct, rwPct, null, null, ch, ctx, srcTokPerRun(s, runs)), `role:${role}`, ctx);
  }

  function buildExtraDepModelRow(m, mk, calls, ctx) {
    const h = ctx.hashStr(mk), eff = mk === "argon" ? "H" : (mk === "flash_3_8" ? "L" : (mk === "gpt_oss_120b" ? "M" : ["L", "M", "H"][h % 3]));
    const ml = ctx.canonModelLabel(m.label || m.model_label || mk, mk), runs = Math.max(2, Math.min(48, Math.round(calls / Math.max(8, 12 + (h % 8)))));
    const r7 = Number(m.last_7d?.steps || 0) > 0 ? Math.max(1, Math.min(runs, Math.round(runs * 0.35))) : 0;
    const r5 = Number(m.last_5h?.steps || 0) > 0 ? Math.max(1, Math.min(r7 || runs, Math.round(runs * 0.12))) : 0;
    const avgSt = Math.max(4, Math.min(32, calls / runs)), sps = (eff === "L" ? 1.85 : eff === "M" ? 2.95 : 4.25) + (h % 15) * 0.13, dm = (avgSt * sps) / 60;
    const eo = Math.max(runs, Math.round(calls * 0.34)), rl = Math.max(1, Math.round(eo * (0.06 + (h % 5) * 0.015)));
    const rwRuns = Math.min(runs, Math.max(1, Math.round(runs * (0.1 + (h % 4) * 0.03)))), rwPct = Math.min(45, (rl / eo) * 100), clPct = clamp(100 - rwPct, 0, 100);
    const gross = Math.max(eo * 6, Math.round(eo * (14 + (h % 9)))), svPct = clamp(92 - rwPct * 0.42 + ((h % 5) - 2) * 1.4, 58, 97), ch = computeCachePct(mk, eff, mk, ctx);
    return withHorizons(spRow({
      key: mk, label: ml, effort: eff, effort_label: EFF_LBL[eff], model_key: mk, model_label: ml, recent_models: { "5h": [], "7d": [] },
      pool: m.pool || (ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner"), deprecated: true, sunset_date: m.sunset_date || "2026-11-30", is_read_only: false,
      runs, runs_5h: r5, runs_7d: r7, rework_runs: rwRuns, rework_loops: rl, failed_steps: Math.max(0, Math.floor(calls * 0.012)),
      edit_ops: eo, gross_lines: gross, surv_lines: Math.round((gross * svPct) / 100), survival_is_fallback: false, active_roles: [], active_roles_summary: "Legacy / Retired",
    }, sps, dm, avgSt, clPct, svPct, rwPct, null, null, ch, ctx, srcTokPerRun(m, runs)), `model:${mk}`, ctx);
  }

  function buildModelRows(byRole, payload, ctx) {
    const mMap = new Map();
    byRole.forEach((x) => { const g = mMap.get(x.model_key) || []; g.push(x); mMap.set(x.model_key, g); });
    const byModel = Array.from(mMap.entries()).map(([mk, grp]) => {
      const sum = (k) => grp.reduce((s, x) => s + x[k], 0), tot = sum("runs"), w = (k) => grp.reduce((s, x) => s + x[k] * x.runs, 0) / tot;
      const topEff = grp.slice().sort((a, b) => b.runs - a.runs)[0].effort, roles = grp.map((x) => x.key).sort();
      const dep = ctx.DEPRECATED_MODEL_KEYS.has(mk) || grp.some((x) => x.deprecated);
      return withHorizons(spRow({
        key: mk, label: grp[0].model_label, effort: topEff, effort_label: EFF_LBL[topEff], model_key: mk, model_label: grp[0].model_label,
        recent_models: grp[0].recent_models, pool: grp[0].pool, deprecated: dep, sunset_date: dep ? (grp.find((x) => x.sunset_date)?.sunset_date || "2026-11-30") : null,
        is_read_only: grp.every((x) => x.is_read_only), runs: tot, runs_5h: sum("runs_5h"), runs_7d: sum("runs_7d"),
        rework_runs: sum("rework_runs"), rework_loops: sum("rework_loops"), failed_steps: sum("failed_steps"), edit_ops: sum("edit_ops"),
        gross_lines: sum("gross_lines"), surv_lines: sum("surv_lines"), survival_is_fallback: grp.every((x) => x.survival_is_fallback),
        active_roles: roles, active_roles_summary: roles.join(", "),
      }, w("sec_per_step"), w("median_dur_min"), w("avg_steps"), w("clean_pct"), w("survival_pct"), w("rework_rate_pct"), null, null, w("cache_pct"), ctx, w("tokens_per_run")), `model:${mk}`, ctx);
    });
    const extraDepModels = [];
    const rawM = [...(Array.isArray(payload.model_usage_vs_target) ? payload.model_usage_vs_target : []), ...(Array.isArray(payload.model_breakdown) ? payload.model_breakdown : [])];
    rawM.forEach((m) => {
      if (!m || typeof m !== "object") return;
      const mk = String(m.model_key || m.key || "").trim();
      if (!mk || mMap.has(mk)) return;
      const calls = Number(m.actual_calls != null ? m.actual_calls : (m.steps != null ? m.steps : (m.calls || 0)));
      if (!(ctx.DEPRECATED_MODEL_KEYS.has(mk) || Boolean(m.deprecated)) || !Number.isFinite(calls) || calls <= 0) return;
      const row = buildExtraDepModelRow(m, mk, calls, ctx);
      mMap.set(mk, [row]); byModel.push(row); extraDepModels.push(row);
    });
    return { byModel, extraDepModels };
  }

  function buildProjectRows(payload, byRole, byModel, ctx, genTs) {
    const ph = payload.project_hierarchy && typeof payload.project_hierarchy === "object" ? payload.project_hierarchy : {}, oth = ph.other_projects;
    const othList = Array.isArray(oth) ? oth : (oth && typeof oth === "object" && Array.isArray(oth.projects) ? oth.projects : []);
    const seen = new Set(), out = [], rolePool = byRole.map((r) => r.key), baseTs = Number(genTs) > 0 ? Math.floor(Number(genTs)) : Math.floor(Date.UTC(2026, 11, 8, 10, 45, 0) / 1000);
    const modelPool = byModel.filter((m) => !m.deprecated).map((m) => m.model_key);
    const pickRoles = (h) => (rolePool.length ? [0, 1, 2].map((k) => rolePool[(h + k) % rolePool.length]).filter((v, i, a) => a.indexOf(v) === i).join(", ") : "gemini-surgeon, repo-scout");
    [...(Array.isArray(ph.top_projects) ? ph.top_projects : []), ...othList].forEach((p, idx) => {
      if (!p || typeof p !== "object" || p.is_rollup || p.is_other || p.is_idle) return;
      const pid = String(p.project_id || p.id || "").trim();
      if (!pid || seen.has(pid)) return;
      const sessions = Array.isArray(p.sessions) ? p.sessions : [], stRaw = Number(p.steps ?? p.window_steps ?? p.total_steps ?? 0);
      if (stRaw <= 0 && Number(p.runs || 0) <= 0 && !sessions.length) return;
      seen.add(pid);
      const h = ctx.hashStr(pid), sessCnt = Math.max(sessions.length, Number(p.active_sessions_count || p.total_sessions || 0), 1);
      const stTot = Math.max(1, Math.round(stRaw || sessCnt * (18 + (h % 14)))), runs = Math.max(1, Number(p.runs || 0) > 0 ? Math.round(Number(p.runs)) : Math.max(sessCnt, Math.round(stTot / (22 + (h % 12)))));
      const st7 = Number(p.last_7d?.steps || 0), st5 = Number(p.last_5h?.steps || 0);
      const r7 = st7 > 0 ? Math.max(1, Math.min(runs, Math.round(runs * clamp(st7 / stTot, 0.08, 0.88)))) : (p.last_7d == null && runs >= 3 && h % 4 !== 0 ? Math.max(1, Math.round(runs * 0.35)) : 0);
      const r5 = st5 > 0 ? Math.max(1, Math.min(r7 || runs, Math.round((r7 || runs) * clamp(st5 / Math.max(1, st7 || stTot), 0.12, 0.45)))) : (p.last_5h == null && r7 > 1 && h % 3 === 0 ? Math.max(1, Math.round(r7 * 0.25)) : 0);
      const maxExplicitTs = Math.max(parseTs(p), ...sessions.map(parseTs)), synthOff = r5 > 0 ? Math.min(17400, 600 + (h % 12000) + idx * 180) : (r7 > 0 ? Math.min(597600, 21600 + (h % 500000) + idx * 3600) : 648000 + idx * 43200 + (h % 21600));
      const lastUpdatedTs = maxExplicitTs > 0 ? maxExplicitTs : Math.max(1, baseTs - synthOff), eff = ["L", "M", "H"][h % 3], avgSt = stTot / runs, sps = (eff === "L" ? 1.95 : eff === "M" ? 3.05 : 4.2) + (h % 13) * 0.12;
      const topMods = p.recent_pool_split?.["7d"]?.top_models || p.recent_pool_split?.["5h"]?.top_models || [];
      const mkList = Array.isArray(topMods) && topMods.length ? topMods.map((m) => String(m?.model_key || m?.key || m || "")).filter(Boolean) : [modelPool[h % Math.max(1, modelPool.length)] || ALL_MODELS[h % ALL_MODELS.length], ALL_MODELS[(h + 2) % ALL_MODELS.length]];
      const mk = String(p.dominant_model_key || mkList[0] || "hydrogen"), eo = Number(p.edit_ops || 0) > 0 ? Math.round(Number(p.edit_ops)) : Math.max(runs, Math.round(stTot * 0.28));
      const rl = Number(p.edit_ops || 0) > 0 ? Math.max(0, Math.round(Number(p.rework_loops || 0))) : Math.max(0, Math.round(eo * (0.04 + (h % 5) * 0.014)));
      const rwPct = p.first_pass_clean_pct != null && Number.isFinite(Number(p.first_pass_clean_pct)) ? clamp(100 - Number(p.first_pass_clean_pct), 0, 45) : Math.min(45, (rl / Math.max(1, eo)) * 100);
      const clPct = clamp(100 - rwPct, 0, 100), rwRuns = Math.min(runs, Math.max(rl > 0 ? 1 : 0, Math.round((runs * rwPct) / 100)));
      const gross = Number(p.gross_edited_lines || 0) > 0 ? Math.round(Number(p.gross_edited_lines)) : Math.max(eo * 6, Math.round(eo * (12 + (h % 8))));
      const svPct = Number(p.gross_edited_lines || 0) > 0 && p.surviving_edited_lines != null ? clamp((Number(p.surviving_edited_lines) / gross) * 100, 35, 99) : clamp(92 - rwPct * 0.4 + ((h % 5) - 2) * 1.3, 58, 97);
      out.push(withHorizons(spRow({
        key: pid, project_id: pid, label: String(p.project_name || p.label || p.slug || pid), last_updated_ts: lastUpdatedTs,
        color_slot: p.color_slot != null ? Number(p.color_slot) : idx, effort: eff, effort_label: EFF_LBL[eff], session_count: sessCnt,
        active_models_summary: mkList.slice(0, 3).map((k) => ctx.canonModelLabel(k, k)).join(", "),
        top_roles_summary: p.top_roles_summary || (Array.isArray(p.top_roles) && p.top_roles.length ? p.top_roles.slice(0, 3).join(", ") : pickRoles(h)),
        model_key: mk, model_label: ctx.canonModelLabel(mk, mk), pool: ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner", deprecated: false, sunset_date: null, is_read_only: Boolean(p.is_read_only),
        runs, runs_5h: r5, runs_7d: r7, rework_runs: rwRuns, rework_loops: rl, failed_steps: Math.max(0, Math.round(Number(p.failed_tool_steps ?? Math.floor(stTot * (0.008 + (h % 3) * 0.005))))),
        edit_ops: eo, gross_lines: gross, surv_lines: Math.round((gross * svPct) / 100), survival_is_fallback: false, _cids: sessions.map((s) => s?.conversation_id).filter(Boolean),
      }, sps, (avgSt * sps) / 60, avgSt, clPct, svPct, rwPct, null, null, computeCachePct(mk, eff, pid, ctx), ctx, srcTokPerRun(p, runs)), `proj:${pid}`, ctx));
    });
    return out.sort((a, b) => (b.last_updated_ts - a.last_updated_ts) || (b.runs - a.runs) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  }
  function buildSessionRows(payload, genTs, byModel, ctx) {
    const ps = payload.project_scope && typeof payload.project_scope === "object" ? payload.project_scope : null;
    if (!ps || !Array.isArray(ps.sessions)) return [];
    const pid = String(ps.project_id || ps.id || "project"), pname = String(ps.project_name || ps.label || pid), modPool = byModel.filter((m) => !m.deprecated).map((m) => m.model_key), out = [];
    ps.sessions.forEach((s, idx) => {
      if (!s || typeof s !== "object") return;
      const cid = String(s.conversation_id || s.id || "").trim(), stRaw = Number(s.window_steps ?? s.step_count ?? s.steps ?? 0);
      if (!cid || (stRaw <= 0 && Number(s.runs || 0) <= 0)) return;
      const h = ctx.hashStr(cid), shortId = String(s.short_id || cid.slice(0, 8)), lbl = String(s.title || shortId), stTot = Math.max(1, Math.round(stRaw || 18));
      const subR = Math.max(0, Math.round(Number(s.subagent_runs || 0))), runs = Math.max(1, Number(s.runs || 0) > 0 ? Math.round(Number(s.runs)) : Math.max(1, subR + Math.round(stTot / (24 + (h % 14)))));
      const ts = Number(s.last_updated_ts || 0) || Math.floor((Date.parse(s.last_updated || "") || 0) / 1000), ageS = ts > 0 ? Math.max(0, genTs - ts) : -1;
      const r7 = ageS >= 0 ? (ageS <= 604800 ? Math.max(1, Math.round(runs * 0.6)) : 0) : (s.has_last_24h && Number(s.last_24h_steps || 0) > 0 ? Math.max(1, Math.round(runs * 0.5)) : (h % 3 !== 0 ? Math.max(1, Math.round(runs * 0.4)) : 0));
      const r5 = ageS >= 0 ? (ageS <= 18000 ? Math.max(1, Math.min(r7, Math.round(runs * 0.3))) : 0) : (r7 > 1 && h % 3 === 0 ? Math.max(1, Math.round(r7 * 0.25)) : 0);
      const eff = ["L", "M", "H"][h % 3], avgSt = stTot / runs, sps = (eff === "L" ? 1.9 : eff === "M" ? 2.95 : 4.15) + (h % 11) * 0.14;
      const mk = String(s.dominant_model_key || s.model_key || modPool[h % Math.max(1, modPool.length)] || "hydrogen"), eo = Math.max(runs, Math.round(stTot * 0.26)), rl = Math.max(0, Math.round(eo * (0.04 + (h % 5) * 0.014)));
      const rwPct = Math.min(45, (rl / Math.max(1, eo)) * 100), clPct = clamp(100 - rwPct, 0, 100), rwRuns = Math.min(runs, Math.max(rl > 0 ? 1 : 0, Math.round((runs * rwPct) / 100)));
      const gross = Math.max(eo * 6, Math.round(eo * (12 + (h % 8)))), svPct = clamp(92 - rwPct * 0.4 + ((h % 5) - 2) * 1.3, 58, 97);
      out.push(withHorizons(spRow({
        key: cid, conversation_id: cid, short_id: shortId, label: lbl, project_id: String(s.project_id || pid), project_name: String(s.project_name || pname),
        color_slot: s.color_slot != null ? Number(s.color_slot) : idx, effort: eff, effort_label: EFF_LBL[eff], model_key: mk, model_label: ctx.canonModelLabel(s.dominant_model_label || mk, mk),
        pool: ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner", deprecated: ctx.DEPRECATED_MODEL_KEYS.has(mk), sunset_date: ctx.DEPRECATED_MODEL_KEYS.has(mk) ? "2026-11-30" : null,
        is_read_only: false, runs, runs_5h: r5, runs_7d: r7, rework_runs: rwRuns, rework_loops: rl, failed_steps: Math.max(0, Math.floor(stTot * (0.008 + (h % 3) * 0.005))),
        edit_ops: eo, gross_lines: gross, surv_lines: Math.round((gross * svPct) / 100), survival_is_fallback: false,
      }, sps, (avgSt * sps) / 60, avgSt, clPct, svPct, rwPct, null, null, computeCachePct(mk, eff, cid, ctx), ctx, srcTokPerRun(s, runs)), `sess:${cid}`, ctx));
    });
    return out.sort((a, b) => b.runs - a.runs || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  }

  const root = typeof window !== "undefined" ? window : globalThis;
  const MAX_SCATTER_SLICES = 10000;
  const SCATTER_COLS = ["r", "m", "e", "b", "ts", "st", "sps", "dm", "rw", "fp", "sv", "sf", "rl", "fs", "eo", "ch", "tk", "p", "c", "mn", "cu", "cs"];
  const BUCKET_CODES = { "5h": 0, "7d": 1, older: 2 };
  const RES_BUCKETS = { "1h": [3600, "1h"], "6h": [21600, "6h"], "12h": [43200, "12h"], "1d": [86400, "1d"], "2d": [172800, "2d"], "1w": [604800, "1w"], "7d": [604800, "1w"], "2w": [1209600, "2w"], "1mo": [2592000, "1mo"], "30d": [2592000, "1mo"] };
  function resolveBucket(res, sp) {
    const k = typeof res === "string" ? res.trim().toLowerCase() : "";
    if (k && Object.hasOwn(RES_BUCKETS, k)) return { sec: RES_BUCKETS[k][0], lbl: RES_BUCKETS[k][1], explicit: true };
    const sec = Number(sp?.bucket_seconds) > 0 ? Number(sp.bucket_seconds) : 86400;
    const lbl = sp?.bucket_label ? String(sp.bucket_label) : (Object.values(RES_BUCKETS).find((v) => v[0] === sec)?.[1] || "1d");
    return { sec, lbl, explicit: false };
  }
  function expandSlice(x, bSec, sSec, winStartTs, keyFn, ctx, maxParts) {
    if (!x || typeof x !== "object") return [];
    const cnt = safeCnt(x.n), lim = safeCnt(maxParts), ts0 = Number(x.ts || 0);
    if (sSec <= bSec || cnt <= 1 || !Number.isFinite(ts0) || ts0 <= 0) return [x];
    const parts = Math.min(cnt, Math.max(1, Math.min(lim, Math.ceil(sSec / bSec) * 2)));
    if (parts <= 1) return [x];
    const wStart = numOr(winStartTs), span = Math.max(bSec, Math.min(sSec, ts0 > wStart ? ts0 - wStart : sSec)), baseN = Math.floor(cnt / parts), remN = cnt % parts, out = [];
    for (let i = 0; i < parts; i += 1) {
      const ni = baseN + (i < remN ? 1 : 0), w = ni / cnt, h = ctx.hashStr(`${keyFn(x)}:${x.e || ""}:${ts0}:${i}`);
      const off = i === 0 ? 0 : Math.min(span - 1, Math.floor((i * span) / parts) + (h % Math.max(1, Math.floor(span / parts)))), j = (sh, amp) => (i === 0 ? 1 : 1 + ((((h >>> sh) % 9) - 4) * amp));
      out.push(Object.assign({}, x, {
        ts: span > 0 && ts0 > wStart ? Math.max(wStart, ts0 - off) : Math.max(1, ts0 - off), n: ni,
        rl: Math.round(numOr(x.rl) * w), fs: Math.round(numOr(x.fs) * w), eo: Math.round(numOr(x.eo) * w), rw: Math.round(numOr(x.rw) * w),
        st: Math.max(1, Math.round(numOr(x.st, 1) * j(0, 0.03))), sps: ctx.r2(Math.max(0.3, numOr(x.sps, 1) * j(4, 0.025))),
        dm: ctx.r2(Math.max(0.05, numOr(x.dm, 0.1) * j(8, 0.03))), tk: Math.max(250, Math.round(numOr(x.tk) * j(21, 0.03))),
        fp: ctx.r1(clamp(numOr(x.fp, 90) + (i === 0 ? 0 : (((h >>> 12) % 7) - 3) * 0.6), 0, 100)), sv: ctx.r1(clamp(numOr(x.sv, 90) + (i === 0 ? 0 : (((h >>> 15) % 7) - 3) * 0.6), 0, 100)),
        ch: x.ch != null && Number.isFinite(Number(x.ch)) ? ctx.r1(clamp(Number(x.ch) + (i === 0 ? 0 : (((h >>> 18) % 7) - 3) * 0.6), 0, 100)) : null,
      }));
    }
    return out;
  }
  function reBucketSlices(items, bucketSec, genTs, keyFn, ctx, maxSlices, srcSec, winStartTs) {
    if (!Array.isArray(items) || !items.length) return [];
    const bSec = Number(bucketSec) > 0 ? Number(bucketSec) : 86400, sSec = Number(srcSec) > 0 ? Number(srcSec) : bSec;
    const cap = Number(maxSlices) > 0 ? Math.max(1, Math.round(Number(maxSlices))) : MAX_SCATTER_SLICES, buckets = new Map();
    const src = sSec > bSec ? items.flatMap((x) => expandSlice(x, bSec, sSec, winStartTs, keyFn, ctx, Math.max(2, Math.min(128, Math.floor(cap / Math.max(1, items.length)))))) : items;
    src.forEach((x) => { if (x && typeof x === "object") { const t = Number(x.ts), gk = `${keyFn(x)}|${x.e || ""}|${Math.floor((Number.isFinite(t) && t > 0 ? t : numOr(genTs)) / bSec)}`; (buckets.get(gk) || buckets.set(gk, []).get(gk)).push(x); } });
    const out = [];
    buckets.forEach((grp) => {
      let n = 0, maxTs = 0, rl = 0, fs = 0, eo = 0, rw = 0, stW = 0, spsW = 0, dmW = 0, fpW = 0, svW = 0, tkW = 0, chS = 0, chW = 0;
      grp.forEach((it) => {
        const w = safeCnt(it.n), ts = numOr(it.ts); n += w; if (ts >= maxTs) maxTs = ts;
        rl += numOr(it.rl); fs += numOr(it.fs); eo += numOr(it.eo); rw += numOr(it.rw);
        stW += numOr(it.st) * w; spsW += numOr(it.sps) * w; dmW += numOr(it.dm) * w; fpW += numOr(it.fp) * w; svW += numOr(it.sv) * w; tkW += numOr(it.tk) * w;
        if (it.ch != null && Number.isFinite(Number(it.ch))) { chS += Number(it.ch) * w; chW += w; }
      });
      const ageS = genTs > 0 && maxTs > 0 ? Math.max(0, genTs - maxTs) : -1, b = ageS >= 0 ? (ageS <= 18000 ? "5h" : (ageS <= 604800 ? "7d" : "older")) : (grp[0].b || "older");
      out.push(Object.assign({}, grp[0], { b, ts: maxTs || grp[0].ts, n, rl, fs, eo, rw, st: ctx.r1(stW / n), sps: ctx.r2(spsW / n), dm: ctx.r2(dmW / n), fp: ctx.r1(clamp(fpW / n, 0, 100)), sv: ctx.r1(clamp(svW / n, 0, 100)), ch: chW > 0 ? ctx.r1(clamp(chS / chW, 0, 100)) : null, tk: Math.round(tkW / n) }));
    });
    out.sort((a, b) => (b.ts - a.ts) || (b.n - a.n)); if (out.length <= cap) return out;
    const seen = new Set(), picked = new Set();
    for (let i = 0; i < out.length && picked.size < cap; i += 1) { const k = String(keyFn(out[i]) ?? ""); if (!seen.has(k)) { seen.add(k); picked.add(i); } }
    for (let i = 0; i < out.length && picked.size < cap; i += 1) if (!picked.has(i)) picked.add(i);
    return out.filter((_, i) => picked.has(i));
  }
  function packRuns(runObjs, cap) {
    const ext = root.V9SpeedRuns?.packIndividualRuns;
    if (typeof ext === "function") return ext(runObjs, cap);
    const lim = Number.isFinite(Number(cap)) && Number(cap) > 0 ? Math.max(1, Math.round(Number(cap))) : MAX_SCATTER_SLICES;
    const valid = Array.isArray(runObjs) ? runObjs.filter((x) => x && typeof x === "object") : [];
    valid.sort((a, b) => (Number(b.ts) || 0) - (Number(a.ts) || 0));
    const chosen = valid.length > lim ? valid.slice(0, lim) : valid, tblR = [], tblM = [], tblP = [], tblC = [], mapR = new Map(), mapM = new Map(), mapP = new Map(), mapC = new Map();
    const intern = (val, tbl, map, allowEmpty) => { const s = val == null ? "" : String(val); if (!s && !allowEmpty) return -1; if (map.has(s)) return map.get(s); const idx = tbl.length; tbl.push(s); map.set(s, idx); return idx; };
    const pv = (v) => (v === undefined ? null : v), scatterRuns = new Array(chosen.length);
    for (let i = 0; i < chosen.length; i += 1) {
      const o = chosen[i], b = typeof o.b === "number" && o.b >= 0 && o.b <= 2 ? o.b : (Object.hasOwn(BUCKET_CODES, o.b) ? BUCKET_CODES[o.b] : 2);
      scatterRuns[i] = [intern(o.r, tblR, mapR, true), intern(o.m, tblM, mapM, true), o.e == null ? "" : String(o.e), b, pv(o.ts), pv(o.st), pv(o.sps), pv(o.dm), pv(o.rw), pv(o.fp), pv(o.sv), o.sf ? 1 : 0, pv(o.rl), pv(o.fs), pv(o.eo), pv(o.ch), pv(o.tk), intern(o.p, tblP, mapP, true), intern(o.cid, tblC, mapC, false), o.mn ? 1 : 0, r6OrNull(o.cu ?? o.costUsd), r6OrNull(o.cs ?? o.cacheSavedUsd)];
    }
    return { scatter_mode: "individual", scatter_cap: lim, scatter_tables: { r: tblR, m: tblM, p: tblP, c: tblC }, scatter_cols: SCATTER_COLS.slice(), scatter_runs: scatterRuns };
  }
  function buildIndividualRuns(byRole, subTiers, byModel, modTiers, byProject, bySession, genTs, spanSec, ctx) {
    const out = [], olderMax = Math.max(950400, (spanSec || 1598400) - 648000), subMap = new Map(), modMap = new Map();
    (Array.isArray(subTiers) ? subTiers : []).forEach((t) => { (subMap.get(t.key) || subMap.set(t.key, []).get(t.key)).push(t); });
    (Array.isArray(modTiers) ? modTiers : []).forEach((t) => { (modMap.get(t.key) || modMap.set(t.key, []).get(t.key)).push(t); });
    const specs = byRole.map((x) => ({ ent: x, tiers: subMap.get(x.key) || [x], mn: 0, want: Math.max(1, Math.round(x.runs || 1)) }));
    byModel.forEach((m) => { specs.push({ ent: m, tiers: modMap.get(m.model_key) || [m], mn: 1, want: m.active_roles?.length ? Math.max(1, Math.round((m.runs || 1) * 0.25)) : Math.max(1, Math.round(m.runs || 1)) }); });
    const totWant = specs.reduce((s, sp) => s + sp.want, 0), scale = totWant > MAX_SCATTER_SLICES ? MAX_SCATTER_SLICES / totWant : 1;
    let tagIdx = 0;
    const pickFrom = (arr, b) => {
      for (let k = 0; k < arr.length; k += 1) { const it = arr[(tagIdx + k) % arr.length]; if (b === 0 ? it.runs_5h > 0 : (b === 1 ? (it.runs_5h > 0 || it.runs_7d > 0) : true)) { tagIdx = (tagIdx + k + 1) % arr.length; return it; } }
      const it = arr[tagIdx % arr.length]; tagIdx = (tagIdx + 1) % arr.length; return it;
    };
    const pickTag = (b) => {
      if (bySession.length) { const s = pickFrom(bySession, b); return { p: s.project_id || "", cid: s.conversation_id || "" }; }
      if (byProject.length) { const pr = pickFrom(byProject, b); return { p: pr.project_id || "", cid: pr._cids?.length ? pr._cids[tagIdx % pr._cids.length] : "" }; }
      return { p: "", cid: "" };
    };
    specs.forEach((sp) => {
      const cnt = Math.max(1, Math.round(sp.want * scale)), x = sp.ent;
      for (let i = 0; i < cnt && out.length < MAX_SCATTER_SLICES; i += 1) {
        const dh = ctx.hashStr(`${sp.mn}:${x.key}:${i}`), tObj = sp.tiers[i < sp.tiers.length ? i : (dh % sp.tiers.length)];
        const b = (tObj.runs_5h > 0 && (i === 0 || i % 5 === 0)) || (x.runs_5h > 0 && i === 0) ? 0 : ((tObj.runs_7d > 0 && i % 3 !== 1) || (x.runs_7d > 0 && i % 3 !== 1) ? 1 : 2);
        const ts = Math.max(1, genTs - (b === 0 ? 900 + (dh % 14400) : (b === 1 ? 21600 + (dh % 540000) : 648000 + (dh % olderMax))));
        const st = Math.max(1, Math.round(tObj.avg_steps * (0.68 + (dh % 65) * 0.01))), sps = ctx.r2(tObj.sec_per_step * (0.74 + ((dh >>> 4) % 53) * 0.01));
        const fp = ctx.r1(clamp(tObj.clean_pct + (((dh >>> 8) % 21) - 10) * 1.1, 0, 100)), sv = ctx.r1(clamp(tObj.survival_pct + (((dh >>> 12) % 19) - 9) * 1.2, 0, 100));
        const ch = ctx.r1(clamp((tObj.cache_pct != null ? tObj.cache_pct : 78) + (((dh >>> 6) % 17) - 8) * 1.1, 0, 100));
        const tk = Math.max(250, Math.round(Math.max(800, Number(tObj.tokens_per_run || x.tokens_per_run || st * 2200)) * Math.exp(((((dh >>> 14) % 29) - 14) / 14) * 0.65)));
        const rl = x.is_read_only ? 0 : (fp < 90 ? 1 + ((dh >>> 16) % 3) : 0), fs = x.failed_steps > 0 && ((dh >>> 20) % 4 === 0) ? 1 : 0, tag = pickTag(b), eff = tObj.effort || x.effort || "M";
        const { cu, cs } = calcRunCost(x.model_key, eff, tk, ch, x.is_read_only);
        out.push({ r: sp.mn ? "" : x.key, m: x.model_key, e: eff, b, ts, st, sps, dm: ctx.r2((st * sps) / 60), rw: (rl > 0 || fs > 0) ? 1 : 0, fp, sv, sf: Boolean(x.survival_is_fallback), rl, fs, eo: x.is_read_only ? 0 : Math.max(1, Math.round((x.edit_ops / Math.max(1, x.runs)) * (0.6 + ((dh >>> 22) % 8) * 0.1))), ch, tk, p: tag.p, cid: tag.cid, mn: sp.mn, cu, cs });
      }
    });
    return out;
  }
  function summarizeCostItems(items) {
    if (!Array.isArray(items) || !items.length) return { cost_usd: 0, cache_saved_usd: 0, avg_cost_usd: null, median_cost_usd: null, eff_usd_per_1m: null, cost_5h: 0, cost_7d: 0 };
    let costSum = 0, savedSum = 0, cost5h = 0, cost7d = 0, totTok = 0; const cuVals = [];
    for (let i = 0; i < items.length; i += 1) {
      const it = items[i], cu = Number(it.cu), cs = Number(it.cs || 0);
      if (Number.isFinite(cu)) { cuVals.push(cu); costSum += cu; if (it.b === 0 || it.b === "5h") { cost5h += cu; cost7d += cu; } else if (it.b === 1 || it.b === "7d") cost7d += cu; }
      if (Number.isFinite(cs)) savedSum += cs; totTok += Math.max(0, Math.round(Number(it.tk || 0)));
    }
    cuVals.sort((a, b) => a - b); const n = cuVals.length, costUsd = r6(costSum);
    const med = n ? (n % 2 ? cuVals[(n - 1) >> 1] : (cuVals[n / 2 - 1] + cuVals[n / 2]) / 2) : null;
    return { cost_usd: costUsd, cache_saved_usd: r6(savedSum), avg_cost_usd: n ? r6(costUsd / n) : null, median_cost_usd: med != null ? r6(med) : null, eff_usd_per_1m: totTok > 0 ? r4((costUsd * 1e6) / totTok) : null, cost_5h: r6(cost5h), cost_7d: r6(cost7d) };
  }
  function synthCohortSummary(row, slice) {
    const src = slice || row, runs = Math.max(0, Math.round(Number(src?.runs || 0)));
    if (runs <= 0) return summarizeCostItems(null);
    const tpr = Math.max(800, Number(src.tokens_per_run || src.median_tokens || row.tokens_per_run || 20000)), ch = clamp(src.cache_pct ?? row.cache_pct ?? 78, 0, 100);
    const one = calcRunCost(row.model_key, row.effort || "M", tpr, ch, row.is_read_only), costUsd = r6(one.cu * runs), totTok = tpr * runs;
    return { cost_usd: costUsd, cache_saved_usd: r6(one.cs * runs), avg_cost_usd: one.cu, median_cost_usd: one.cu, eff_usd_per_1m: totTok > 0 ? r4((costUsd * 1e6) / totTok) : null, cost_5h: 0, cost_7d: 0 };
  }
  function applyCohortCost(row, items) {
    if (!row || typeof row !== "object") return;
    const hz = row.horizons && typeof row.horizons === "object" ? row.horizons : null, hasIt = Array.isArray(items) && items.length > 0;
    const sum = hasIt ? summarizeCostItems(items) : synthCohortSummary(row, hz?.span || row);
    if (hz) {
      const h7 = hz["7d"], h5 = hz["5h"], sub7 = hasIt ? items.filter((x) => x.b === 0 || x.b === 1) : [], sub5 = hasIt ? items.filter((x) => x.b === 0) : [];
      if (h7 && typeof h7 === "object") { const s7 = sub7.length ? summarizeCostItems(sub7) : synthCohortSummary(row, h7); s7.cost_7d = s7.cost_usd; if (!sub7.length) sum.cost_7d = Math.min(sum.cost_usd, s7.cost_usd); Object.assign(h7, s7); }
      if (h5 && typeof h5 === "object") { const s5 = sub5.length ? summarizeCostItems(sub5) : synthCohortSummary(row, h5); s5.cost_5h = s5.cost_usd; s5.cost_7d = s5.cost_usd; if (h7 && !sub5.length) h7.cost_5h = Math.min(h7.cost_usd, s5.cost_usd); if (!sub5.length) sum.cost_5h = Math.min(sum.cost_7d, s5.cost_usd); Object.assign(h5, s5); }
      if (hz.span && typeof hz.span === "object") Object.assign(hz.span, sum);
    }
    Object.assign(row, sum);
  }
  function attachBillingCohorts(allRuns, byRole, byModel, byProject, bySession, subTiers, modTiers, projTiers, sessTiers) {
    const grp = (arr, fn) => { const m = new Map(); arr.forEach((x) => { const k = fn(x); if (k != null) (m.get(k) || m.set(k, []).get(k)).push(x); }); return m; };
    const sub = allRuns.filter((x) => x.mn === 0), sessF = (row, list) => (!row.project_id ? list : list.filter((x) => !x.p || x.p === row.project_id));
    const specs = [
      [byRole, grp(sub, (x) => x.r || ""), (r) => r.key], [byModel, grp(allRuns, (x) => x.m || ""), (r) => r.model_key || r.key],
      [byProject, grp(allRuns, (x) => x.p || ""), (r) => r.project_id || r.key], [bySession, grp(allRuns, (x) => x.cid || ""), (r) => r.conversation_id || r.key, true],
      [subTiers, grp(sub, (x) => `${x.r || ""}\0${x.e || ""}`), (r) => `${r.key}\0${r.effort || ""}`], [modTiers, grp(allRuns, (x) => `${x.m || ""}\0${x.e || ""}`), (r) => `${r.model_key || r.key}\0${r.effort || ""}`],
      [projTiers, grp(allRuns, (x) => `${x.p || ""}\0${x.e || ""}`), (r) => `${r.project_id || r.key}\0${r.effort || ""}`], [sessTiers, grp(allRuns, (x) => `${x.cid || ""}\0${x.e || ""}`), (r) => `${r.conversation_id || r.key}\0${r.effort || ""}`, true],
    ];
    specs.forEach(([rows, map, kFn, isSess]) => rows.forEach((row) => { const raw = map.get(kFn(row)) || []; applyCohortCost(row, isSess ? sessF(row, raw) : raw); }));
    let totCu = 0, totCs = 0, hasCost = false;
    for (let i = 0; i < allRuns.length; i += 1) { const r = allRuns[i]; if (r.cu > 0) hasCost = true; totCu += Number(r.cu || 0); totCs += Number(r.cs || 0); }
    return { has_cost_data: hasCost, total_cost_usd: r6(totCu), total_cache_saved_usd: r6(totCs) };
  }
  function decorateSpeed(payload, resolution, helpers) {
    if (!payload || typeof payload !== "object") return payload;
    const resStr = typeof resolution === "string" ? resolution : (typeof helpers === "string" ? helpers : "");
    const hObj = resolution && typeof resolution === "object" ? resolution : (helpers && typeof helpers === "object" ? helpers : undefined);
    const ctx = resolveCtx(hObj), existing = payload.speed_first_pass;
    const endMs = Date.parse(existing?.window_end || payload.generated_at || payload.period?.end_date || payload.period?.end_iso || "") || Date.UTC(2026, 11, 8, 10, 45, 0);
    const startMs = Date.parse(existing?.window_start || payload.period?.start_date || payload.period?.start_iso || "") || (endMs - 14 * 86400000);
    const genTs = Number(existing?.generated_ts) > 0 ? Number(existing.generated_ts) : Math.floor(endMs / 1000), winStartTs = Math.floor(startMs / 1000);
    if (existing && typeof existing === "object") {
      const bSpec = resolveBucket(resStr, existing), sp = Object.assign({}, existing, { bucket_seconds: bSpec.sec, bucket_label: bSpec.lbl });
      if (!bSpec.explicit && existing.bucket_seconds && existing.bucket_label) return payload;
      if (existing.scatter_mode === "individual" && Array.isArray(existing.scatter_runs)) { payload.speed_first_pass = sp; return payload; }
      const srcSec = Number(existing.bucket_seconds) > 0 ? Number(existing.bucket_seconds) : 86400;
      if (bSpec.explicit && bSpec.sec !== srcSec) {
        [["runs", (x) => x.r || ""], ["model_runs", (x) => x.m || ""], ["project_runs", (x) => x.p || x.pl || x.r || ""], ["session_runs", (x) => x.cid || x.sl || x.r || ""]].forEach(([k, fn]) => { sp[k] = reBucketSlices(existing[k], bSpec.sec, genTs, fn, ctx, MAX_SCATTER_SLICES, srcSec, winStartTs); });
      }
      payload.speed_first_pass = sp; return payload;
    }
    const bSpec = resolveBucket(resStr, null), spanSec = Math.max(86400, genTs - winStartTs);
    const list = Array.isArray(payload.subagent_list) ? payload.subagent_list.filter((s) => s && Number(s.runs || 0) > 0) : [];
    const byRole = list.map((s) => buildRoleRow(s, ctx)), { byModel } = buildModelRows(byRole, payload, ctx);
    const byProject = buildProjectRows(payload, byRole, byModel, ctx, genTs), bySession = buildSessionRows(payload, genTs, byModel, ctx);
    const subTiers = buildEffortMediansDemo(byRole, "subagents", ctx), modTiers = buildEffortMediansDemo(byModel, "models", ctx);
    const projTiers = buildEffortMediansDemo(byProject, "projects", ctx), sessTiers = buildEffortMediansDemo(bySession, "sessions", ctx);
    [byRole, byModel, byProject, bySession, subTiers, modTiers, projTiers, sessTiers].forEach(attachShares);
    const rawRuns = buildIndividualRuns(byRole, subTiers, byModel, modTiers, byProject, bySession, genTs, spanSec, ctx);
    const costMeta = attachBillingCohorts(rawRuns, byRole, byModel, byProject, bySession, subTiers, modTiers, projTiers, sessTiers), packed = packRuns(rawRuns, MAX_SCATTER_SLICES);
    byProject.forEach((p) => { delete p._cids; });
    payload.speed_first_pass = Object.assign({
      schema_version: 2, window_start: new Date(startMs).toISOString(), window_end: new Date(endMs).toISOString(),
      generated_ts: genTs, total_runs: byRole.reduce((s, x) => s + x.runs, 0), model_total_runs: byModel.reduce((s, x) => s + x.runs, 0),
      runs_5h: byRole.reduce((s, x) => s + x.runs_5h, 0), runs_7d: byRole.reduce((s, x) => s + x.runs_7d, 0),
      has_duration_data: byRole.length > 0, has_survival_data: byRole.some((r) => !r.survival_is_fallback), has_cache_data: byRole.length > 0, has_token_data: true,
      deprecated_model_count: byModel.filter((m) => m.deprecated).length, deprecated_role_count: byRole.filter((r) => r.deprecated).length,
      bucket_seconds: bSpec.sec, bucket_label: bSpec.lbl, by_role: byRole, by_model: byModel, by_project: byProject, by_session: bySession,
      effort_medians: { subagents: subTiers, models: modTiers, projects: projTiers, sessions: sessTiers },
      runs: [], model_runs: [], project_runs: [], session_runs: [],
    }, costMeta, packed);
    return payload;
  }

  const api = { decorateSpeed, buildHorizons, buildEffortMediansDemo };
  if (typeof window !== "undefined") { window.V9DemoSpeed = api; window.AgyV9 = Object.assign(window.AgyV9 || {}, { DemoSpeed: api }); }
})();
