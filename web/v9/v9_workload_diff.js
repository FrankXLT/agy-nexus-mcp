/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Difficulty Workload Math, Demo Synthesis, Horizon Shares & Caliper DOM */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const SVG_NS = "http://www.w3.org/2000/svg";
  const TIERS = ["H", "M", "L"];
  const TIER_META = {
    H: { label: "High", weight: 1, cls: "is-h" },
    M: { label: "Med", weight: 0.68, cls: "is-m" },
    L: { label: "Low", weight: 0.38, cls: "is-l" },
  };
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\)|(?:Canvas|CanvasText|GrayText|Highlight|HighlightText|LinkText|ButtonText))$/;

  const normKey = (s) => String(s || "").trim().toLowerCase();
  const fin = (v, fb = 0) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : fb);
  const clampPct = (v) => Math.max(0, Math.min(100, Number.isFinite(v) ? v : 0));
  const round1 = (v) => Math.round(fin(v, 0) * 10) / 10;
  const safeCol = (c) => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : "var(--accent-primary, #2563EB)");
  const isDark = () => String((typeof document !== "undefined" ? document.documentElement?.getAttribute?.("data-theme") : "") || V9.state?.theme || "").startsWith("dark");
  const sumArr = (a) => (Array.isArray(a) ? a.reduce((acc, v) => acc + Math.max(0, Number(v || 0)), 0) : 0);
  const readBaseNum = (v) => Math.max(0, Number(v && typeof v === "object" ? v.value : v) || 0);
  const isTierDictEntry = (e) => Boolean(e && typeof e === "object" && TIERS.some((t) => e[t] && !Array.isArray(e[t]) && typeof e[t] === "object"));
  const normModelLbl = (raw) => (V9.UiShared?.normalizeModelLabel ? (V9.UiShared.normalizeModelLabel(raw) || String(raw || "").trim()) : String(raw || "").trim());

  function parseColorRgb(raw, fallback) {
    let s = String(raw || "").trim();
    if (s.startsWith("var(")) {
      const mVar = s.match(/^var\((--[a-zA-Z0-9_-]+)/);
      if (mVar && typeof getComputedStyle === "function" && typeof document !== "undefined" && document?.documentElement) {
        const resolved = getComputedStyle(document.documentElement).getPropertyValue(mVar[1]).trim();
        if (resolved) s = resolved;
      }
    }
    const hex = s.match(/^#([0-9a-fA-F]{3,8})$/);
    if (hex) {
      let h = hex[1];
      if (h.length === 3 || h.length === 4) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
      return { r: parseInt(h.slice(0, 2), 16), g: parseInt(h.slice(2, 4), 16), b: parseInt(h.slice(4, 6), 16) };
    }
    const rgb = s.match(/^rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/i);
    if (rgb) return { r: Math.min(255, Number(rgb[1])), g: Math.min(255, Number(rgb[2])), b: Math.min(255, Number(rgb[3])) };
    return fallback || { r: 37, g: 99, b: 235 };
  }

  function blendTowardSurface(colRaw, surfaceRaw, weight) {
    const c = parseColorRgb(colRaw, isDark() ? { r: 96, g: 165, b: 250 } : { r: 37, g: 99, b: 235 });
    const s = parseColorRgb(surfaceRaw, isDark() ? { r: 15, g: 23, b: 42 } : { r: 255, g: 255, b: 255 });
    const w = Math.max(0, Math.min(1, Number(weight))), mix = (a, b) => Math.round(a * w + b * (1 - w));
    return `rgb(${mix(c.r, s.r)}, ${mix(c.g, s.g)}, ${mix(c.b, s.b)})`;
  }

  function hatchDecalForSurface(surfaceRaw) {
    const s = parseColorRgb(surfaceRaw, isDark() ? { r: 15, g: 23, b: 42 } : { r: 255, g: 255, b: 255 });
    const lum = (0.299 * s.r + 0.587 * s.g + 0.114 * s.b) / 255;
    return { dashArrayX: [1, 0], dashArrayY: [2, 3], rotation: Math.PI / 4, color: `rgba(${s.r}, ${s.g}, ${s.b}, ${lum > 0.5 ? "0.58" : "0.48"})` };
  }

  function hashSeed(str) {
    let h = 2166136261;
    for (let i = 0, s = String(str || ""); i < s.length; i += 1) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return Math.abs(h);
  }

  function baseTierWeights(key) {
    const k = normKey(key);
    let wH = 0.28, wM = 0.44;
    if (/opus|architect|security|reviewer|verifier|synthesis|lead/.test(k)) { wH = 0.46; wM = 0.36; }
    else if (/sonnet|carbon|surgeon|dev|implement|backend|frontend/.test(k)) { wH = 0.34; wM = 0.44; }
    else if (/flash|hydrogen|neon|haiku|explorer|scout|triage|docs/.test(k)) { wH = 0.16; wM = 0.38; }
    else { const mod = (hashSeed(k) % 19) / 100; wH = 0.2 + mod; wM = 0.46 - mod * 0.4; }
    return { H: wH, M: wM, L: Math.max(0.08, 1 - wH - wM) };
  }

  function splitValueExact(total, wH, wM, asFloat) {
    const t = Math.max(0, Number(total || 0));
    if (t === 0) return { H: 0, M: 0, L: 0 };
    if (asFloat) {
      const h = Number((t * wH).toFixed(4)), m = Number((t * wM).toFixed(4));
      return { H: h, M: m, L: Math.max(0, Number((t - h - m).toFixed(4))) };
    }
    const ti = Math.round(t), h = Math.min(ti, Math.round(ti * wH)), m = Math.min(ti - h, Math.round(ti * wM));
    return { H: h, M: m, L: Math.max(0, ti - h - m) };
  }

  function splitSeriesArrays(key, values, asFloat) {
    const w = baseTierWeights(key), seed = hashSeed(key) % 13, H = [], M = [], L = [];
    for (let i = 0; i < values.length; i += 1) {
      const wave = ((i + seed) % 5 - 2) * 0.025;
      const wH = Math.min(0.75, Math.max(0.08, w.H + wave)), wM = Math.min(0.75 - wH, Math.max(0.12, w.M - wave * 0.5));
      const sp = splitValueExact(values[i], wH, wM, asFloat);
      H.push(sp.H); M.push(sp.M); L.push(sp.L);
    }
    return { H, M, L };
  }

  function collectSubagentModelCandidates(meta) {
    const out = [], seen = new Set();
    const push = (mk, lbl) => {
      const k = String(mk || "").trim(), l = normModelLbl(lbl || k);
      const sig = normKey(k || l);
      if (!sig || seen.has(sig)) return;
      seen.add(sig);
      out.push({ key: k || l, label: l || k });
    };
    if (meta) {
      push(meta.dominant_model_key, meta.dominant_model_label);
      const rm = meta.recent_models;
      if (rm && typeof rm === "object") ["5h", "7d"].forEach((w) => (rm[w] || []).forEach((x) => push(x?.model_key, x?.label)));
    }
    return out;
  }

  function buildDemoSection(specs, isSubagents) {
    const entries = {}, rawBuckets = [];
    specs.forEach(({ key, dates, stepsArr, tokArr, meta }) => {
      const sSplit = splitSeriesArrays(key, stepsArr, false), tSplit = tokArr.length ? splitSeriesArrays(key, tokArr, false) : null, baseW = baseTierWeights(key);
      let sTot = { H: sumArr(sSplit.H), M: sumArr(sSplit.M), L: sumArr(sSplit.L) };
      if (sTot.H + sTot.M + sTot.L === 0 && meta) {
        const fbS = Math.max(0, Number(meta.steps ?? meta.window_steps ?? meta.actual_calls ?? meta.calls ?? 0));
        if (fbS > 0) sTot = splitValueExact(fbS, baseW.H, baseW.M, false);
      }
      let tTot = tSplit ? { H: sumArr(tSplit.H), M: sumArr(tSplit.M), L: sumArr(tSplit.L) } : { H: 0, M: 0, L: 0 };
      if (tTot.H + tTot.M + tTot.L === 0 && meta) {
        const fbT = Math.max(0, Number(meta.tokens ?? meta.est_tokens ?? meta.window_tokens ?? 0));
        if (fbT > 0) tTot = splitValueExact(fbT, baseW.H, baseW.M, false);
      }
      const sAll = sTot.H + sTot.M + sTot.L, tAll = tTot.H + tTot.M + tTot.L;
      const runsScalar = Math.max(0, Number(meta?.runs ?? meta?.actual_calls ?? meta?.calls ?? meta?.active_sessions_count ?? 0));
      const rTot = sAll > 0 ? splitValueExact(runsScalar, sTot.H / sAll, sTot.M / sAll, false) : splitValueExact(runsScalar, baseW.H, baseW.M, false);
      const mCands = isSubagents ? collectSubagentModelCandidates(meta) : [], entry = { dates };
      TIERS.forEach((tier, tIdx) => {
        const sRatio = sAll > 0 ? sTot[tier] / sAll : baseW[tier], tRatio = tAll > 0 ? tTot[tier] / tAll : sRatio;
        const h5 = meta?.last_5h, h7 = meta?.last_7d, seed = hashSeed(`${key}:${tier}`);
        const f5 = 0.14 + (seed % 11) * 0.01, f7 = 0.4 + (seed % 17) * 0.012;
        const bkt = {
          steps: sTot[tier], tokens: tTot[tier], runs: rTot[tier],
          series_steps: sSplit[tier], series_tokens: tSplit ? tSplit[tier] : sSplit[tier].map(() => 0),
          _raw5S: h5 ? (h5.steps != null ? Math.round(fin(h5.steps, 0) * sRatio) : 0) : Math.round(sTot[tier] * f5),
          _raw5T: h5 ? (h5.tokens != null ? Math.round(fin(h5.tokens, 0) * tRatio) : 0) : Math.round(tTot[tier] * f5),
          _raw7S: h7 ? (h7.steps != null ? Math.round(fin(h7.steps, 0) * sRatio) : 0) : Math.round(sTot[tier] * f7),
          _raw7T: h7 ? (h7.tokens != null ? Math.round(fin(h7.tokens, 0) * tRatio) : 0) : Math.round(tTot[tier] * f7),
          _sRatio: sRatio, _tRatio: tRatio, _meta: meta,
        };
        if (isSubagents && mCands.length) {
          const picked = mCands[Math.min(tIdx, mCands.length - 1)] || mCands[0];
          bkt.dominant_model_key = picked.key; bkt.dominant_model_label = picked.label;
        }
        entry[tier] = bkt; rawBuckets.push(bkt);
      });
      entries[key] = entry;
    });
    const g5S = rawBuckets.reduce((a, b) => a + b._raw5S, 0), g5T = rawBuckets.reduce((a, b) => a + b._raw5T, 0);
    const g7S = rawBuckets.reduce((a, b) => a + b._raw7S, 0), g7T = rawBuckets.reduce((a, b) => a + b._raw7T, 0);
    rawBuckets.forEach((b) => {
      const m5 = b._meta?.last_5h, m7 = b._meta?.last_7d;
      const e5S = m5 && (m5.steps_pct != null || m5.share_pct != null) ? fin(m5.steps_pct ?? m5.share_pct, 0) : null;
      const e5T = m5 && (m5.tokens_pct != null || e5S != null) ? fin(m5.tokens_pct ?? e5S, 0) : null;
      const e7S = m7 && (m7.steps_pct != null || m7.share_pct != null) ? fin(m7.steps_pct ?? m7.share_pct, 0) : null;
      const e7T = m7 && (m7.tokens_pct != null || e7S != null) ? fin(m7.tokens_pct ?? e7S, 0) : null;
      const p5S = e5S != null ? round1(e5S * b._sRatio) : (g5S > 0 ? round1((b._raw5S * 100) / g5S) : 0);
      const p5T = e5T != null ? round1(e5T * b._tRatio) : (g5T > 0 ? round1((b._raw5T * 100) / g5T) : p5S);
      const p7S = e7S != null ? round1(e7S * b._sRatio) : (g7S > 0 ? round1((b._raw7S * 100) / g7S) : 0);
      const p7T = e7T != null ? round1(e7T * b._tRatio) : (g7T > 0 ? round1((b._raw7T * 100) / g7T) : p7S);
      b.last_5h = { steps: b._raw5S, tokens: b._raw5T, steps_pct: p5S, tokens_pct: p5T, share_pct: p5S, live: m5 ? m5.live !== false : true };
      b.last_7d = { steps: b._raw7S, tokens: b._raw7T, steps_pct: p7S, tokens_pct: p7T, share_pct: p7S, live: m7 ? m7.live !== false : true };
      b.share_5h_pct = p5S; b.share_7d_pct = p7S;
      delete b._raw5S; delete b._raw5T; delete b._raw7S; delete b._raw7T; delete b._sRatio; delete b._tRatio; delete b._meta;
    });
    return entries;
  }

  function buildDemoDifficultyWorkload(bundle) {
    const b = bundle || {}, ms = b.model_series || {}, mDates = ms.dates || [], ss = b.subagent_series || {};
    const mRows = (b.model_usage_vs_target?.length ? b.model_usage_vs_target : null) || (b.project_scope?.model_usage_vs_target?.length ? b.project_scope.model_usage_vs_target : null) || b.model_balance || [];
    const mMap = new Map(); mRows.forEach((m) => { const k = m?.model_key || m?.key; if (k) mMap.set(normKey(k), m); });
    const sMap = new Map(); (b.subagent_list || b.project_scope?.subagent_list || []).forEach((s) => { if (s?.role) sMap.set(normKey(s.role), s); });
    const mSpecs = (ms.keys || []).map((k) => ({ key: k, dates: mDates, stepsArr: Array.isArray(ms.layers?.[k]) ? ms.layers[k] : [], tokArr: Array.isArray(ms.token_layers?.[k]) ? ms.token_layers[k] : [], meta: mMap.get(normKey(k)) || null }));
    const sSpecs = (ss.keys || []).map((k) => ({ key: k, dates: ss.dates || mDates, stepsArr: Array.isArray(ss.layers?.[k]) ? ss.layers[k] : [], tokArr: Array.isArray(ss.token_layers?.[k]) ? ss.token_layers[k] : [], meta: sMap.get(normKey(k)) || null }));
    let pSpecs = [];
    if (b.project_scope && b.project_sessions_series) {
      const pss = b.project_sessions_series, sessMap = new Map();
      (pss.sessions || []).forEach((s) => { const cid = s?.conversation_id || s?.session_id; if (cid) sessMap.set(cid, s); });
      pSpecs = (pss.keys || []).map((k) => ({ key: k, dates: pss.dates || mDates, stepsArr: Array.isArray(pss.layers?.[k]) ? pss.layers[k] : [], tokArr: Array.isArray(pss.token_layers?.[k]) ? pss.token_layers[k] : [], meta: sessMap.get(k) || null }));
    } else {
      const ph = b.project_hierarchy || {}, oth = ph.other_projects, seenP = new Set();
      const othArr = Array.isArray(oth) ? oth : (Array.isArray(oth?.projects) ? oth.projects : (oth && typeof oth === "object" && !oth.is_rollup ? [oth] : []));
      [...(ph.top_projects || []), ...othArr].forEach((p) => {
        if (!p || !p.project_id || p.is_rollup || seenP.has(p.project_id)) return;
        seenP.add(p.project_id);
        pSpecs.push({ key: p.project_id, dates: ph.dates || mDates, stepsArr: Array.isArray(p.steps_series) ? p.steps_series : [], tokArr: Array.isArray(p.tokens_series) ? p.tokens_series : [], meta: p });
      });
    }
    return { models: buildDemoSection(mSpecs, false), subagents: buildDemoSection(sSpecs, true), projects: buildDemoSection(pSpecs, false) };
  }

  function resolveDiffMap(bundle, kind) {
    const dw = bundle?.difficulty_workload, dwDates = Array.isArray(dw?.dates) ? dw.dates : null, raw = dw?.[kind];
    const hasByKey = Boolean(raw && typeof raw === "object" && raw.by_key && typeof raw.by_key === "object");
    const map = hasByKey ? raw.by_key : raw;
    if (hasByKey || (map && typeof map === "object" && Object.keys(map).length)) return { map, dates: Array.isArray(raw?.dates) ? raw.dates : dwDates };
    return { map: buildDemoDifficultyWorkload(bundle)[kind === "sessions" ? "projects" : kind] || {}, dates: dwDates };
  }

  function resolveEntityDiffEntry(diffMap, keys, labels) {
    const map = diffMap || {};
    for (const c of [...(keys || []), ...(labels || [])]) {
      if (c && map[c]) return map[c];
      const hitKey = Object.keys(map).find((dk) => normKey(dk) === normKey(c));
      if (hitKey && map[hitKey]) return map[hitKey];
    }
    return null;
  }

  function extractTierData(entry, metric, fallbackDates) {
    const fb = Array.isArray(entry?.dates) ? entry.dates : (Array.isArray(fallbackDates) ? fallbackDates : null);
    if (isTierDictEntry(entry)) {
      const sKey = metric === "tokens" ? "series_tokens" : (metric === "cost" ? "series_cost" : "series_steps");
      const tKey = metric === "tokens" ? "tokens" : (metric === "cost" ? "cost_micros" : "steps");
      const pickArr = (t) => (Array.isArray(entry[t]?.[sKey]) ? entry[t][sKey] : null), pickTot = (t) => Math.max(0, Number(entry[t]?.[tKey] || 0));
      return { rawH: pickArr("H"), rawM: pickArr("M"), rawL: pickArr("L"), totH: pickTot("H"), totM: pickTot("M"), totL: pickTot("L"), dates: fb, isDict: true };
    }
    const src = (metric === "tokens" && entry?.tokens?.H) ? entry.tokens : entry;
    return { rawH: src?.H, rawM: src?.M, rawL: src?.L, totH: 0, totM: 0, totL: 0, dates: Array.isArray(entry?.dates) ? entry.dates : (Array.isArray(src?.dates) ? src.dates : fb), isDict: false };
  }

  function tierTotalsFrom(td, entityKey) {
    let tH = td.isDict ? td.totH : sumArr(td.rawH), tM = td.isDict ? td.totM : sumArr(td.rawM), tL = td.isDict ? td.totL : sumArr(td.rawL);
    if (td.isDict && tH + tM + tL <= 0) { tH = sumArr(td.rawH); tM = sumArr(td.rawM); tL = sumArr(td.rawL); }
    const tot = tH + tM + tL;
    return tot > 0 ? { H: tH / tot, M: tM / tot } : baseTierWeights(entityKey);
  }

  function matchTierBins(targetDates, bDates, bH, bM, bL) {
    if (!Array.isArray(targetDates) || !targetDates.length || !Array.isArray(bDates) || !bDates.length) return null;
    const fmtLbl = V9.Charts?.formatShortDateLabel, byLbl = new Map();
    for (let j = 0; j < bDates.length; j += 1) {
      const rk = normKey(bDates[j]), fk = typeof fmtLbl === "function" ? normKey(fmtLbl(bDates[j], false)) : "";
      if (rk) byLbl.set(rk, j); if (fk) byLbl.set(fk, j);
    }
    const idxs = targetDates.map((td) => {
      const rk = normKey(td), hit = rk ? byLbl.get(rk) : undefined;
      return hit !== undefined ? hit : (typeof fmtLbl === "function" ? byLbl.get(normKey(fmtLbl(td, false))) : undefined);
    });
    return idxs.some((j) => j !== undefined) ? idxs.map((j) => (j !== undefined ? [Number(bH[j] || 0), Number(bM[j] || 0), Number(bL[j] || 0)] : null)) : null;
  }

  function binEntityTiers(entry, targetLen, baseData, metric, isCost, entityKey, opts) {
    const td = extractTierData(entry, metric, opts?.fallbackDates), { rawH, rawM, rawL, dates } = td, fbW = tierTotalsFrom(td, entityKey);
    let aligned = null;
    if (Array.isArray(rawH) && Array.isArray(rawM) && Array.isArray(rawL)) {
      const targetDates = Array.isArray(opts?.targetDates) ? opts.targetDates : [], PG = V9.PeriodGrid;
      let bH = rawH, bM = rawM, bL = rawL, bDates = dates || [];
      if (Array.isArray(dates) && dates.length && PG && typeof PG.binSeries === "function") {
        const st = V9.state || {}, tf = st.timeframe || "month", mode = st.mode || "to_date", bRef = opts?.bundle || st.bundle, wPx = Number(opts?.widthPx || 0);
        const plotW = (wPx > 0 ? (PG.containerToPlotWidth ? PG.containerToPlotWidth(wPx) : Math.max(200, Math.round(wPx - 68))) : 0) || PG.measureActivePlotWidth?.() || 0;
        const subDayAvailable = dates.some((d) => /(?:T|\s)\d{2}(?::\d{2})?$/.test(String(d || "")));
        const reqRes = (st.preferredResolution !== undefined ? st.preferredResolution : st.resolution) || (PG.defaultResolutionFor ? PG.defaultResolutionFor(tf, mode, bRef, plotW) : "1d");
        const effRes = PG.autoCoarsenResolution ? PG.autoCoarsenResolution(tf, mode, reqRes, plotW, { bundle: bRef, offset: st.offset || 0, subDayAvailable }) : reqRes;
        const binned = PG.binSeries(dates, { H: rawH, M: rawM, L: rawL }, TIERS, effRes, { keepEmpty: true, plotWidth: plotW });
        bH = binned.layers?.H || []; bM = binned.layers?.M || []; bL = binned.layers?.L || []; bDates = binned.dates || [];
      }
      aligned = matchTierBins(targetDates, bDates, bH, bM, bL) || (bDates !== dates ? matchTierBins(targetDates, dates || [], rawH, rawM, rawL) : null);
      if (!aligned && bH.length === targetLen && bM.length === targetLen && bL.length === targetLen) aligned = Array.from({ length: targetLen }, (_, i) => [Number(bH[i] || 0), Number(bM[i] || 0), Number(bL[i] || 0)]);
    }
    const out = { H: [], M: [], L: [] };
    for (let i = 0; i < targetLen; i += 1) {
      const pair = aligned && aligned[i], sum = pair ? pair[0] + pair[1] + pair[2] : 0;
      const w = sum > 0 ? { H: pair[0] / sum, M: pair[1] / sum } : fbW, sp = splitValueExact(readBaseNum(baseData[i]), w.H, w.M, isCost);
      out.H.push(sp.H); out.M.push(sp.M); out.L.push(sp.L);
    }
    return out;
  }

  function sumTierTotals(entry, metric, fallbackVal, key) {
    const w = tierTotalsFrom(extractTierData(entry, metric, null), key);
    return splitValueExact(fallbackVal, w.H, w.M, false);
  }

  function countActiveDifficultyTiers(bundle, kind, entities, metric) {
    const effKind = (kind === "projects" && bundle?.project_scope && bundle?.project_sessions_series && bundle?.difficulty_workload?.sessions) ? "sessions" : kind;
    const { map: diffMap } = resolveDiffMap(bundle, effKind);
    const active = new Set();
    const list = Array.isArray(entities) && entities.length
      ? entities.map((e) => e?.entry || resolveEntityDiffEntry(diffMap, [e?.key], [e?.name])).filter(Boolean)
      : Object.values(diffMap || {});
    list.forEach((entry) => {
      if (!entry || typeof entry !== "object") return;
      if (isTierDictEntry(entry)) {
        TIERS.forEach((t) => {
          const b = entry[t];
          if (!b || typeof b !== "object") return;
          if (fin(b.steps, 0) > 0 || fin(b.tokens, 0) > 0 || fin(b.cost_micros, 0) > 0 || fin(b.runs, 0) > 0
            || sumArr(b.series_steps) > 0 || sumArr(b.series_tokens) > 0 || sumArr(b.series_cost) > 0) active.add(t);
        });
      } else {
        const src = (metric === "tokens" && entry.tokens?.H) ? entry.tokens : entry;
        TIERS.forEach((t) => { if (sumArr(src?.[t]) > 0) active.add(t); });
      }
    });
    return active.size;
  }

  function resolveSectionHorizonTotals(diffMap, metric) {
    const rawK = metric === "cost" ? "cost_micros" : (metric === "tokens" ? "tokens" : "steps");
    let tot5 = 0, tot7 = 0;
    Object.values(diffMap || {}).forEach((entry) => {
      if (!entry || typeof entry !== "object") return;
      TIERS.forEach((t) => {
        const b = entry[t];
        if (!b || Array.isArray(b) || typeof b !== "object") return;
        if (b.last_5h && b.last_5h.live !== false) tot5 += Math.max(0, fin(b.last_5h[rawK], 0));
        if (b.last_7d && b.last_7d.live !== false) tot7 += Math.max(0, fin(b.last_7d[rawK], 0));
      });
    });
    return { tot5, tot7, rawK };
  }

  function resolveTierWindowShares(entry, tier, metric, entity, sectionTotals, isLive) {
    const pk = metric === "cost" ? "cost_pct" : (metric === "tokens" ? "tokens_pct" : "steps_pct");
    const rawK = metric === "cost" ? "cost_micros" : (metric === "tokens" ? "tokens" : "steps");
    const b = entry && !Array.isArray(entry[tier]) && typeof entry[tier] === "object" ? entry[tier] : null;
    const l5 = b?.last_5h, l7 = b?.last_7d;
    const live5 = isLive !== false && (!l5 || l5.live !== false) && (!entity?.last_5h || entity.last_5h.live !== false);
    const live7 = isLive !== false && (!l7 || l7.live !== false) && (!entity?.last_7d || entity.last_7d.live !== false);
    const td = extractTierData(entry, metric, null);
    let tH = td.isDict ? td.totH : sumArr(td.rawH), tM = td.isDict ? td.totM : sumArr(td.rawM), tL = td.isDict ? td.totL : sumArr(td.rawL);
    if (td.isDict && tH + tM + tL <= 0) { tH = sumArr(td.rawH); tM = sumArr(td.rawM); tL = sumArr(td.rawL); }
    const tot = tH + tM + tL, fbW = baseTierWeights(entity?.key || entity?.name || "");
    const tierRatio = tot > 0 ? (tier === "H" ? tH : (tier === "M" ? tM : tL)) / tot : (fbW[tier] || 0);
    const pickWin = (winObj, shareField, entWin, secTot) => {
      if (winObj && typeof winObj === "object") {
        if (winObj[pk] != null && Number.isFinite(Number(winObj[pk]))) return Number(winObj[pk]);
        if (metric !== "tokens" && winObj.share_pct != null && Number.isFinite(Number(winObj.share_pct))) return Number(winObj.share_pct);
        if (secTot > 0 && winObj[rawK] != null && Number.isFinite(Number(winObj[rawK]))) return round1((Number(winObj[rawK]) * 100) / secTot);
        if (winObj.share_pct != null && Number.isFinite(Number(winObj.share_pct))) return Number(winObj.share_pct);
      }
      if (metric !== "tokens" && b && b[shareField] != null && Number.isFinite(Number(b[shareField]))) return Number(b[shareField]);
      if (entWin && typeof entWin === "object") {
        const ep = fin(entWin[pk] ?? entWin.share_pct ?? entWin.pct, NaN);
        if (Number.isFinite(ep)) return round1(ep * tierRatio);
      }
      return 0;
    };
    const pct5 = live5 ? pickWin(l5, "share_5h_pct", entity?.last_5h, sectionTotals?.tot5 || 0) : 0;
    const pct7 = live7 ? pickWin(l7, "share_7d_pct", entity?.last_7d, sectionTotals?.tot7 || 0) : 0;
    const prev5 = live5 && (b?.prev_5h || entity?.prev_5h) ? pickWin(b?.prev_5h, "", entity?.prev_5h, 0) : 0;
    const prev7 = live7 && (b?.prev_7d || entity?.prev_7d) ? pickWin(b?.prev_7d, "", entity?.prev_7d, 0) : 0;
    return { live5, live7, pct5, pct7, prev5, prev7 };
  }

  function computeScaleMax(items) {
    let maxVal = 0;
    const push = (v) => { const n = fin(v, NaN); if (Number.isFinite(n) && n >= 0 && n > maxVal) maxVal = n; };
    (Array.isArray(items) ? items : []).forEach((it) => {
      if (it == null) return;
      if (typeof it !== "object") { push(it); return; }
      if (it.collapsed === true || it.is_collapsed === true) return;
      const rec = it.recent && typeof it.recent === "object" ? it.recent : null;
      [
        it.sharePct, it.share_pct, it.actual_pct, it.targetPct, it.target_pct,
        it.last5hPct, it.last_5h_pct, rec?.last_5h?.pct, it.last_5h?.pct, it.last_5h?.share_pct,
        it.last7dPct, it.last_7d_pct, rec?.last_7d?.pct, it.last_7d?.pct, it.last_7d?.share_pct,
        it.prev5hPct, it.prev_5h_pct, rec?.prev_5h?.pct, it.prev_5h?.pct, it.prev_5h?.share_pct,
        it.prev7dPct, it.prev_7d_pct, rec?.prev_7d?.pct, it.prev_7d?.pct, it.prev_7d?.share_pct,
      ].forEach(push);
    });
    return maxVal <= 50 ? 50 : (maxVal <= 75 ? 75 : 100);
  }

  function mkSvgCaret(is7d) {
    const mk = (t, a) => {
      const el = typeof document.createElementNS === "function" ? document.createElementNS(SVG_NS, t) : document.createElement(t);
      Object.keys(a).forEach((k) => el.setAttribute(k, a[k]));
      return el;
    };
    const svg = mk("svg", { width: "8", height: "6", viewBox: "0 0 8 6", "aria-hidden": "true" });
    svg.appendChild(mk("path", is7d
      ? { d: "M4 0.7L7.3 5.3H0.7L4 0.7Z", fill: "var(--bg-surface)", stroke: "currentColor", "stroke-width": "1.2", "stroke-linejoin": "round" }
      : { d: "M4 5.5L0.5 0.5H7.5L4 5.5Z", fill: "currentColor" }));
    return svg;
  }
  function mkSpan(cls, attrs, text) {
    const el = document.createElement("span");
    if (cls) el.className = cls;
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null) el.setAttribute(k, String(attrs[k])); });
    if (text != null) el.textContent = String(text);
    return el;
  }
  function buildCaliperCellDom(opts = {}) {
    const { sharePct, last5hPct, last7dPct, live5h, live7d, color, scaleMax, extraTip } = opts || {};
    const spanTag = String(opts?.spanTag || V9.getActiveSpanTag?.(V9.state) || "").trim() || "Span";
    const rawScale = Number(scaleMax), sMax = [50, 75, 100].includes(rawScale) ? rawScale : (Number.isFinite(rawScale) && rawScale > 0 && rawScale < 100 ? (rawScale <= 50 ? 50 : rawScale <= 75 ? 75 : 100) : 100);
    const toPos = (pct) => Math.max(0, Math.min(100, (clampPct(fin(pct, 0)) / sMax) * 100)), toCaretPos = (pct) => Math.max(1.5, Math.min(98.5, toPos(pct)));
    const share = clampPct(fin(sharePct, 0)), fillPos = toPos(share), p5 = fin(last5hPct, 0), p7 = fin(last7dPct, 0);
    const show5 = live5h !== false && p5 > 0, show7 = live7d !== false && p7 > 0, parts = [`${spanTag}: ${share.toFixed(1)}%`];
    if (live5h !== false) parts.push(`5h: ${p5.toFixed(1)}%`);
    if (live7d !== false) parts.push(`7d: ${p7.toFixed(1)}%`);
    if (extraTip) parts.push(extraTip);
    const tip = parts.join(" \u00b7 "), wrap = document.createElement("div");
    wrap.className = "v9-spk v9-spk-inline";
    wrap.setAttribute("data-caliper", "1"); wrap.setAttribute("title", tip); wrap.setAttribute("aria-label", tip);
    const track = mkSpan("v9-spk-track", { role: "img", "aria-label": tip });
    const rail = mkSpan(sMax < 100 ? "v9-spk-rail is-scaled" : "v9-spk-rail", sMax < 100 ? { "data-scale-max": sMax } : null);
    const fill = mkSpan("v9-caret-fill v9-spk-fill");
    fill.style.inlineSize = `${fillPos.toFixed(1)}%`; fill.style.backgroundColor = safeCol(color);
    rail.appendChild(fill);
    if (sMax < 100) { rail.appendChild(mkSpan("v9-caliper-midtick", { "aria-hidden": "true" })); rail.appendChild(mkSpan("v9-caliper-endcap", { "aria-hidden": "true" })); }
    const addCaret = (is7d, pctVal) => {
      const cPos = toCaretPos(pctVal), kind = is7d ? "7d" : "5h";
      if (Math.abs(fillPos - cPos) >= 0.8) {
        const lo = Math.min(fillPos, cPos), hi = Math.max(fillPos, cPos), tether = mkSpan(`v9-caliper-tether is-${kind}`, { "aria-hidden": "true" });
        tether.style.insetInlineStart = `${lo.toFixed(1)}%`; tether.style.inlineSize = `${(hi - lo).toFixed(1)}%`; rail.appendChild(tether);
      }
      const lbl = `${kind} share ${pctVal.toFixed(1)}%`, caret = mkSpan(`v9-caliper-${kind}`, { role: "img", "aria-label": lbl, title: lbl });
      caret.style.insetInlineStart = `${cPos.toFixed(1)}%`; caret.appendChild(mkSvgCaret(is7d)); rail.appendChild(caret);
    };
    if (show5) addCaret(false, p5);
    if (show7) addCaret(true, p7);
    track.appendChild(rail); wrap.appendChild(track); wrap.appendChild(mkSpan("v9-spk-val v9-mono-num", null, `${share.toFixed(1)}%`));
    return wrap;
  }

  const exports = {
    TIERS, TIER_META, parseColorRgb, blendTowardSurface, hatchDecalForSurface, hashSeed,
    baseTierWeights, splitValueExact, splitSeriesArrays, buildDemoDifficultyWorkload,
    resolveDiffMap, resolveEntityDiffEntry, extractTierData, tierTotalsFrom, matchTierBins,
    binEntityTiers, sumTierTotals, countActiveDifficultyTiers, resolveSectionHorizonTotals,
    resolveTierWindowShares, computeScaleMax, buildCaliperCellDom,
  };
  V9.WorkloadDiff = exports;
  if (root.V9 && root.V9 !== V9) root.V9.WorkloadDiff = exports;
})(typeof window !== "undefined" ? window : globalThis);
