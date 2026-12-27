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
  const ROLE_DEFAULT_MODEL = {
    "gemini-surgeon": "hydrogen", "repo-scout": "helium", "test-auditor": "hydrogen",
    "rapid-prototyper": "helium", "gemini-specialist": "neon", "lead-architect": "carbon",
    "swarm-orchestrator": "carbon", "primary-sentinel": "carbon", "secondary-sentinel": "neon",
    "partner-specialist": "claude_sonnet_5_5", "partner-backup": "claude_sonnet_5_5",
    "partner-sentinel": "claude_sonnet_5_5",
  };
  const ROLE_EFF = {
    "lead-architect": "H", "swarm-orchestrator": "M", "primary-sentinel": "H",
    "partner-sentinel": "H", "partner-specialist": "M", "gemini-surgeon": "H",
    "gemini-specialist": "M", "repo-scout": "M", "secondary-sentinel": "H",
    "test-auditor": "L", "rapid-prototyper": "H", "partner-backup": "M",
  };
  const EFF_LBL = { L: "Low", M: "Medium", H: "High" };
  const MODEL_CACHE_BASE = {
    carbon: 84.5, hydrogen: 82.0, neon: 81.0, helium: 79.5,
    claude_opus_5_5: 78.0, claude_sonnet_5_5: 76.5,
    argon: 74.0, flash_3_8: 72.5, gpt_oss_120b: 67.5,
  };
  const EFF_CACHE_DELTA = { H: 3.5, M: 0.5, L: -3.0 };
  const TIER_OFF = {
    L: { sps: 0.72, steps: 0.72, tok: 0.64, cache: -3.6, clean: 1.8, surv: -2.2, rw: -1.4 },
    M: { sps: 1.0, steps: 1.0, tok: 1.0, cache: 0.0, clean: 0.0, surv: 0.0, rw: 0.0 },
    H: { sps: 1.26, steps: 1.24, tok: 1.44, cache: 3.4, clean: -1.3, surv: 2.0, rw: 1.1 },
  };
  const ALL_MODELS = ["hydrogen", "carbon", "neon", "helium", "claude_sonnet_5_5", "claude_opus_5_5"];

  const r1 = (v) => Number((Number(v || 0)).toFixed(1));
  const r2 = (v) => Number((Number(v || 0)).toFixed(2));
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, Number(v || 0)));
  const parseTs = (o) => Number(o?.last_updated_ts || 0) || Math.floor((Date.parse(o?.last_updated || "") || 0) / 1000) || 0;
  const srcTokPerRun = (src, runs) => {
    if (!src || typeof src !== "object") return 0;
    const avg = Number(src.avg_tokens_per_run || 0);
    if (avg > 0) return avg;
    const tot = Number(src.window_tokens ?? src.tokens ?? src.est_tokens ?? 0);
    return tot > 0 && runs > 0 ? tot / runs : 0;
  };
  function attachShares(rows) {
    if (!Array.isArray(rows) || !rows.length) return rows;
    const sum5 = rows.reduce((s, x) => s + Math.max(0, Number(x?.runs_5h) || 0), 0);
    const sum7 = rows.reduce((s, x) => s + Math.max(0, Number(x?.runs_7d) || 0), 0);
    rows.forEach((x) => {
      if (!x || typeof x !== "object") return;
      x.share_5h_pct = sum5 > 0 ? r1((Math.max(0, Number(x.runs_5h) || 0) / sum5) * 100) : 0;
      x.share_7d_pct = sum7 > 0 ? r1((Math.max(0, Number(x.runs_7d) || 0) / sum7) * 100) : 0;
    });
    return rows;
  }
  const hashStr = (s) => {
    let h = 2166136261, str = String(s || "");
    for (let i = 0; i < str.length; i += 1) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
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
  function resolveCtx(helpers) {
    const h = helpers && typeof helpers === "object" ? helpers : {};
    return {
      hashStr: typeof h.hashStr === "function" ? h.hashStr : hashStr,
      r1: typeof h.r1 === "function" ? h.r1 : r1, r2: typeof h.r2 === "function" ? h.r2 : r2,
      canonModelLabel: typeof h.canonModelLabel === "function" ? h.canonModelLabel : canonModelLabel,
      GOOGLE_KEYS: h.GOOGLE_KEYS instanceof Set ? h.GOOGLE_KEYS : GOOGLE_KEYS,
      DEPRECATED_MODEL_KEYS: h.DEPRECATED_MODEL_KEYS instanceof Set ? h.DEPRECATED_MODEL_KEYS : DEPRECATED_MODEL_KEYS,
    };
  }
  function computeCachePct(mk, eff, seedKey, ctx) {
    const base = MODEL_CACHE_BASE[mk] != null ? MODEL_CACHE_BASE[mk] : 75.0, delta = EFF_CACHE_DELTA[eff] != null ? EFF_CACHE_DELTA[eff] : 0;
    return ctx.r1(clamp(base + delta + (((ctx.hashStr(`${seedKey}:${mk}:${eff}`) % 11) - 5) * 0.6), 62, 92));
  }
  function allocInts(total, weights, caps) {
    const out = weights.map(() => 0), totW = weights.reduce((s, w) => s + Math.max(0, w), 0);
    const rem = Math.max(0, Math.round(Number(total || 0)));
    if (rem <= 0 || totW <= 0) return out;
    for (let i = 0; i < weights.length; i += 1) out[i] = Math.min(caps ? caps[i] : rem, Math.floor((rem * Math.max(0, weights[i])) / totW));
    let left = rem - out.reduce((s, v) => s + v, 0);
    for (let pass = 0; left > 0 && pass < weights.length * 2; pass += 1) {
      const idx = pass % weights.length;
      if (!caps || out[idx] < caps[idx]) { out[idx] += 1; left -= 1; }
    }
    return out;
  }

  function spRow(base, sps, dm, st, cl, sv, rw, c5, c7, ch, ctx, tokPerRun) {
    const round1 = ctx ? ctx.r1 : r1, round2 = ctx ? ctx.r2 : r2, hFn = ctx ? ctx.hashStr : hashStr;
    const cp = clamp(ch != null ? ch : 78, 0, 100), runs = Math.max(0, Math.round(Number(base.runs || 0)));
    const rawTpr = Number(tokPerRun) > 0 ? Number(tokPerRun) : srcTokPerRun(base, Math.max(1, runs));
    const tpr = Math.max(800, Math.round(rawTpr > 0 ? rawTpr : st * (1800 + (hFn(String(base.key || base.label || "")) % 1400))));
    return Object.assign(base, {
      avg_steps: round1(st), sec_per_step: round2(sps), median_dur_min: round2(dm),
      clean_pct: round1(cl), clean_5h_pct: c5, clean_7d_pct: c7,
      survival_pct: round1(sv), rework_rate_pct: round1(rw), cache_pct: round1(cp),
      median_clean_pct: round1(cl), median_survival_pct: round1(sv),
      median_rework_pct: round1(rw), median_cache_pct: round1(cp),
      tokens_per_run: tpr, median_tokens: tpr, total_tokens: Math.round(tpr * runs),
      p25_tokens: Math.max(500, Math.round(tpr * 0.68)), p75_tokens: Math.round(tpr * 1.42),
      p25_sps: round2(sps * 0.78), p75_sps: round2(sps * 1.26),
      p25_dur_min: round2(dm * 0.72), p75_dur_min: round2(dm * 1.34),
      p25_steps: round1(Math.max(1, st * 0.75)), p75_steps: round1(st * 1.3),
      p25_clean_pct: round1(Math.max(0, cl - 8)), p75_clean_pct: round1(Math.min(100, cl + 6)),
      p25_survival_pct: round1(Math.max(0, sv - 7)), p75_survival_pct: round1(Math.min(100, sv + 5)),
      p25_rework_pct: round1(Math.max(0, rw - 4)), p75_rework_pct: round1(Math.min(100, rw + 6)),
      p25_cache_pct: round1(Math.max(0, cp - 7)), p75_cache_pct: round1(Math.min(100, cp + 5)),
    });
  }

  function buildHorizons(row, seed, ctx) {
    const round1 = ctx ? ctx.r1 : r1, round2 = ctx ? ctx.r2 : r2, hFn = ctx ? ctx.hashStr : hashStr;
    const spanRuns = Math.max(0, Math.round(Number(row.runs || 0)));
    const spanTpr = Math.max(800, Math.round(Number(row.tokens_per_run || row.median_tokens || (row.avg_steps || 10) * 2200)));
    const span = {
      runs: spanRuns, clean_pct: round1(row.clean_pct), cache_pct: round1(row.cache_pct),
      survival_pct: round1(row.survival_pct), rework_rate_pct: round1(row.rework_rate_pct),
      sec_per_step: round2(row.sec_per_step), median_dur_min: round2(row.median_dur_min),
      avg_steps: round1(row.avg_steps), tokens_per_run: spanTpr, median_tokens: spanTpr,
      total_tokens: Math.round(spanTpr * spanRuns),
    };
    const driftWin = (winRuns, tag, base, mult) => {
      if (winRuns <= 0) return null;
      const h = hFn(`${seed}:${tag}`), nz = (v, fb) => (Math.abs(v) < 0.01 ? fb : v);
      const dSps = nz((((h % 7) - 3) * 0.032) * mult, 0.045 * mult);
      const dSt = nz(((((h >>> 3) % 7) - 3.2) * 0.035) * mult, -0.05 * mult);
      const dCl = nz(((((h >>> 6) % 7) - 3) * 0.75) * mult, 1.15 * mult);
      const dCa = nz(((((h >>> 9) % 7) - 3) * 0.85) * mult, 1.25 * mult);
      const dSv = nz(((((h >>> 12) % 7) - 3) * 0.7) * mult, -1.05 * mult);
      const dTk = nz(((((h >>> 18) % 7) - 3.3) * 0.08) * mult, -0.14 * mult);
      const sps = round2(Math.max(0.4, base.sec_per_step * (1 + dSps)));
      const st = round1(Math.max(1, base.avg_steps * (1 + dSt)));
      const cl = round1(clamp(base.clean_pct + dCl, 25, 99.8));
      const rw = round1(clamp(base.rework_rate_pct - (cl - base.clean_pct) * 0.85 + nz((((h >>> 15) % 5) - 2) * 0.35, 0.4), 0, 48));
      const rawRatio = clamp((st / Math.max(1, base.avg_steps)) * (1 + dTk), 0.48, 1.85);
      const tokRatio = Math.abs(Math.log10(rawRatio)) < 0.08 ? (rawRatio < 1 ? 0.78 : 1.28) : rawRatio;
      const tpr = Math.max(800, Math.round(base.tokens_per_run * tokRatio));
      const rInt = Math.round(winRuns);
      return {
        runs: rInt, clean_pct: cl, cache_pct: round1(clamp(base.cache_pct + dCa, 40, 99)),
        survival_pct: round1(clamp(base.survival_pct + dSv, 35, 99)), rework_rate_pct: rw,
        sec_per_step: sps, median_dur_min: round2((st * sps) / 60), avg_steps: st,
        tokens_per_run: tpr, median_tokens: tpr, total_tokens: Math.round(tpr * rInt),
      };
    };
    const h7 = driftWin(Number(row.runs_7d || 0), "7d", span, 1.0);
    const h5 = driftWin(Number(row.runs_5h || 0), "5h", h7 || span, 1.35);
    return { span, "7d": h7, "5h": h5 };
  }

  function withHorizons(row, seed, ctx) {
    const hz = buildHorizons(row, seed, ctx);
    row.horizons = hz;
    row.clean_7d_pct = hz["7d"] ? hz["7d"].clean_pct : null;
    row.clean_5h_pct = hz["5h"] ? hz["5h"].clean_pct : null;
    return row;
  }

  function pickTierSplits(row, h) {
    const dom = EFF_LBL[row.effort] ? row.effort : "M";
    const runs = Math.max(1, Math.round(Number(row.runs || 0)));
    if (runs < 3) return [{ tier: dom, runs }];
    const sec = dom === "H" ? "M" : (dom === "L" ? "M" : (h % 2 === 0 ? "H" : "L"));
    if (runs < 6) {
      const rDom = Math.max(2, Math.min(runs - 1, Math.round(runs * 0.65)));
      return [{ tier: dom, runs: rDom }, { tier: sec, runs: runs - rDom }];
    }
    const tert = ["L", "M", "H"].find((t) => t !== dom && t !== sec);
    const cDom = Math.max(1, Math.min(runs - 2, Math.round(runs * (0.52 + (h % 9) * 0.012))));
    const cSec = Math.max(1, Math.min(runs - cDom - 1, Math.round(runs * (0.25 + ((h >>> 4) % 7) * 0.012))));
    return [{ tier: dom, runs: cDom }, { tier: sec, runs: cSec }, { tier: tert, runs: runs - cDom - cSec }];
  }

  function buildEffortMediansDemo(entities, kind, ctx) {
    const out = [];
    entities.forEach((row) => {
      if (!row || row.runs <= 0) return;
      const h = ctx.hashStr(`${kind}:${row.key}`), dom = EFF_LBL[row.effort] ? row.effort : "M";
      const splits = pickTierSplits(row, h), weights = splits.map((s) => s.runs), caps = splits.map((s) => s.runs);
      const r7s = allocInts(row.runs_7d || 0, weights, caps);
      const r5s = allocInts(row.runs_5h || 0, weights, r7s.map((v, i) => Math.min(caps[i], v)));
      const rwS = allocInts(row.rework_runs || 0, weights, caps);
      const dOff = TIER_OFF[dom], baseTpr = Math.max(800, Number(row.tokens_per_run || row.median_tokens || row.avg_steps * 2200));
      splits.forEach((sp, i) => {
        const t = sp.tier, off = TIER_OFF[t], th = ctx.hashStr(`${kind}:${row.key}:${t}`);
        const sps = ctx.r2(Math.max(0.4, row.sec_per_step * (off.sps / dOff.sps) * (1 + (((th % 5) - 2) * 0.014))));
        const st = ctx.r1(Math.max(1, row.avg_steps * (off.steps / dOff.steps) * (1 + ((((th >>> 3) % 5) - 2) * 0.014))));
        const dm = ctx.r2((st * sps) / 60);
        const tpr = Math.max(800, Math.round(baseTpr * (off.tok / dOff.tok) * (1 + ((((th >>> 6) % 5) - 2) * 0.018))));
        const ch = ctx.r1(clamp(row.cache_pct + (off.cache - dOff.cache), 45, 98));
        const cl = ctx.r1(clamp(row.clean_pct + (off.clean - dOff.clean), 35, 99.5));
        const sv = ctx.r1(clamp(row.survival_pct + (off.surv - dOff.surv), 40, 99));
        const rw = ctx.r1(clamp(row.rework_rate_pct + (off.rw - dOff.rw) * (row.is_read_only ? 0.5 : 1), 0.3, 45));
        const extra = kind === "models"
          ? { model_key: row.model_key, active_roles: row.active_roles || [] }
          : kind === "projects"
            ? { project_id: row.project_id }
            : kind === "sessions"
              ? { conversation_id: row.conversation_id, project_id: row.project_id, short_id: row.short_id }
              : { role: row.key, model_key: row.model_key, model_label: ctx.canonModelLabel(row.model_key, row.model_key), active_roles: [row.key] };
        const tRow = spRow(Object.assign({
          key: row.key, label: `${row.label} (${t})`, effort: t, effort_label: EFF_LBL[t],
          runs: sp.runs, runs_5h: r5s[i], runs_7d: r7s[i], rework_runs: rwS[i],
          is_read_only: Boolean(row.is_read_only), deprecated: Boolean(row.deprecated),
          sunset_date: row.deprecated ? (row.sunset_date || "2026-11-30") : null,
        }, extra), sps, dm, st, cl, sv, rw, null, null, ch, ctx, tpr);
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
    const dep = ctx.DEPRECATED_MODEL_KEYS.has(mk) || Boolean(s.deprecated);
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
    const ch = computeCachePct(mk, eff, role, ctx);
    return withHorizons(spRow({
      key: role, label: String(s.label || role), effort: eff, effort_label: EFF_LBL[eff],
      model_key: mk, model_label: ml, recent_models: s.recent_models || { "5h": [], "7d": [] },
      pool: ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner",
      deprecated: dep, sunset_date: dep ? (s.sunset_date || "2026-11-30") : null,
      is_read_only: isRo, runs, runs_5h: r5, runs_7d: r7, rework_runs: rwRuns, rework_loops: rl,
      failed_steps: Math.max(0, Math.round(Number(s.failed_tool_steps ?? Math.floor(stTot * (0.01 + (h % 3) * 0.008))))),
      edit_ops: eo, gross_lines: gross, surv_lines: isRo ? 0 : Math.round((gross * svPct) / 100),
      survival_is_fallback: isRo || gross <= 0,
    }, sps, dm, avgSt, clPct, svPct, rwPct, null, null, ch, ctx, srcTokPerRun(s, runs)), `role:${role}`, ctx);
  }

  function buildExtraDepModelRow(m, mk, calls, ctx) {
    const h = ctx.hashStr(mk);
    const eff = mk === "argon" ? "H" : (mk === "flash_3_8" ? "L" : (mk === "gpt_oss_120b" ? "M" : ["L", "M", "H"][h % 3]));
    const ml = ctx.canonModelLabel(m.label || m.model_label || mk, mk);
    const runs = Math.max(2, Math.min(48, Math.round(calls / Math.max(8, 12 + (h % 8)))));
    const r7 = Number(m.last_7d?.steps || 0) > 0 ? Math.max(1, Math.min(runs, Math.round(runs * 0.35))) : 0;
    const r5 = Number(m.last_5h?.steps || 0) > 0 ? Math.max(1, Math.min(r7 || runs, Math.round(runs * 0.12))) : 0;
    const avgSt = Math.max(4, Math.min(32, calls / runs));
    const sps = (eff === "L" ? 1.85 : eff === "M" ? 2.95 : 4.25) + (h % 15) * 0.13, dm = (avgSt * sps) / 60;
    const eo = Math.max(runs, Math.round(calls * 0.34));
    const rl = Math.max(1, Math.round(eo * (0.06 + (h % 5) * 0.015)));
    const rwRuns = Math.min(runs, Math.max(1, Math.round(runs * (0.1 + (h % 4) * 0.03))));
    const rwPct = Math.min(45, (rl / eo) * 100), clPct = clamp(100 - rwPct, 0, 100);
    const gross = Math.max(eo * 6, Math.round(eo * (14 + (h % 9))));
    const svPct = clamp(92 - rwPct * 0.42 + ((h % 5) - 2) * 1.4, 58, 97);
    const ch = computeCachePct(mk, eff, mk, ctx);
    return withHorizons(spRow({
      key: mk, label: ml, effort: eff, effort_label: EFF_LBL[eff],
      model_key: mk, model_label: ml, recent_models: { "5h": [], "7d": [] },
      pool: m.pool || (ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner"),
      deprecated: true, sunset_date: m.sunset_date || "2026-11-30", is_read_only: false,
      runs, runs_5h: r5, runs_7d: r7, rework_runs: rwRuns, rework_loops: rl,
      failed_steps: Math.max(0, Math.floor(calls * 0.012)), edit_ops: eo,
      gross_lines: gross, surv_lines: Math.round((gross * svPct) / 100),
      survival_is_fallback: false, active_roles: [], active_roles_summary: "Legacy / Retired",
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
        key: mk, label: grp[0].model_label, effort: topEff, effort_label: EFF_LBL[topEff],
        model_key: mk, model_label: grp[0].model_label, recent_models: grp[0].recent_models,
        pool: grp[0].pool, deprecated: dep, sunset_date: dep ? (grp.find((x) => x.sunset_date)?.sunset_date || "2026-11-30") : null,
        is_read_only: grp.every((x) => x.is_read_only), runs: tot, runs_5h: sum("runs_5h"), runs_7d: sum("runs_7d"),
        rework_runs: sum("rework_runs"), rework_loops: sum("rework_loops"), failed_steps: sum("failed_steps"),
        edit_ops: sum("edit_ops"), gross_lines: sum("gross_lines"), surv_lines: sum("surv_lines"),
        survival_is_fallback: grp.every((x) => x.survival_is_fallback),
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
    const ph = payload.project_hierarchy && typeof payload.project_hierarchy === "object" ? payload.project_hierarchy : {};
    const oth = ph.other_projects, othList = Array.isArray(oth) ? oth : (oth && typeof oth === "object" && Array.isArray(oth.projects) ? oth.projects : []);
    const seen = new Set(), out = [], rolePool = byRole.map((r) => r.key), baseTs = Number(genTs) > 0 ? Math.floor(Number(genTs)) : Math.floor(Date.UTC(2026, 11, 8, 10, 45, 0) / 1000);
    const modelPool = byModel.filter((m) => !m.deprecated).map((m) => m.model_key);
    const pickRoles = (h) => (rolePool.length ? [0, 1, 2].map((k) => rolePool[(h + k) % rolePool.length]).filter((v, i, a) => a.indexOf(v) === i).join(", ") : "gemini-surgeon, repo-scout");
    [...(Array.isArray(ph.top_projects) ? ph.top_projects : []), ...othList].forEach((p, idx) => {
      if (!p || typeof p !== "object" || p.is_rollup || p.is_other || p.is_idle) return;
      const pid = String(p.project_id || p.id || "").trim();
      if (!pid || seen.has(pid)) return;
      const sessions = Array.isArray(p.sessions) ? p.sessions : [];
      const stRaw = Number(p.steps ?? p.window_steps ?? p.total_steps ?? 0);
      if (stRaw <= 0 && Number(p.runs || 0) <= 0 && !sessions.length) return;
      seen.add(pid);
      const h = ctx.hashStr(pid), sessCnt = Math.max(sessions.length, Number(p.active_sessions_count || p.total_sessions || 0), 1);
      const stTot = Math.max(1, Math.round(stRaw || sessCnt * (18 + (h % 14))));
      const runs = Math.max(1, Number(p.runs || 0) > 0 ? Math.round(Number(p.runs)) : Math.max(sessCnt, Math.round(stTot / (22 + (h % 12)))));
      const st7 = Number(p.last_7d?.steps || 0), st5 = Number(p.last_5h?.steps || 0);
      const r7 = st7 > 0 ? Math.max(1, Math.min(runs, Math.round(runs * clamp(st7 / stTot, 0.08, 0.88)))) : (p.last_7d == null && runs >= 3 && h % 4 !== 0 ? Math.max(1, Math.round(runs * 0.35)) : 0);
      const r5 = st5 > 0 ? Math.max(1, Math.min(r7 || runs, Math.round((r7 || runs) * clamp(st5 / Math.max(1, st7 || stTot), 0.12, 0.45)))) : (p.last_5h == null && r7 > 1 && h % 3 === 0 ? Math.max(1, Math.round(r7 * 0.25)) : 0);
      const maxExplicitTs = Math.max(parseTs(p), ...sessions.map(parseTs));
      const synthOff = r5 > 0 ? Math.min(17400, 600 + (h % 12000) + idx * 180) : (r7 > 0 ? Math.min(597600, 21600 + (h % 500000) + idx * 3600) : 648000 + idx * 43200 + (h % 21600));
      const lastUpdatedTs = maxExplicitTs > 0 ? maxExplicitTs : Math.max(1, baseTs - synthOff);
      const eff = ["L", "M", "H"][h % 3], avgSt = stTot / runs, sps = (eff === "L" ? 1.95 : eff === "M" ? 3.05 : 4.2) + (h % 13) * 0.12;
      const topMods = p.recent_pool_split?.["7d"]?.top_models || p.recent_pool_split?.["5h"]?.top_models || [];
      const mkList = Array.isArray(topMods) && topMods.length ? topMods.map((m) => String(m?.model_key || m?.key || m || "")).filter(Boolean) : [modelPool[h % Math.max(1, modelPool.length)] || ALL_MODELS[h % ALL_MODELS.length], ALL_MODELS[(h + 2) % ALL_MODELS.length]];
      const mk = String(p.dominant_model_key || mkList[0] || "hydrogen");
      const eo = Number(p.edit_ops || 0) > 0 ? Math.round(Number(p.edit_ops)) : Math.max(runs, Math.round(stTot * 0.28));
      const rl = Number(p.edit_ops || 0) > 0 ? Math.max(0, Math.round(Number(p.rework_loops || 0))) : Math.max(0, Math.round(eo * (0.04 + (h % 5) * 0.014)));
      const rwPct = p.first_pass_clean_pct != null && Number.isFinite(Number(p.first_pass_clean_pct)) ? clamp(100 - Number(p.first_pass_clean_pct), 0, 45) : Math.min(45, (rl / Math.max(1, eo)) * 100);
      const clPct = clamp(100 - rwPct, 0, 100), rwRuns = Math.min(runs, Math.max(rl > 0 ? 1 : 0, Math.round((runs * rwPct) / 100)));
      const gross = Number(p.gross_edited_lines || 0) > 0 ? Math.round(Number(p.gross_edited_lines)) : Math.max(eo * 6, Math.round(eo * (12 + (h % 8))));
      const svPct = Number(p.gross_edited_lines || 0) > 0 && p.surviving_edited_lines != null ? clamp((Number(p.surviving_edited_lines) / gross) * 100, 35, 99) : clamp(92 - rwPct * 0.4 + ((h % 5) - 2) * 1.3, 58, 97);
      const ch = computeCachePct(mk, eff, pid, ctx);
      const row = withHorizons(spRow({
        key: pid, project_id: pid, label: String(p.project_name || p.label || p.slug || pid), last_updated_ts: lastUpdatedTs,
        color_slot: p.color_slot != null ? Number(p.color_slot) : idx, effort: eff, effort_label: EFF_LBL[eff],
        session_count: sessCnt, active_models_summary: mkList.slice(0, 3).map((k) => ctx.canonModelLabel(k, k)).join(", "),
        top_roles_summary: p.top_roles_summary || (Array.isArray(p.top_roles) && p.top_roles.length ? p.top_roles.slice(0, 3).join(", ") : pickRoles(h)),
        model_key: mk, model_label: ctx.canonModelLabel(mk, mk), pool: ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner",
        deprecated: false, sunset_date: null, is_read_only: Boolean(p.is_read_only),
        runs, runs_5h: r5, runs_7d: r7, rework_runs: rwRuns, rework_loops: rl,
        failed_steps: Math.max(0, Math.round(Number(p.failed_tool_steps ?? Math.floor(stTot * (0.008 + (h % 3) * 0.005))))),
        edit_ops: eo, gross_lines: gross, surv_lines: Math.round((gross * svPct) / 100), survival_is_fallback: false,
        _cids: sessions.map((s) => s?.conversation_id).filter(Boolean),
      }, sps, (avgSt * sps) / 60, avgSt, clPct, svPct, rwPct, null, null, ch, ctx, srcTokPerRun(p, runs)), `proj:${pid}`, ctx);
      out.push(row);
    });
    return out.sort((a, b) => (b.last_updated_ts - a.last_updated_ts) || (b.runs - a.runs) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  }

  function buildSessionRows(payload, genTs, byModel, ctx) {
    const ps = payload.project_scope && typeof payload.project_scope === "object" ? payload.project_scope : null;
    if (!ps || !Array.isArray(ps.sessions)) return [];
    const pid = String(ps.project_id || ps.id || "project"), pname = String(ps.project_name || ps.label || pid);
    const modPool = byModel.filter((m) => !m.deprecated).map((m) => m.model_key);
    const out = [];
    ps.sessions.forEach((s, idx) => {
      if (!s || typeof s !== "object") return;
      const cid = String(s.conversation_id || s.id || "").trim();
      if (!cid) return;
      const stRaw = Number(s.window_steps ?? s.step_count ?? s.steps ?? 0);
      if (stRaw <= 0 && Number(s.runs || 0) <= 0) return;
      const h = ctx.hashStr(cid), shortId = String(s.short_id || cid.slice(0, 8)), lbl = String(s.title || shortId);
      const stTot = Math.max(1, Math.round(stRaw || 18)), subR = Math.max(0, Math.round(Number(s.subagent_runs || 0)));
      const runs = Math.max(1, Number(s.runs || 0) > 0 ? Math.round(Number(s.runs)) : Math.max(1, subR + Math.round(stTot / (24 + (h % 14)))));
      const ts = Number(s.last_updated_ts || 0) || Math.floor((Date.parse(s.last_updated || "") || 0) / 1000);
      const ageS = ts > 0 ? Math.max(0, genTs - ts) : -1;
      const r7 = ageS >= 0 ? (ageS <= 604800 ? Math.max(1, Math.round(runs * 0.6)) : 0) : (s.has_last_24h && Number(s.last_24h_steps || 0) > 0 ? Math.max(1, Math.round(runs * 0.5)) : (h % 3 !== 0 ? Math.max(1, Math.round(runs * 0.4)) : 0));
      const r5 = ageS >= 0 ? (ageS <= 18000 ? Math.max(1, Math.min(r7, Math.round(runs * 0.3))) : 0) : (r7 > 1 && h % 3 === 0 ? Math.max(1, Math.round(r7 * 0.25)) : 0);
      const eff = ["L", "M", "H"][h % 3], avgSt = stTot / runs, sps = (eff === "L" ? 1.9 : eff === "M" ? 2.95 : 4.15) + (h % 11) * 0.14;
      const mk = String(s.dominant_model_key || s.model_key || modPool[h % Math.max(1, modPool.length)] || "hydrogen");
      const eo = Math.max(runs, Math.round(stTot * 0.26)), rl = Math.max(0, Math.round(eo * (0.04 + (h % 5) * 0.014)));
      const rwPct = Math.min(45, (rl / Math.max(1, eo)) * 100), clPct = clamp(100 - rwPct, 0, 100);
      const rwRuns = Math.min(runs, Math.max(rl > 0 ? 1 : 0, Math.round((runs * rwPct) / 100)));
      const gross = Math.max(eo * 6, Math.round(eo * (12 + (h % 8)))), svPct = clamp(92 - rwPct * 0.4 + ((h % 5) - 2) * 1.3, 58, 97);
      const ch = computeCachePct(mk, eff, cid, ctx);
      out.push(withHorizons(spRow({
        key: cid, conversation_id: cid, short_id: shortId, label: lbl,
        project_id: String(s.project_id || pid), project_name: String(s.project_name || pname),
        color_slot: s.color_slot != null ? Number(s.color_slot) : idx, effort: eff, effort_label: EFF_LBL[eff],
        model_key: mk, model_label: ctx.canonModelLabel(s.dominant_model_label || mk, mk),
        pool: ctx.GOOGLE_KEYS.has(mk) ? "Google" : "Partner", deprecated: ctx.DEPRECATED_MODEL_KEYS.has(mk),
        sunset_date: ctx.DEPRECATED_MODEL_KEYS.has(mk) ? "2026-11-30" : null, is_read_only: false,
        runs, runs_5h: r5, runs_7d: r7, rework_runs: rwRuns, rework_loops: rl,
        failed_steps: Math.max(0, Math.floor(stTot * (0.008 + (h % 3) * 0.005))),
        edit_ops: eo, gross_lines: gross, surv_lines: Math.round((gross * svPct) / 100), survival_is_fallback: false,
      }, sps, (avgSt * sps) / 60, avgSt, clPct, svPct, rwPct, null, null, ch, ctx, srcTokPerRun(s, runs)), `sess:${cid}`, ctx));
    });
    return out.sort((a, b) => b.runs - a.runs || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  }

  function buildScatterSlices(entities, tiers, genTs, maxSlices, ctx, tagFn) {
    const out = [], totRuns = entities.reduce((s, x) => s + x.runs, 0), tierMap = new Map();
    (Array.isArray(tiers) ? tiers : []).forEach((t) => {
      const g = tierMap.get(t.key) || []; g.push(t); tierMap.set(t.key, g);
    });
    const cap = Math.min(maxSlices, Math.max(entities.length * 3, Math.min(maxSlices, totRuns)));
    entities.forEach((x) => {
      const xTiers = tierMap.get(x.key) || [x];
      const n = Math.max(entities.length <= 30 ? Math.min(3, Math.max(1, x.runs)) : 1, Math.min(Math.ceil(maxSlices / Math.max(1, entities.length)) + 4, Math.round((x.runs / Math.max(1, totRuns)) * cap)));
      for (let i = 0; i < n && out.length < maxSlices; i += 1) {
        const dh = ctx.hashStr(`${x.key}:${i}`), tObj = xTiers[i < xTiers.length ? i : (dh % xTiers.length)];
        const b = tObj.runs_5h > 0 && (i === 0 || i % 5 === 0) ? "5h" : (tObj.runs_7d > 0 && i % 3 !== 1 ? "7d" : (x.runs_5h > 0 && i === 0 ? "5h" : (x.runs_7d > 0 && i % 3 !== 1 ? "7d" : "older")));
        const ts = genTs - (b === "5h" ? 900 + (dh % 14400) : (b === "7d" ? 21600 + (dh % 540000) : 648000 + (dh % 950400)));
        const st = Math.max(1, Math.round(tObj.avg_steps * (0.68 + (dh % 65) * 0.01)));
        const sps = ctx.r2(tObj.sec_per_step * (0.74 + ((dh >>> 4) % 53) * 0.01));
        const fp = ctx.r1(clamp(tObj.clean_pct + (((dh >>> 8) % 21) - 10) * 1.1, 0, 100));
        const sv = ctx.r1(clamp(tObj.survival_pct + (((dh >>> 12) % 19) - 9) * 1.2, 0, 100));
        const ch = ctx.r1(clamp((tObj.cache_pct != null ? tObj.cache_pct : 78) + (((dh >>> 6) % 17) - 8) * 1.1, 0, 100));
        const baseTk = Math.max(800, Number(tObj.tokens_per_run || x.tokens_per_run || st * 2200));
        const tk = Math.max(250, Math.round(baseTk * Math.exp(((((dh >>> 14) % 29) - 14) / 14) * 0.65)));
        const rl = x.is_read_only ? 0 : (fp < 90 ? 1 + ((dh >>> 16) % 3) : 0), fs = x.failed_steps > 0 && ((dh >>> 20) % 4 === 0) ? 1 : 0;
        const base = {
          r: x.key, m: x.model_key, ml: x.model_label, e: tObj.effort || x.effort, b, ts, st, sps, tk,
          dm: ctx.r2((st * sps) / 60), rw: (rl > 0 || fs > 0) ? 1 : 0, fp, sv, ch, dep: Boolean(x.deprecated),
          sf: Boolean(x.survival_is_fallback), rl, fs, n: 1,
          eo: x.is_read_only ? 0 : Math.max(1, Math.round((x.edit_ops / x.runs) * (0.6 + ((dh >>> 22) % 8) * 0.1))),
        };
        out.push(tagFn ? Object.assign(base, tagFn(x, i, dh)) : base);
      }
    });
    return out.slice(0, maxSlices);
  }

  function decorateSpeed(payload, helpers) {
    if (!payload || typeof payload !== "object" || payload.speed_first_pass) return payload;
    const ctx = resolveCtx(helpers);
    const list = Array.isArray(payload.subagent_list) ? payload.subagent_list.filter((s) => s && Number(s.runs || 0) > 0) : [];
    const endMs = Date.parse(payload.generated_at || payload.period?.end_date || payload.period?.end_iso || "") || Date.UTC(2026, 11, 8, 10, 45, 0);
    const startMs = Date.parse(payload.period?.start_date || payload.period?.start_iso || "") || (endMs - 14 * 86400000);
    const genTs = Math.floor(endMs / 1000);
    const byRole = list.map((s) => buildRoleRow(s, ctx));
    const { byModel } = buildModelRows(byRole, payload, ctx);
    const byProject = buildProjectRows(payload, byRole, byModel, ctx, genTs);
    const bySession = buildSessionRows(payload, genTs, byModel, ctx);
    const subTiers = buildEffortMediansDemo(byRole, "subagents", ctx);
    const modTiers = buildEffortMediansDemo(byModel, "models", ctx);
    const projTiers = buildEffortMediansDemo(byProject, "projects", ctx);
    const sessTiers = buildEffortMediansDemo(bySession, "sessions", ctx);
    [byRole, byModel, byProject, bySession, subTiers, modTiers, projTiers, sessTiers].forEach(attachShares);
    const sliceRuns = buildScatterSlices(byRole, subTiers, genTs, 120, ctx);
    const modelRuns = buildScatterSlices(byModel, modTiers, genTs, 120, ctx, (x) => ({ r: (x.active_roles && x.active_roles[0]) || x.key }));
    const projectRuns = buildScatterSlices(byProject, projTiers, genTs, 140, ctx, (x, i) => ({
      p: x.project_id, pl: x.label, cid: x._cids && x._cids.length ? x._cids[i % x._cids.length] : "",
    }));
    const sessionRuns = buildScatterSlices(bySession, sessTiers, genTs, 140, ctx, (x) => ({
      cid: x.conversation_id, p: x.project_id, pl: x.project_name, sl: x.label,
    }));
    byProject.forEach((p) => { delete p._cids; });
    payload.speed_first_pass = {
      schema_version: 2, window_start: new Date(startMs).toISOString(), window_end: new Date(endMs).toISOString(),
      generated_ts: genTs, total_runs: byRole.reduce((s, x) => s + x.runs, 0),
      model_total_runs: byModel.reduce((s, x) => s + x.runs, 0),
      runs_5h: byRole.reduce((s, x) => s + x.runs_5h, 0), runs_7d: byRole.reduce((s, x) => s + x.runs_7d, 0),
      has_duration_data: byRole.length > 0, has_survival_data: byRole.some((r) => !r.survival_is_fallback),
      has_cache_data: byRole.length > 0, deprecated_model_count: byModel.filter((m) => m.deprecated).length,
      deprecated_role_count: byRole.filter((r) => r.deprecated).length, bucket_seconds: 86400, bucket_label: "1d",
      by_role: byRole, by_model: byModel, by_project: byProject, by_session: bySession,
      effort_medians: { subagents: subTiers, models: modTiers, projects: projTiers, sessions: sessTiers },
      runs: sliceRuns, model_runs: modelRuns, project_runs: projectRuns, session_runs: sessionRuns,
    };
    return payload;
  }

  const api = { decorateSpeed, buildHorizons, buildEffortMediansDemo };
  if (typeof window !== "undefined") { window.V9DemoSpeed = api; window.AgyV9 = Object.assign(window.AgyV9 || {}, { DemoSpeed: api }); }
})();
