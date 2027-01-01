/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- MCP Wire Time-Domain Charts, Recency Fade & Drift Trajectory Module */
((root) => {
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const HOUR_MS = 3600 * 1000, DAY_MS = 86400 * 1000, FIVE_H_MS = 5 * HOUR_MS, SEVEN_D_MS = 7 * DAY_MS, MAX_WIRE_BUCKETS = 420;
  const RECENCY_OPACITY = Object.freeze({ "5h": 0.95, "7d": 0.45, older: 0.16 }), RECENCY_TIERS = ["older", "7d", "5h"];
  const RES_ORDER = ["1h", "6h", "12h", "1d", "1w"], LOCAL_NAIVE_RE = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?$/;
  const RES_MS = { "1h": HOUR_MS, "6h": 6 * HOUR_MS, "12h": 12 * HOUR_MS, "1d": DAY_MS, "1w": 7 * DAY_MS };
  const TIME_PRESETS = [["volume", "Volume & Over-Cap Bars"], ["kb_env", "Payload KB vs. 20 KB Cap"], ["ms_env", "Latency P50 / P95"]];
  const LOCAL_IDE_RE = /antigravity|\bide\b|praxis|polyglot|dashboard/i, GEMINI_CAP_RE = /gemini|cloud|mobile|web/i;
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const LOG_KB_FLOOR = 0.1, LOG_MS_FLOOR = 0.2, LOG_MS_DEFAULT_FLOOR = 1, SUB_MS_FLOOR_THRESHOLD = 0.95, LOG_KB_MAX_STEPS = [50, 100, 200, 300, 500, 1000], LOG_KB_TICKS = [0.1, 0.5, 2, 5, 20, 50, 100, 200, 300, 500, 1000], LOG_MS_MAX_STEPS = [10, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000, 1000000], LOG_MS_TICKS = [0.2, 1, 10, 100, 1000, 10000, 100000, 1e6], LOG_MS_TICKS_1MS = [1, 10, 100, 1000, 10000, 100000, 1e6];
  const HS_WIRE_RE = /^(?:\[rpc:)?(?:prompts\/list|resources\/list|tools\/list|initialize|notifications\/|ping(?=$|[\]\s:]))/i;
  const srvRank = (n) => { const s = String(n || "").toLowerCase(); return s === "agy-nexus" ? 0 : (s === "agy-praxis" ? 1 : (s.startsWith("agy-nexus") ? 2 : (s.startsWith("agy-praxis") ? 3 : 4))); };

  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s ?? "").replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const fin = (v, fb = 0) => { const n = Number(v ?? fb); return Number.isFinite(n) ? n : fb; };
  const finOrNull = (v) => { if (v == null || typeof v === "boolean" || (typeof v === "string" && v.trim() === "")) return null; const n = Number(v); return Number.isFinite(n) ? n : null; };
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(fin(n)).toLocaleString("en-US"));
  const fmtMs = (v) => { const n = Math.max(0, fin(v)); return n < 100 ? String(Number(n.toFixed(2))) : String(Math.round(n)); }, fmtMsTick = (v) => { const n = Math.max(0, fin(v)); return n >= 1000 ? `${Number((n / 1000).toFixed(1))}s` : (n <= 0 ? "0" : `${n < 1 ? Number(n.toFixed(2)) : Math.round(n)}ms`); };
  const fmtKbVal = (v) => { const n = Math.max(0, fin(v)); return n >= 100 ? n.toFixed(0) : (n >= 10 ? n.toFixed(1) : n.toFixed(2).replace(/\.00$/, ".0")); };
  const fmtCompact = (n) => { const v = fin(n); return v >= 1000 ? `${(v / 1000).toFixed(1).replace(/\.0$/, "")}k` : String(Math.round(v)); };
  const fmtVol = (kb) => { const v = Math.max(0, fin(kb)); return v >= 1024 ? `${(v / 1024).toFixed(1)} MB` : `${v.toFixed(1)} KB`; };
  const safeCol = (c, fb = "#2563EB") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDark = () => String((typeof document !== "undefined" && (document?.documentElement?.dataset?.theme || document?.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const mapGet = (c, k) => (!c ? undefined : (typeof c.get === "function" ? c.get(k) : c[k]));
  const callKb = (c) => { const r = c?.bytes, b = typeof r === "number" ? r : (typeof r === "string" && r.trim() !== "" ? Number(r) : NaN); if (Number.isFinite(b) && b >= 0) return b / 1024; const n = Number(c?.kb ?? c?.bytes_kb ?? 0); return Number.isFinite(n) ? Math.max(0, n) : 0; };
  const callMs = (c) => { const n = finOrNull(c?.duration_ms ?? c?.ms ?? c?.latency_ms); return n !== null && n >= 0 ? n : 0; };
  const isOver20 = (c, kb = callKb(c)) => kb > 20 || c?.under_20kb_budget === false;
  const isHsCall = (c) => Boolean(c && typeof c === "object" && (c.is_handshake === true || c.isHandshake === true || [c.rpc, c.tool, c.subtool, c.method, c.server].some((v) => { const r = String(v == null ? "" : v).trim(); return r === "-" || HS_WIRE_RE.test(r); }))), isSubMsVal = (v) => { const n = finOrNull(v); return n !== null && n > 0 && n < SUB_MS_FLOOR_THRESHOLD; };
  const isSubMsStat = (x, d = 0) => (x == null ? false : (typeof x !== "object" ? isSubMsVal(x) : (!isHsCall(x) && (finOrNull(x.calls ?? x.count) ?? 1) > 0 && (isSubMsVal(x.p50_ms) || isSubMsVal(x.p50Ms) || isSubMsVal(x.ms) || isSubMsVal(x.rawMs) || isSubMsVal(x.p95_ms) || isSubMsVal(x.p95Ms) || (d === 0 && (isSubMsStat(x.span, 1) || isSubMsStat(x.last_7d, 1) || isSubMsStat(x.last_5h, 1)))))));
  function resolveMsFloor(calls, extraVals) { if (Array.isArray(calls)) for (let i = 0; i < calls.length; i += 1) { const c = calls[i]; if (c && typeof c === "object" && !isHsCall(c) && isSubMsVal(c.duration_ms ?? c.ms ?? c.latency_ms)) return LOG_MS_FLOOR; } if (Array.isArray(extraVals)) for (let i = 0; i < extraVals.length; i += 1) if (isSubMsStat(extraVals[i])) return LOG_MS_FLOOR; return LOG_MS_DEFAULT_FLOOR; }
  const coerceFloor = (msFloor, calls, extraVals) => { const n = finOrNull(msFloor); return n !== null && n > 0 ? Math.max(LOG_MS_FLOOR, n) : resolveMsFloor(calls, extraVals); }, getMsTicks = (floor) => Array.from(new Set(fin(floor, LOG_MS_DEFAULT_FLOOR) < 1 ? LOG_MS_TICKS : LOG_MS_TICKS_1MS)).sort((a, b) => a - b);

  function readTokens(inTok) {
    const d = isDark(), b = inTok || (V9.Charts?.readThemeTokens ? V9.Charts.readThemeTokens() : {});
    const ide = safeCol(b.ide || b.chart1 || readCss("--v9-chart-1", d ? "#60A5FA" : "#2563EB")), gemOk = safeCol(b.gemOk || b.ok || readCss("--status-ok", d ? "#34D399" : "#059669"), "#059669");
    const gemDanger = safeCol(b.gemDanger || b.danger || readCss("--status-danger", d ? "#F87171" : "#B91C1C"), "#B91C1C"), amber = safeCol(b.amber || readCss("--status-warn", d ? "#FBBF24" : "#D97706"), "#D97706");
    const plum = safeCol(b.plum || b.chart3 || readCss("--v9-chart-3", d ? "#A78BFA" : "#7C3AED"), "#7C3AED"), sky = safeCol(b.sky || (d ? "#38BDF8" : "#0284C7"), "#0284C7");
    return {
      text: safeCol(b.text || readCss("--text-primary", d ? "#F1F5F9" : "#0F172A"), "#0F172A"), sub: safeCol(b.sub || readCss("--text-secondary", d ? "#CBD5E1" : "#334155"), "#334155"),
      muted: safeCol(b.muted || readCss("--text-muted", d ? "#94A3B8" : "#475569"), "#475569"), grid: safeCol(b.grid || b.borderSubtle || b.border || readCss("--border-hairline", d ? "#1E293B" : "#E2E8F0"), "#E2E8F0"),
      spine: safeCol(b.spine || b.border || readCss("--border-strong", d ? "#334155" : "#CBD5E1"), "#CBD5E1"), elev: safeCol(b.elev || readCss("--bg-elevated", d ? "#1E293B" : "#F8FAFC"), "#F8FAFC"),
      surface: safeCol(b.surface || readCss("--bg-surface", d ? "#0F172A" : "#FFFFFF"), "#FFFFFF"), ide, gemOk, gemDanger, amber, plum, sky,
      comparePool: Array.isArray(b.comparePool) && b.comparePool.length ? b.comparePool : [ide, gemOk, amber, plum, sky, d ? "#F472B6" : "#BE185D"],
    };
  }
  function classifyTransport(product) {
    if (V9.WireCard?.classifyTransport) return V9.WireCard.classifyTransport(product);
    const s = String(product || "").trim().toLowerCase();
    return (!s || LOCAL_IDE_RE.test(s)) ? "local_ide" : (GEMINI_CAP_RE.test(s) ? "gemini_cap" : "local_ide");
  }
  function parseSubtoolParts(rawTool, rawServer) {
    if (V9.WireCard?.parseSubtoolParts) return V9.WireCard.parseSubtoolParts(rawTool, rawServer);
    const t = String(rawTool || "").trim(), s0 = String(rawServer || "").trim();
    if (t.startsWith("mcp_")) { const rest = t.slice(4), idx = rest.indexOf("_"); if (idx > 0 && idx < rest.length - 1) return { server: s0 || rest.slice(0, idx), subtool: rest.slice(idx + 1) }; }
    return /^(?:praxis|polyglot)_/i.test(t) ? { server: s0 || "agy-praxis", subtool: t } : { server: s0 || "agy-nexus", subtool: t || s0 || "call" };
  }
  function parseTsMs(raw) {
    if (raw == null || raw === "" || typeof raw === "boolean") return 0;
    const s = String(raw).trim();
    if (typeof raw === "number" || /^\d+(?:\.\d+)?$/.test(s)) { const n = Number(raw); return (!Number.isFinite(n) || n <= 0) ? 0 : (n < 1e11 ? Math.round(n * 1000) : Math.round(n)); }
    const m = LOCAL_NAIVE_RE.exec(s);
    if (m) { const t = new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)).getTime(); return Number.isFinite(t) && t > 0 ? t : 0; }
    const parsed = Date.parse(s); return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  }
  function pctLinear(sorted, p) {
    const n = sorted.length; if (!n) return 0; if (n === 1) return sorted[0];
    const idx = (n - 1) * p, lo = Math.floor(idx), hi = Math.ceil(idx);
    return lo === hi ? sorted[lo] : sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
  }
  function resolveBarDensity(seamCol, binCount, maxW = 28) {
    if (V9.UiShared?.resolveBarDensityStyle) return V9.UiShared.resolveBarDensityStyle(seamCol, binCount, maxW);
    const n = Number(binCount || 0);
    return n > 120 ? { borderColor: "transparent", borderWidth: 0, barCategoryGap: "0%", barGap: "0%", borderRadius: 0, barMaxWidth: null }
      : { borderColor: seamCol, borderWidth: 1, barCategoryGap: n <= 36 ? "22%" : (n <= 95 ? "16%" : "12%"), barMaxWidth: maxW > 0 ? maxW : 28, borderRadius: n > 31 ? 0 : [1, 1, 0, 0] };
  }
  function formatBucketTick(tsMs, res) {
    if (!tsMs) return "";
    const d = new Date(tsMs), md = `${MONTHS[d.getMonth()]} ${d.getDate()}`;
    return (res === "1d" || res === "1w") ? md : `${md} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }
  function niceMax(raw) {
    const yRaw = Math.max(1, fin(raw, 1)), base = yRaw / 5, pow = 10 ** Math.floor(Math.log10(base || 1)), f = base / pow;
    const step = (f > 5 ? 10 : (f > 2 ? 5 : (f > 1 ? 2 : 1))) * pow;
    return { max: Number((Math.ceil(yRaw / step - 1e-9) * step).toFixed(6)), step: Number(step.toFixed(6)) };
  }
  const clampLogKb = (kb) => Math.max(LOG_KB_FLOOR, fin(kb, 0));
  function formatLogKbTick(v) {
    const n = fin(v, 0);
    if (n >= 1000) return n % 1000 === 0 ? `${n / 1000}k` : `${(n / 1000).toFixed(1).replace(/\.0$/, "")}k`;
    return n < 1 ? String(Number(n.toFixed(2))) : (Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : String(Number(n.toFixed(1))));
  }
  function buildLogKbAxis(maxKbRaw, tokens, opts) {
    const t = readTokens(tokens), o = opts && typeof opts === "object" ? opts : {}, axisFont = o.axisFont || readCss("--font-mono", "monospace"), target = Math.max(50, fin(maxKbRaw, 0) * 1.15);
    const logMax = target > 1000 ? Math.ceil(target / 500) * 500 : (LOG_KB_MAX_STEPS.find((s) => s >= target) || 1000);
    let ticks = LOG_KB_TICKS.filter((v) => v <= logMax); if (logMax >= 500) ticks = ticks.filter((v) => v !== 300); else if (ticks.includes(300)) ticks = ticks.filter((v) => v !== 200);
    if (logMax >= 2000 && ticks[ticks.length - 1] !== logMax) ticks.push(logMax);
    return {
      type: "log", logBase: 10, min: LOG_KB_FLOOR, max: logMax, name: o.name || "KB (log)", nameGap: o.nameGap ?? 8,
      nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { show: false }, axisTick: { show: false, customValues: ticks },
      axisLabel: { customValues: ticks, hideOverlap: true, color: t.muted, fontSize: sfs(11), fontFamily: axisFont, formatter: formatLogKbTick }, splitLine: { show: true, lineStyle: { color: t.grid, type: "dashed" } },
    };
  }
  function resolveRecencyTier(call, anchorMs) {
    const callTs = parseTsMs(call && (call.ts ?? call.timestamp)), anc = parseTsMs(anchorMs);
    if (callTs <= 0 || anc <= 0) return { tier: "5h", opacity: RECENCY_OPACITY["5h"] };
    const ageMs = Math.max(0, anc - callTs);
    return ageMs <= FIVE_H_MS ? { tier: "5h", opacity: RECENCY_OPACITY["5h"] } : (ageMs <= SEVEN_D_MS ? { tier: "7d", opacity: RECENCY_OPACITY["7d"] } : { tier: "older", opacity: RECENCY_OPACITY.older });
  }
  function computeMedianPoint(calls, msFloor) {
    const list = Array.isArray(calls) ? calls : [], msArr = [], kbArr = [], fl = coerceFloor(msFloor, list);
    for (let i = 0; i < list.length; i += 1) { if (list[i]) { msArr.push(callMs(list[i])); kbArr.push(callKb(list[i])); } }
    if (!msArr.length) return { ms: fl, rawMs: 0, kb: 0, count: 0 };
    msArr.sort((a, b) => a - b); kbArr.sort((a, b) => a - b);
    const rawMs = Math.max(0, pctLinear(msArr, 0.5)); return { ms: Math.max(fl, rawMs), rawMs, kb: pctLinear(kbArr, 0.5), count: msArr.length };
  }
  function extractStopFromStat(raw, label, key, msFloor) {
    if (!raw || typeof raw !== "object") return null;
    const count = finOrNull(raw.calls ?? raw.count); if (count !== null && count <= 0) return null;
    const ms = finOrNull(raw.p50_ms ?? raw.p50Ms ?? raw.ms), kb = finOrNull(raw.p50_kb ?? raw.p50Kb ?? raw.kb), fl = coerceFloor(msFloor, null, [ms]);
    return (ms === null || kb === null) ? null : { key, label, ms: Math.max(fl, ms), rawMs: Math.max(0, ms), kb: Math.max(0, kb), calls: count !== null ? Math.round(count) : 0, merged: [key] };
  }
  function buildToolDriftStops(calls, topMeta, anchorMs, spanLabel, msFloor) {
    const list = Array.isArray(calls) ? calls : [], anc = parseTsMs(anchorMs), fl = coerceFloor(msFloor, list, topMeta ? [topMeta] : null);
    const medAll = list.length ? computeMedianPoint(list, fl) : null;
    const spanStop = extractStopFromStat(topMeta, spanLabel, "span", fl) || (medAll && medAll.count > 0 ? { key: "span", label: spanLabel, ms: medAll.ms, rawMs: medAll.rawMs, kb: medAll.kb, calls: medAll.count, merged: ["span"] } : null);
    if (!spanStop) return [];
    const sliceWithin = (winMs) => (anc > 0 ? list.filter((c) => { const ts = parseTsMs(c?.ts ?? c?.timestamp); return ts > 0 && Math.max(0, anc - ts) <= winMs; }) : []);
    const fromCalls = (arr, k) => { if (!arr.length) return null; const m = computeMedianPoint(arr, fl); return { key: k, label: k, ms: m.ms, rawMs: m.rawMs, kb: m.kb, calls: m.count, merged: [k] }; };
    const out = [];
    [spanStop, extractStopFromStat(topMeta?.last_7d, "7d", "7d", fl) || fromCalls(sliceWithin(SEVEN_D_MS), "7d"), extractStopFromStat(topMeta?.last_5h, "5h", "5h", fl) || fromCalls(sliceWithin(FIVE_H_MS), "5h")].filter(Boolean).forEach((s) => {
      const prev = out[out.length - 1], sameCalls = prev && prev.calls > 0 && s.calls > 0 && prev.calls === s.calls;
      const near = prev && Math.abs(Math.log10(Math.max(fl, s.ms)) - Math.log10(Math.max(fl, prev.ms))) <= 0.015 && Math.abs(s.kb - prev.kb) <= 0.15;
      if (sameCalls && near) { prev.merged.push(s.key); prev.key = s.key; prev.label = prev.merged.includes("span") ? `${spanLabel}\u00b7${s.key === "5h" ? "5h" : "7d"}` : s.label; prev.ms = s.ms; prev.rawMs = s.rawMs; prev.kb = s.kb; prev.calls = s.calls; return; }
      out.push(s);
    });
    return out;
  }

  const collectEntries = (c) => (c instanceof Map ? Array.from(c.entries()) : (c && typeof c === "object" ? Object.entries(c) : [])), hasSubMsInServer = (m, sk) => collectEntries(m).some(([k, v]) => { const sn = /^\d+$/.test(String(k)) ? (sk[Number(k)] || "") : k; return (!sn || !HS_WIRE_RE.test(String(sn))) && isSubMsStat(v); });
  function resolveDriftFloor(isServerMode, list, callsByKey, topByKey, o) {
    const exp = finOrNull(o.xMin ?? o.msFloor); if (exp !== null && exp > 0) return Math.max(LOG_MS_FLOOR, exp);
    if (isServerMode) { const useGlobal = !o.isProjectScoped, tb = o.wire?.time_buckets, sk = Array.isArray(o.serverKeys) ? o.serverKeys : (Array.isArray(tb?.server_keys) ? tb.server_keys : Object.keys(o.wire?.by_server || {})); return ((Array.isArray(o.calls) ? resolveMsFloor(o.calls) < 1 : collectEntries(callsByKey).some(([, a]) => resolveMsFloor(a) < 1)) || (useGlobal && (hasSubMsInServer(o.serverHorizons || tb?.server_horizons, sk) || hasSubMsInServer(topByKey, sk) || hasSubMsInServer(o.wire?.by_server, sk))) || list.some((it) => isSubMsStat(it))) ? LOG_MS_FLOOR : LOG_MS_DEFAULT_FLOOR; }
    for (let i = 0; i < list.length; i += 1) { const it = list[i], isObj = it && typeof it === "object", k = isObj ? (it.key || `${it.server || ""}:${it.subtool || it.tool || ""}`) : String(it || ""); if (resolveMsFloor(mapGet(callsByKey, k), [mapGet(topByKey, k) || (isObj ? it : null)]) < 1) return LOG_MS_FLOOR; }
    return LOG_MS_DEFAULT_FLOOR;
  }
  function resolveServerColor(srvName, calls, meta, t) {
    if (meta?.color && VALID_COL_RE.test(String(meta.color).trim())) return safeCol(meta.color, t.ide);
    if (/nexus/i.test(srvName) || meta?.transport === "gemini_cap") return t.gemOk;
    if (/praxis|polyglot/i.test(srvName) || meta?.transport === "local_ide") return t.ide;
    if (Array.isArray(calls) && calls.length) { let gem = 0; for (let i = 0; i < calls.length; i += 1) if (classifyTransport(calls[i]?.product || calls[i]?.client || "") === "gemini_cap") gem += 1; return gem > calls.length - gem ? t.gemOk : t.ide; }
    return classifyTransport(srvName) === "gemini_cap" ? t.gemOk : t.ide;
  }
  function buildServerDriftEntries(list, callsByKey, topByKey, anchorMs, spanLabel, t, o, msFloor) {
    const tb = o.wire?.time_buckets, srvHorizons = !o.isProjectScoped ? (o.serverHorizons || tb?.server_horizons || null) : null;
    const srvKeys = Array.isArray(o.serverKeys) ? o.serverKeys : (Array.isArray(tb?.server_keys) ? tb.server_keys : Object.keys(o.wire?.by_server || {}));
    const srvCalls = new Map(), canon = new Map(), objMeta = new Map(), seen = new Map(), sfLow = String(o.serverFilter || "").trim().toLowerCase();
    const pushCall = (srv, c) => { const nm = String(srv || "").trim(), k = nm.toLowerCase(); if (!k || !c) return; if (!canon.has(k)) canon.set(k, nm); const arr = srvCalls.get(k); if (arr) arr.push(c); else srvCalls.set(k, [c]); };
    if (Array.isArray(o.calls)) o.calls.forEach((c) => { if (c) pushCall(parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "").server, c); });
    else collectEntries(callsByKey).forEach(([k, arr]) => { const srv = k.split(":")[0]; if (Array.isArray(arr)) arr.forEach((c) => pushCall(srv, c)); });
    const srcNames = list.length ? list.map((it) => { if (it && typeof it === "object") { const nm = String(it.server || it.name || it.key || "").trim().split(":")[0]; if (nm) objMeta.set(nm.toLowerCase(), it); return nm; } return String(it || "").split(":")[0]; })
      : [...srvKeys, ...Object.keys(o.wire?.by_server || {}), ...Array.from(srvCalls.keys()).map((k) => canon.get(k) || k), ...collectEntries(topByKey).map(([k]) => k.split(":")[0])];
    srcNames.forEach((s) => { const nm = String(s || "").trim(), lk = nm.toLowerCase(); if (nm && (!sfLow || lk === sfLow) && !seen.has(lk)) seen.set(lk, canon.get(lk) || nm); });
    return Array.from(seen.values()).sort((a, b) => (srvRank(a) - srvRank(b)) || a.localeCompare(b)).map((srv) => {
      const lk = srv.toLowerCase(), idx = srvKeys.findIndex((k) => String(k || "").toLowerCase() === lk);
      const rawMeta = mapGet(srvHorizons, srv) || (idx >= 0 ? mapGet(srvHorizons, String(idx)) : null) || mapGet(topByKey, srv) || objMeta.get(lk) || null;
      const meta = rawMeta && typeof rawMeta === "object" && rawMeta.span && rawMeta.p50_ms == null ? { ...rawMeta, ...rawMeta.span } : rawMeta;
      const calls = srvCalls.get(lk) || [], stops = buildToolDriftStops(calls, meta, anchorMs, spanLabel, msFloor);
      if (!stops.length) return null;
      return { key: srv, server: srv, subtool: srv, color: resolveServerColor(srv, calls, mapGet(o.wire?.by_server, srv) || meta, t), stops, calls: Math.max(calls.length, stops[0].calls || 0), hasRecent: stops.some((s) => s.merged?.includes("5h") || s.merged?.includes("7d") || s.key === "5h" || s.key === "7d"), isServer: true };
    }).filter(Boolean);
  }
  function buildDriftTooltip(d) {
    if (!d) return "";
    const stops = Array.isArray(d.stops) ? d.stops : [], hLbl = d.horizonLabel === "M" ? "Period" : (d.horizonLabel || (d.isServer ? "Period" : "M"));
    const header = d.isServer ? `<strong>${esc(d.server || d.tool)}</strong> &middot; ${esc(hLbl)} &middot; ${fmtNum(d.calls)} calls &middot; P50 ${fmtMs(d.p50Ms)} ms &middot; P50 ${fmtKbVal(d.p50Kb)} KB` : `<strong>${esc(d.horizonLabel || "M")} &middot; ${esc(d.tool || "tool")}</strong>${d.server ? ` (${esc(d.server)})` : ""}`;
    if (!stops.length) return d.isServer ? header : `${header}<br>${fmtNum(d.calls)} calls<br>P50 ${fmtMs(d.p50Ms)} ms &middot; ${fmtKbVal(d.p50Kb)} KB`;
    return `${header}<br>${stops.map((s) => `${esc(s.merged?.length > 1 ? s.label : (s.key === "span" ? "Period" : s.key))}: ${fmtMs(s.rawMs ?? s.ms)} ms &middot; ${fmtKbVal(s.kb)} KB (${fmtNum(s.calls)} calls)`).join("<br>")}${d.clamped ? "<br><em>Clamped to chart edge</em>" : ""}`;
  }
  function buildDriftTrajectorySeries(toolsOrKeys, callsByKey, topSubtoolsByKey, anchorMs, tokens, opts) {
    const o = opts && typeof opts === "object" ? opts : {}; if (o.showTrails === false) return [];
    const t = readTokens(tokens), list = Array.isArray(toolsOrKeys) ? toolsOrKeys : [], isServerMode = o.mode === "server" || o.serverMode === true, resting = isServerMode ? o.resting !== false : Boolean(o.resting);
    const spanLabel = String(o.spanLabel || "M").trim() || "M", zBase = fin(o.zBase, 5), useLogKb = o.useLogKb !== false, yMin = finOrNull(o.yMin), yMax = finOrNull(o.yMax), xMin = resolveDriftFloor(isServerMode, list, callsByKey, topSubtoolsByKey, o);
    const clampY = (raw) => { const base = useLogKb ? clampLogKb(raw) : raw, lo = useLogKb ? Math.max(LOG_KB_FLOOR, yMin ?? LOG_KB_FLOOR) : yMin, v = lo !== null && base < lo ? lo : (yMax !== null && base > yMax ? yMax : base); return { v, c: v !== raw }; };
    const chosen = isServerMode ? buildServerDriftEntries(list, callsByKey, topSubtoolsByKey, anchorMs, spanLabel, t, o, xMin) : (() => {
      const cands = list.map((item, idx) => {
        const isObj = item && typeof item === "object", rawKey = isObj ? (item.key || `${item.server || ""}:${item.subtool || item.tool || ""}`) : String(item || ""), ci = rawKey.indexOf(":");
        const server = isObj ? String(item.server || "") : (ci > 0 ? rawKey.slice(0, ci) : ""), subtool = isObj ? String(item.subtool || item.tool || rawKey) : (ci > 0 ? rawKey.slice(ci + 1) : rawKey);
        const calls = Array.isArray(mapGet(callsByKey, rawKey)) ? mapGet(callsByKey, rawKey) : [], stops = buildToolDriftStops(calls, mapGet(topSubtoolsByKey, rawKey) || (isObj ? item : null), anchorMs, spanLabel, xMin);
        if (!stops.length) return null;
        return { key: rawKey, server, subtool, color: safeCol(mapGet(o.colorByKey, rawKey) || mapGet(o.colorMap, rawKey) || (isObj && item.color) || t.comparePool[idx % t.comparePool.length], t.ide), stops, calls: Math.max(calls.length, stops[0].calls || 0), hasRecent: stops.some((s) => s.merged?.includes("5h") || s.merged?.includes("7d") || s.key === "5h" || s.key === "7d"), isServer: false };
      }).filter(Boolean);
      return resting ? cands.sort((a, b) => (Number(b.hasRecent) - Number(a.hasRecent)) || (b.calls - a.calls)).slice(0, Math.max(1, Math.round(fin(o.maxResting, 5)))) : cands;
    })();
    if (!chosen.length) return [];
    const linesData = [], ringData = [];
    chosen.forEach((entry) => {
      const plotted = entry.stops.map((s) => { const px = Math.max(xMin, s.ms), cy = clampY(s.kb); return { ...s, px, py: cy.v, clamped: cy.c || px !== s.ms }; });
      for (let i = 0; i < plotted.length - 1; i += 1) {
        const a = plotted[i], b = plotted[i + 1], yDiff = useLogKb ? Math.abs(Math.log10(Math.max(LOG_KB_FLOOR, a.py)) - Math.log10(Math.max(LOG_KB_FLOOR, b.py))) : Math.abs(a.py - b.py);
        if (Math.abs(Math.log10(a.px) - Math.log10(b.px)) < 0.004 && yDiff < (useLogKb ? 0.004 : 0.05)) continue;
        linesData.push({ coords: [[a.px, a.py], [b.px, b.py]], lineStyle: { color: entry.color, type: "dashed", width: resting ? 1.4 : 1.6, opacity: resting ? 0.58 : 0.78 } });
      }
      plotted.forEach((p) => {
        const isSpan = p.key === "span" || (p.merged?.length === 1 && p.merged[0] === "span"), is5h = p.key === "5h";
        ringData.push({
          value: [p.px, p.py, p.rawMs ?? p.ms, p.kb], isMedian: true, isDriftStop: true, isServer: entry.isServer, horizon: p.key, horizonLabel: p.label,
          key: entry.key, tool: entry.subtool, server: entry.server, calls: p.calls, p50Ms: p.rawMs ?? p.ms, p50Kb: p.kb, clamped: p.clamped, stops: entry.stops,
          symbolSize: p.label.length > 2 ? 25 : (is5h ? (resting ? 20 : 22) : (resting ? 18 : 20)),
          itemStyle: { color: t.surface, opacity: is5h ? 1 : (p.key === "7d" ? (resting ? 0.86 : 0.94) : (resting ? 0.72 : 0.85)), borderColor: entry.color, borderWidth: is5h ? (resting ? 2.2 : 2.5) : (p.key === "7d" ? 1.7 : 1.5), borderType: isSpan ? "dashed" : "solid" },
          label: { show: true, formatter: p.label, color: entry.color, fontWeight: 700, fontSize: p.label.length > 2 ? 9 : 10, position: "inside" },
        });
      });
    });
    const out = [];
    if (linesData.length) out.push({ name: "Drift Trails", type: "lines", coordinateSystem: "cartesian2d", polyline: false, silent: true, animation: false, symbol: ["none", "arrow"], symbolSize: [0, 7], tooltip: { show: false }, z: zBase, data: linesData });
    if (ringData.length) out.push({ name: "Median Trajectory", type: "scatter", symbol: "circle", animation: false, z: zBase + 1, tooltip: { trigger: "item", confine: true, formatter: (p) => buildDriftTooltip(p?.data) }, data: ringData });
    return out;
  }

  const emptyBucket = (ts, label) => ({ ts, label, ide: 0, gemOk: 0, gemOver: 0, calls: 0, p50Kb: null, p95Kb: null, maxKb: null, p50Ms: null, p95Ms: null, maxMs: null, ideP50Kb: null, ideP95Kb: null, ideP50Ms: null, ideP95Ms: null, gemP50Kb: null, gemP95Kb: null, gemP50Ms: null, gemP95Ms: null });
  const nz = (has, v) => (has ? finOrNull(v) : null);
  function normalizeBucket(b, res) {
    if (!b || typeof b !== "object") return null;
    const ts = parseTsMs(b.ts ?? b.bucket_ts ?? b.start_ts ?? b.t ?? b.date ?? b.bucket), label = String(b.label || formatBucketTick(ts, res) || b.date || b.bucket || "").trim();
    const gemOver = Math.max(0, Math.round(fin(b.gem_over ?? b.gemini_over ?? b.gem_over_20kb ?? b.gemini_over_20kb)));
    const gemRaw = b.gem_ok ?? b.gemini_ok ?? b.gem_under ?? b.gem_under_20kb ?? b.gemini_under_20kb;
    const gemOk = gemRaw != null ? Math.max(0, Math.round(fin(gemRaw))) : Math.max(0, Math.round(fin(b.gem ?? b.gem_calls ?? b.gemini_calls)) - gemOver);
    const ide = Math.max(0, Math.round(fin(b.ide ?? b.ide_calls ?? b.local_ide ?? b.local_ide_calls))), gem = gemOk + gemOver, calls = Math.max(ide + gem, Math.round(fin(b.calls ?? b.total)));
    return { ts, label, ide, gemOk, gemOver, calls, p50Kb: nz(calls > 0, b.p50_kb ?? b.p50Kb), p95Kb: nz(calls > 0, b.p95_kb ?? b.p95Kb), maxKb: nz(calls > 0, b.max_kb ?? b.maxKb), p50Ms: nz(calls > 0, b.p50_ms ?? b.p50Ms), p95Ms: nz(calls > 0, b.p95_ms ?? b.p95Ms), maxMs: nz(calls > 0, b.max_ms ?? b.maxMs), ideP50Kb: nz(ide > 0, b.ide_p50_kb), ideP95Kb: nz(ide > 0, b.ide_p95_kb), ideP50Ms: nz(ide > 0, b.ide_p50_ms), ideP95Ms: nz(ide > 0, b.ide_p95_ms), gemP50Kb: nz(gem > 0, b.gem_p50_kb), gemP95Kb: nz(gem > 0, b.gem_p95_kb), gemP50Ms: nz(gem > 0, b.gem_p50_ms), gemP95Ms: nz(gem > 0, b.gem_p95_ms) };
  }
  function expandColumnarRes(col, res) {
    if (Array.isArray(col)) return col.map((b) => normalizeBucket(b, res)).filter(Boolean);
    if (!col || typeof col !== "object" || !Array.isArray(col.dates) || !col.dates.length) return [];
    const out = [];
    for (let i = 0; i < col.dates.length; i += 1) {
      const dStr = String(col.dates[i] ?? ""), ts = parseTsMs(dStr), ide = Math.max(0, Math.round(fin(col.ide_calls?.[i]))), gemOk = Math.max(0, Math.round(fin(col.gem_ok_calls?.[i]))), gemOver = Math.max(0, Math.round(fin(col.gem_over_calls?.[i]))), gem = gemOk + gemOver, calls = ide + gem;
      out.push({ ts, label: formatBucketTick(ts, res) || dStr, ide, gemOk, gemOver, calls, p50Kb: nz(calls > 0, col.p50_kb?.[i]), p95Kb: nz(calls > 0, col.p95_kb?.[i]), maxKb: null, p50Ms: nz(calls > 0, col.p50_ms?.[i]), p95Ms: nz(calls > 0, col.p95_ms?.[i]), maxMs: null, ideP50Kb: nz(ide > 0, col.ide_p50_kb?.[i]), ideP95Kb: nz(ide > 0, col.ide_p95_kb?.[i]), ideP50Ms: nz(ide > 0, col.ide_p50_ms?.[i]), ideP95Ms: nz(ide > 0, col.ide_p95_ms?.[i]), gemP50Kb: nz(gem > 0, col.gem_p50_kb?.[i]), gemP95Kb: nz(gem > 0, col.gem_p95_kb?.[i]), gemP50Ms: nz(gem > 0, col.gem_p50_ms?.[i]), gemP95Ms: nz(gem > 0, col.gem_p95_ms?.[i]) });
    }
    return out;
  }
  function expandSparseSlice(rows, dates, res) {
    if (!Array.isArray(rows)) return [];
    const dArr = Array.isArray(dates) ? dates : [];
    if (!dArr.length || (rows.length && rows.every((r) => !Array.isArray(r)))) return rows.map((r) => normalizeBucket(r, res)).filter(Boolean);
    const out = dArr.map((dStr) => { const s = String(dStr ?? ""), ts = parseTsMs(s); return emptyBucket(ts, formatBucketTick(ts, res) || s); }), byLbl = new Map(out.map((b, i) => [b.label, i]));
    for (let i = 0; i < rows.length; i += 1) {
      const row = rows[i];
      if (!Array.isArray(row)) { const nb = normalizeBucket(row, res), j = nb ? byLbl.get(nb.label) : undefined; if (j !== undefined) out[j] = nb; continue; }
      const b = row[0] == null || row[0] === "" || typeof row[0] === "boolean" ? -1 : Number(row[0]);
      if (!Number.isInteger(b) || b < 0 || b >= dArr.length) continue;
      const ide = Math.max(0, Math.round(fin(row[1]))), gemOk = Math.max(0, Math.round(fin(row[2]))), gemOver = Math.max(0, Math.round(fin(row[3]))), gem = gemOk + gemOver, calls = ide + gem, sp = row.length >= 16;
      out[b] = { ...out[b], ide, gemOk, gemOver, calls, p50Ms: nz(calls > 0, row[4]), p95Ms: nz(calls > 0, row[5]), p50Kb: nz(calls > 0, row[6]), p95Kb: nz(calls > 0, row[7]), ideP50Ms: nz(sp && ide > 0, row[8]), ideP95Ms: nz(sp && ide > 0, row[9]), gemP50Ms: nz(sp && gem > 0, row[10]), gemP95Ms: nz(sp && gem > 0, row[11]), ideP50Kb: nz(sp && ide > 0, row[12]), ideP95Kb: nz(sp && ide > 0, row[13]), gemP50Kb: nz(sp && gem > 0, row[14]), gemP95Kb: nz(sp && gem > 0, row[15]) };
    }
    return out;
  }
  function pickClientRes(calls, preferredRes) {
    let minTs = Infinity, maxTs = 0;
    for (let i = 0; i < (calls || []).length; i += 1) { const ts = parseTsMs(calls[i]?.ts ?? calls[i]?.timestamp); if (ts > 0) { if (ts < minTs) minTs = ts; if (ts > maxTs) maxTs = ts; } }
    const span = maxTs > minTs && minTs < Infinity ? maxTs - minTs : 0, si = preferredRes && RES_ORDER.includes(preferredRes) ? RES_ORDER.indexOf(preferredRes) : 0;
    const fit = RES_ORDER.filter((r) => span / RES_MS[r] + 1 <= MAX_WIRE_BUCKETS);
    return { res: RES_ORDER.slice(si).find((r) => span / RES_MS[r] + 1 <= MAX_WIRE_BUCKETS) || "1w", avail: fit.length ? fit : ["1w"] };
  }
  function floorLocalBucketTs(tsMs, res) {
    const d = new Date(tsMs);
    if (res === "1w") { d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d.getTime(); }
    if (res === "1d") { d.setHours(0, 0, 0, 0); return d.getTime(); }
    const sh = Math.max(1, Math.round((RES_MS[res] || HOUR_MS) / HOUR_MS));
    d.setHours(Math.floor(d.getHours() / sh) * sh, 0, 0, 0); return d.getTime();
  }
  function bucketCallsClient(calls, res, anchorMs) {
    const map = new Map(), list = Array.isArray(calls) ? calls : [], fallbackTs = parseTsMs(anchorMs) || Date.now();
    for (let i = 0; i < list.length; i += 1) {
      const c = list[i]; if (!c) continue;
      const bTs = floorLocalBucketTs(parseTsMs(c.ts ?? c.timestamp) || fallbackTs, res);
      const g = map.get(bTs) || { ts: bTs, ide: 0, gemOk: 0, gemOver: 0, kb: [], ms: [], ikb: [], ims: [], gkb: [], gms: [] };
      const kb = callKb(c), ms = callMs(c), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap";
      g.kb.push(kb); g.ms.push(ms);
      if (isGem) { if (isOver20(c, kb)) g.gemOver += 1; else g.gemOk += 1; g.gkb.push(kb); g.gms.push(ms); } else { g.ide += 1; g.ikb.push(kb); g.ims.push(ms); }
      map.set(bTs, g);
    }
    let groups = Array.from(map.values()).sort((a, b) => a.ts - b.ts);
    if (groups.length > MAX_WIRE_BUCKETS) {
      const stride = Math.ceil(groups.length / MAX_WIRE_BUCKETS), merged = [], ks = ["kb", "ms", "ikb", "ims", "gkb", "gms"];
      for (let i = 0; i < groups.length; i += stride) {
        const sl = groups.slice(i, i + stride), m = { ts: sl[0].ts, ide: 0, gemOk: 0, gemOver: 0, kb: [], ms: [], ikb: [], ims: [], gkb: [], gms: [] };
        sl.forEach((g) => { m.ide += g.ide; m.gemOk += g.gemOk; m.gemOver += g.gemOver; ks.forEach((k) => { m[k] = m[k].concat(g[k]); }); });
        merged.push(m);
      }
      groups = merged;
    }
    const q = (arr, p) => { if (!arr.length) return null; arr.sort((a, b) => a - b); return pctLinear(arr, p); };
    return groups.map((g) => ({ ts: g.ts, label: formatBucketTick(g.ts, res), ide: g.ide, gemOk: g.gemOk, gemOver: g.gemOver, calls: g.ide + g.gemOk + g.gemOver, p50Kb: q(g.kb, 0.5), p95Kb: q(g.kb, 0.95), maxKb: g.kb[g.kb.length - 1] ?? null, p50Ms: q(g.ms, 0.5), p95Ms: q(g.ms, 0.95), maxMs: g.ms[g.ms.length - 1] ?? null, ideP50Kb: q(g.ikb, 0.5), ideP95Kb: q(g.ikb, 0.95), ideP50Ms: q(g.ims, 0.5), ideP95Ms: q(g.ims, 0.95), gemP50Kb: q(g.gkb, 0.5), gemP95Kb: q(g.gkb, 0.95), gemP50Ms: q(g.gms, 0.5), gemP95Ms: q(g.gms, 0.95) }));
  }
  function resolveIndexSlice(bucketMap, res, names, target) {
    const byR = bucketMap && bucketMap[res];
    if (!byR || typeof byR !== "object") return null;
    if (Array.isArray(byR[target])) return byR[target];
    const tLow = String(target || "").toLowerCase(), idx = (names || []).findIndex((n) => String(n || "").toLowerCase() === tLow);
    if (idx >= 0 && Array.isArray(byR[String(idx)])) return byR[String(idx)];
    const hit = Object.keys(byR).find((k) => k.toLowerCase() === tLow);
    return hit && Array.isArray(byR[hit]) ? byR[hit] : null;
  }
  const pickEnv = (b, trF, unit) => {
    const k = unit === "kb", all = { p50: k ? b.p50Kb : b.p50Ms, p95: k ? b.p95Kb : b.p95Ms };
    if (trF === "local_ide") return { p50: (k ? b.ideP50Kb : b.ideP50Ms) ?? (b.gemOk + b.gemOver === 0 ? all.p50 : null), p95: (k ? b.ideP95Kb : b.ideP95Ms) ?? (b.gemOk + b.gemOver === 0 ? all.p95 : null) };
    if (trF === "gemini_cap") return { p50: (k ? b.gemP50Kb : b.gemP50Ms) ?? (b.ide === 0 ? all.p50 : null), p95: (k ? b.gemP95Kb : b.gemP95Ms) ?? (b.ide === 0 ? all.p95 : null) };
    return all;
  };
  function deriveServerTransport(wire, serverFilter, rawCalls) {
    const srv = String(serverFilter || "").trim(), lk = srv.toLowerCase(); if (!lk) return "all";
    const bySrv = wire?.by_server && typeof wire.by_server === "object" ? wire.by_server : null;
    const hit = bySrv ? bySrv[Object.keys(bySrv).find((k) => k.toLowerCase() === lk)] : null;
    if (hit?.transport === "mixed") return "all";
    if (hit?.transport === "gemini_cap" || hit?.transport === "local_ide") return hit.transport;
    if (hit) { const g = fin(hit.gem_calls ?? hit.gemini_calls), i = fin(hit.ide_calls ?? hit.local_ide_calls); if (g > 0 && i > 0) return "all"; if (g > 0 && !i) return "gemini_cap"; if (i > 0 && !g) return "local_ide"; }
    let gem = 0, ide = 0;
    for (let i = 0; i < (rawCalls || []).length; i += 1) { const c = rawCalls[i]; if (c && parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "").server.toLowerCase() === lk) { if (classifyTransport(c.product || c.client || "") === "gemini_cap") gem += 1; else ide += 1; } }
    if (gem > 0 && ide > 0) return "all";
    if (gem > 0 && !ide) return "gemini_cap"; if (ide > 0 && !gem) return "local_ide";
    return /nexus/i.test(srv) || GEMINI_CAP_RE.test(srv) ? "gemini_cap" : (/praxis|polyglot/i.test(srv) || LOCAL_IDE_RE.test(srv) ? "local_ide" : "all");
  }
  function resolveTimeBucketsContext(wire, st) {
    const tb = wire?.time_buckets && typeof wire.time_buckets === "object" ? wire.time_buckets : null, byRes = tb?.by_res && typeof tb.by_res === "object" ? tb.by_res : null;
    const rawRes = (Array.isArray(tb?.available_res) && tb.available_res.length) ? tb.available_res : ((Array.isArray(tb?.resolutions) && tb.resolutions.length) ? tb.resolutions : (byRes ? Object.keys(byRes) : RES_ORDER));
    let availableRes = RES_ORDER.filter((r) => rawRes.includes(r)).concat(rawRes.filter((r) => !RES_ORDER.includes(r))), res = st.timeRes && (!byRes || byRes[st.timeRes]) ? st.timeRes : (tb?.base_res && (!byRes || byRes[tb.base_res]) ? tb.base_res : availableRes[0] || "1h");
    const rawCalls = Array.isArray(wire?.window_calls) && wire.window_calls.length ? wire.window_calls : (Array.isArray(wire?.recent_calls) && wire.recent_calls.length ? wire.recent_calls : (Array.isArray(wire?.calls) ? wire.calls : []));
    const anchorMs = parseTsMs(wire?.window_anchor_ts) || parseTsMs(wire?.anchor_ts) || parseTsMs(tb?.anchor_ts) || rawCalls.reduce((mx, c) => Math.max(mx, parseTsMs(c?.ts ?? c?.timestamp)), 0) || Date.now(), srvLow = st.serverFilter.toLowerCase();
    const filteredCalls = rawCalls.filter((c) => {
      if (!c) return false;
      const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "");
      return (!srvLow || p.server.toLowerCase() === srvLow) && (st.transportFilter === "all" || classifyTransport(c.product || c.client || "") === st.transportFilter) && (!st.selectedKeys.length || st.selectedKeys.includes(`${p.server}:${p.subtool}`));
    });
    const toolNames = Array.isArray(tb?.subtool_keys) ? tb.subtool_keys : (Array.isArray(wire?.top_subtools) ? wire.top_subtools.map((r) => { const p = parseSubtoolParts(r?.subtool || r?.tool || "", r?.server || ""); return `${p.server}:${p.subtool}`; }) : []), srvNames = Array.isArray(tb?.server_keys) ? tb.server_keys : Object.keys(wire?.by_server || {});
    const colRaw = byRes ? byRes[res] : null, colDates = colRaw && !Array.isArray(colRaw) && Array.isArray(colRaw.dates) ? colRaw.dates : [], baseBuckets = colRaw ? expandColumnarRes(colRaw, res) : [];
    let buckets = null;
    if (baseBuckets.length) {
      if (st.selectedKeys.length === 1) {
        const sl = resolveIndexSlice(tb?.by_subtool_res, res, toolNames, st.selectedKeys[0]); buckets = sl ? expandSparseSlice(sl, colDates, res) : null;
        if (buckets && st.transportFilter !== "all" && filteredCalls.length && buckets.some((b) => b.calls > 0 && b.ideP50Ms === null && b.gemP50Ms === null)) buckets = null;
      } else if (!st.selectedKeys.length && st.serverFilter) { const sl = resolveIndexSlice(tb?.by_server_res, res, srvNames, st.serverFilter); buckets = sl ? expandSparseSlice(sl, colDates, res) : null; }
      else if (!st.selectedKeys.length) buckets = baseBuckets;
    } else if (!byRes || !Object.keys(byRes).length) { const picked = pickClientRes(filteredCalls, st.timeRes); res = picked.res; availableRes = picked.avail; }
    return { tb, res, availableRes, anchorMs, rawCalls, filteredCalls, buckets: buckets || bucketCallsClient(filteredCalls, res, anchorMs), baseBuckets, colDates, toolNames };
  }
  function buildVolumeOption(ctx, st, t, cardW) {
    const narrow = Number(cardW || 600) < 480, axisFont = readCss("--font-mono", "monospace"), multi = st.selectedKeys.length >= 2;
    const useLabels = (multi && ctx.baseBuckets.length ? ctx.baseBuckets : ctx.buckets).map((b) => b.label), barSty = resolveBarDensity(t.surface, useLabels.length, 28);
    const barCommon = { type: "bar", stack: "wire", barCategoryGap: barSty.barCategoryGap, barGap: barSty.barGap || "0%", barMaxWidth: barSty.barMaxWidth || undefined, itemStyle: { borderColor: barSty.borderColor, borderWidth: barSty.borderWidth } }, series = [];
    if (multi) {
      const valOf = (b) => (st.transportFilter === "local_ide" ? b.ide : (st.transportFilter === "gemini_cap" ? b.gemOk + b.gemOver : b.calls));
      st.selectedKeys.forEach((key, idx) => {
        const rawSlice = resolveIndexSlice(ctx.tb?.by_subtool_res, ctx.res, ctx.toolNames, key);
        const toolB = rawSlice ? expandSparseSlice(rawSlice, ctx.colDates, ctx.res)
          : bucketCallsClient(ctx.rawCalls.filter((c) => { const p = parseSubtoolParts(c?.tool || c?.rpc || "", c?.server || c?.mcp_server || ""); return `${p.server}:${p.subtool}` === key && (st.transportFilter === "all" || classifyTransport(c?.product || c?.client || "") === st.transportFilter); }), ctx.res, ctx.anchorMs);
        const aligned = ctx.baseBuckets.length > 0 && toolB.length === useLabels.length && toolB[0]?.ts === ctx.baseBuckets[0]?.ts, srcB = ctx.baseBuckets.length ? ctx.baseBuckets : ctx.buckets, byTs = aligned ? null : new Map(toolB.map((b) => [b.ts, valOf(b)]));
        const col = safeCol(mapGet(st.colorByKey, key) || t.comparePool[idx % t.comparePool.length], t.ide);
        series.push({ ...barCommon, name: key.includes(":") ? key.slice(key.indexOf(":") + 1) : key, itemStyle: { ...barCommon.itemStyle, color: col }, data: aligned ? toolB.map(valOf) : srcB.map((b) => byTs.get(b.ts) || 0) });
      });
    } else {
      if (st.transportFilter !== "gemini_cap") series.push({ ...barCommon, name: "Local IDE", itemStyle: { ...barCommon.itemStyle, color: t.ide }, data: ctx.buckets.map((b) => b.ide) });
      if (st.transportFilter !== "local_ide") { series.push({ ...barCommon, name: "Gemini \u226420 KB", itemStyle: { ...barCommon.itemStyle, color: t.gemOk }, data: ctx.buckets.map((b) => b.gemOk) }); series.push({ ...barCommon, name: "Gemini >20 KB", itemStyle: { ...barCommon.itemStyle, color: t.gemDanger, borderRadius: barSty.borderRadius }, data: ctx.buckets.map((b) => b.gemOver) }); }
    }
    const yAxes = [{ type: "value", name: "calls", nameGap: 10, min: 0, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, formatter: (v) => fmtCompact(v) }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } }];
    if (st.timeOverlay !== "off" && !multi) {
      const unit = st.timeOverlay === "p95_ms" ? "ms" : "kb", ovCol = unit === "ms" ? t.amber : t.sub, nm = unit === "ms" ? "P95 ms" : "P95 KB";
      yAxes.push({ type: "value", name: nm, nameGap: 10, min: 0, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, splitLine: { show: false } });
      series.push({ name: nm, type: "line", yAxisIndex: 1, smooth: 0.25, showSymbol: false, z: 6, lineStyle: { color: ovCol, width: 1.6, type: "dashed" }, itemStyle: { color: ovCol }, data: ctx.buckets.map((b) => pickEnv(b, st.transportFilter, unit).p95) });
    }
    return {
      animation: false, independentXSpan: true, backgroundColor: "transparent",
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: sfs(12) }, formatter: (ps) => { const arr = Array.isArray(ps) ? ps : [ps]; if (!arr.length) return ""; return `<strong>${esc(arr[0].axisValueLabel || "")}</strong><br>${arr.map((p) => { const v = finOrNull(p.value); return `${esc(p.seriesName)}: <strong>${v === null ? "\u2014" : (p.seriesName.startsWith("P95") ? (p.seriesName.endsWith("ms") ? `${fmtMs(v)} ms` : `${fmtKbVal(v)} KB`) : fmtNum(v))}</strong>`; }).join("<br>")}`; } },
      grid: { left: narrow ? 44 : 50, right: yAxes.length > 1 ? (narrow ? 46 : 52) : 18, top: 28, bottom: 38, containLabel: true },
      xAxis: { type: "category", data: useLabels, axisLine: { lineStyle: { color: t.spine } }, axisLabel: { color: t.muted, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont, hideOverlap: true }, splitLine: { show: false } },
      yAxis: yAxes, series,
    };
  }
  function buildEnvelopeOption(ctx, st, t, cardW, unit, msFloor) {
    const isKb = unit === "kb", narrow = Number(cardW || 600) < 480, axisFont = readCss("--font-mono", "monospace");
    const useTimeAxis = ctx.buckets.every((b) => b.ts > 0), p50Pts = [], p95Pts = [], p50Vals = []; let maxVal = 0;
    ctx.buckets.forEach((b) => {
      const e = pickEnv(b, st.transportFilter, unit), x = useTimeAxis ? b.ts : b.label;
      if (e.p50 !== null) { p50Pts.push([x, e.p50]); p50Vals.push(e.p50); maxVal = Math.max(maxVal, e.p50); }
      if (e.p95 !== null) { p95Pts.push([x, e.p95]); maxVal = Math.max(maxVal, e.p95); }
    });
    const ideBy = { older: [], "7d": [], "5h": [] }, gemBy = { older: [], "7d": [], "5h": [] }, overDots = [];
    if (st.showCalls && useTimeAxis) ctx.filteredCalls.forEach((c) => {
      const ts = parseTsMs(c.ts ?? c.timestamp); if (!ts) return;
      const val = isKb ? callKb(c) : callMs(c), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap", ovr = isGem && isOver20(c, callKb(c)), rec = resolveRecencyTier(c, ctx.anchorMs);
      maxVal = Math.max(maxVal, val);
      const pt = { value: [ts, val], rawVal: val, tool: c.tool || c.rpc || "rpc", tier: rec.tier, overCap: ovr, itemStyle: { opacity: rec.opacity } };
      if (isGem) { if (ovr) overDots.push(pt); else gemBy[rec.tier].push(pt); } else ideBy[rec.tier].push(pt);
    });
    p50Vals.sort((a, b) => a - b);
    const msFl = isKb ? LOG_MS_DEFAULT_FLOOR : coerceFloor(msFloor, ctx.filteredCalls, p50Vals.concat(p95Pts.map((p) => p[1])));
    const useLogMs = !isKb && maxVal > 50 && maxVal / Math.max(p50Vals.length ? pctLinear(p50Vals, 0.5) : msFl, msFl) > 12;
    const axLbl = { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, nt = { color: t.muted, fontSize: sfs(11), fontFamily: axisFont };
    const yAxis = isKb ? buildLogKbAxis(maxVal, t, { axisFont })
      : (useLogMs ? (() => { const mt = Math.max(10, maxVal * 1.15), mx = mt > 1e6 ? Math.ceil(mt / 1e6) * 1e6 : (LOG_MS_MAX_STEPS.find((s) => s >= mt) || 1e6), tk = getMsTicks(msFl).filter((v) => v >= msFl && v <= mx); return { type: "log", logBase: 10, name: "ms", nameGap: 10, min: msFl, max: mx, nameTextStyle: nt, axisLine: { show: false }, axisTick: { show: false, customValues: tk }, axisLabel: { ...axLbl, hideOverlap: true, customValues: tk, formatter: fmtMsTick }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } }; })()
        : { type: "value", name: "ms", nameGap: 10, min: 0, max: niceMax(maxVal * 1.15).max, nameTextStyle: nt, axisLine: { show: false }, axisLabel: axLbl, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } });
    const normY = (v) => (isKb ? clampLogKb(v) : (useLogMs ? Math.max(msFl, fin(v, 0)) : v));
    const normPts = (arr) => arr.map((p) => (Array.isArray(p) ? { value: [p[0], normY(p[1])], rawVal: p[1] } : { ...p, rawVal: p.rawVal ?? p.value[1], value: [p.value[0], normY(p.value[1])] }));
    const series = [], dotSz = ctx.filteredCalls.length > 1500 ? 3.5 : (ctx.filteredCalls.length > 400 ? 4.5 : 6.5);
    const pushTiered = (byTier, name, color, z) => RECENCY_TIERS.forEach((tier, i) => { const arr = byTier[tier]; if (arr.length) series.push({ name, type: "scatter", symbolSize: dotSz, large: true, largeThreshold: 200, itemStyle: { color, opacity: RECENCY_OPACITY[tier] }, z: z + i * 0.1, data: normPts(arr) }); });
    pushTiered(ideBy, "Local IDE", t.ide, 2); pushTiered(gemBy, "Gemini \u226420 KB", t.gemOk, 3);
    if (overDots.length) series.push({ name: "Gemini >20 KB", type: "scatter", symbolSize: Math.max(dotSz + 2, 6), itemStyle: { color: t.gemDanger, borderColor: t.surface, borderWidth: 1 }, z: 4, data: normPts(overDots) });
    const lineCol = st.transportFilter === "gemini_cap" ? t.gemOk : (st.transportFilter === "local_ide" ? t.ide : t.sub);
    const p50S = { name: isKb ? "P50 KB" : "P50 ms", type: "line", smooth: 0.25, showSymbol: false, z: 5, lineStyle: { color: lineCol, width: 2 }, itemStyle: { color: lineCol }, data: normPts(p50Pts) };
    const p95S = { name: isKb ? "P95 KB" : "P95 ms", type: "line", smooth: 0.25, showSymbol: false, z: 5, lineStyle: { color: lineCol, width: 1.5, type: "dashed" }, itemStyle: { color: lineCol }, data: normPts(p95Pts) };
    series.push(p50S, p95S);
    if (isKb) { const mt = [p95S, p50S, ...series].find((s) => s.data.length > 0); if (mt) mt.markLine = { silent: true, symbol: "none", lineStyle: { color: t.gemDanger, type: "dashed", width: 1.8 }, data: [{ yAxis: 20, label: { formatter: "20 KB Gemini cap", position: "insideEndTop", distance: 6, color: t.gemDanger, fontSize: sfs(11), fontWeight: 600, backgroundColor: t.surface, borderColor: t.gemDanger, borderWidth: 1, padding: [2, 6], borderRadius: 3 } }] }; }
    return {
      animation: false, independentXSpan: true, backgroundColor: "transparent", legend: { show: false, data: Array.from(new Set(series.map((s) => s.name))) },
      tooltip: { trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: sfs(12) }, formatter: (p) => { const v = Array.isArray(p?.value) ? p.value : [0, 0], rawV = finOrNull(p?.data?.rawVal) ?? fin(v[1]), xTxt = useTimeAxis ? formatBucketTick(fin(v[0]), ctx.res) : String(v[0] || ""); return `<strong>${esc(p.seriesName)}</strong> &middot; ${esc(xTxt)}${p?.data?.tool ? `<br>${esc(p.data.tool)}` : ""}<br>${isKb ? `${fmtKbVal(rawV)} KB` : `${fmtMs(rawV)} ms`}${p?.data?.overCap ? " &middot; Over 20 KB cap" : ""}`; } },
      grid: { left: narrow ? 46 : 52, right: 20, top: 28, bottom: 38, containLabel: true },
      xAxis: useTimeAxis ? { type: "time", axisLine: { lineStyle: { color: t.spine } }, axisLabel: { color: t.muted, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont, hideOverlap: true, formatter: (v) => formatBucketTick(fin(v), ctx.res) }, splitLine: { show: true, lineStyle: { color: t.grid, type: "dotted" } } } : { type: "category", data: ctx.buckets.map((b) => b.label), axisLine: { lineStyle: { color: t.spine } }, axisLabel: { color: t.muted, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont, hideOverlap: true }, splitLine: { show: false } },
      yAxis, series,
    };
  }
  function buildTimeSeriesOption(wire, state, tokens, cardW) {
    const s = state && typeof state === "object" ? state : {}, selRaw = s.selectedKeys ?? s.selectedSubtools, srvF = String(s.serverFilter || "").trim();
    const rawCalls = Array.isArray(wire?.window_calls) && wire.window_calls.length ? wire.window_calls : (Array.isArray(wire?.recent_calls) && wire.recent_calls.length ? wire.recent_calls : (Array.isArray(wire?.calls) ? wire.calls : []));
    const trF = (s.transportFilter === "gemini_cap" || s.transportFilter === "local_ide") ? s.transportFilter : deriveServerTransport(wire, srvF, rawCalls);
    const st = {
      timePreset: TIME_PRESETS.some(([k]) => k === s.timePreset) ? s.timePreset : "volume", timeRes: String(s.timeRes || "").trim(),
      transportFilter: trF, serverFilter: srvF, colorByKey: s.colorByKey || s.colorMap || null,
      selectedKeys: selRaw instanceof Set ? Array.from(selRaw) : (Array.isArray(selRaw) ? selRaw.filter(Boolean) : []),
      timeOverlay: ["p95_kb", "p95_ms", "off"].includes(s.timeOverlay) ? s.timeOverlay : "p95_kb",
      showCalls: s.showCalls !== undefined ? s.showCalls !== false : s.showDots !== false,
    };
    const ctx = resolveTimeBucketsContext(wire || {}, st), t = readTokens(tokens);
    if (!ctx.buckets.length && !ctx.filteredCalls.length) return { warmupCount: 0, bucketCount: 0, opt: null, emptyMsg: "Warming up \u2014 0 samples collected", res: ctx.res, availableRes: ctx.availableRes, preset: st.timePreset };
    const opt = st.timePreset === "kb_env" ? buildEnvelopeOption(ctx, st, t, cardW, "kb") : (st.timePreset === "ms_env" ? buildEnvelopeOption(ctx, st, t, cardW, "ms", s.msFloor) : buildVolumeOption(ctx, st, t, cardW));
    return { warmupCount: ctx.buckets.length || ctx.filteredCalls.length, bucketCount: ctx.buckets.length, opt, emptyMsg: "", res: ctx.res, availableRes: ctx.availableRes, preset: st.timePreset };
  }
  function buildHeaderSwitcherHtml(viewMode) {
    const isTime = viewMode === "time";
    return `<div class="v9-caret-seg v9-speed-view-seg v9-wire-view-seg" role="group" aria-label="Wire chart mode"><button type="button" class="v9-seg-btn${isTime ? "" : " active is-active"}" data-wire-view="scatter" aria-pressed="${isTime ? "false" : "true"}">Scatter</button><button type="button" class="v9-seg-btn${isTime ? " active is-active" : ""}" data-wire-view="time" aria-pressed="${isTime ? "true" : "false"}">Over Time</button></div>`;
  }
  const mkSegBtn = (attr, val, lbl, active, title) => `<button type="button" class="v9-wire-seg-btn v9-speed-seg-btn${active ? " is-active active" : ""}" ${attr}="${esc(val)}" aria-pressed="${active ? "true" : "false"}"${title ? ` title="${esc(title)}"` : ""}>${esc(lbl)}</button>`;
  function buildBridgeToolbarHtml(ctx) {
    const c = ctx && typeof ctx === "object" ? ctx : {}, isTime = c.viewMode === "time";
    const preset = TIME_PRESETS.some(([k]) => k === c.timePreset) ? c.timePreset : "volume", avail = Array.isArray(c.availableRes) && c.availableRes.length ? c.availableRes : RES_ORDER;
    const srvF = String(c.serverFilter || "").trim().toLowerCase(), showCalls = c.showCalls !== undefined ? c.showCalls !== false : c.showDots !== false;
    const selN = c.selectedKeys instanceof Set ? c.selectedKeys.size : (Array.isArray(c.selectedKeys) ? c.selectedKeys.length : 0);
    const selects = isTime ? `<select class="v9-bridge-select v9-wire-preset-sel" data-wire-preset aria-label="Time view preset">${TIME_PRESETS.map(([k, lbl]) => `<option value="${esc(k)}"${preset === k ? " selected" : ""}>${esc(lbl)}</option>`).join("")}</select><select class="v9-bridge-select v9-wire-res-sel" data-wire-res aria-label="Bucket resolution">${avail.map((r) => `<option value="${esc(r)}"${c.timeRes === r ? " selected" : ""}>${esc(r)}</option>`).join("")}</select>` : "";
    const srvMap = new Map();
    (Array.isArray(c.servers) ? c.servers : []).forEach((s) => { const nm = String(s?.name || "").trim(), lk = nm.toLowerCase(); if (nm && !srvMap.has(lk)) srvMap.set(lk, { ...s, name: nm }); });
    const srvList = Array.from(srvMap.values()).sort((a, b) => (srvRank(a.name) - srvRank(b.name)) || a.name.localeCompare(b.name));
    const srvGrp = `<div class="v9-wire-seg-group v9-wire-srv-seg v9-caret-seg" role="group" aria-label="MCP server filter">${mkSegBtn("data-wire-server", "", "All", !srvF)}${srvList.map((s) => {
      const tip = [s.name, s.calls != null ? `${fmtNum(s.calls)} calls` : "", s.kb != null ? fmtVol(s.kb) : ""].filter(Boolean).join(" \u00b7 ");
      return mkSegBtn("data-wire-server", s.name, s.name, s.name.toLowerCase() === srvF, tip);
    }).join("")}</div>`;
    const callsGrp = `<div class="v9-wire-seg-group v9-caret-seg" role="group" aria-label="Individual calls">${mkSegBtn("data-wire-calls", "1", "Calls", showCalls)}${mkSegBtn("data-wire-calls", "0", "Off", !showCalls)}</div>`;
    const ov = ["p95_kb", "p95_ms", "off"].includes(c.timeOverlay) ? c.timeOverlay : "p95_kb";
    const modeCtrl = !isTime
      ? `${callsGrp}<div class="v9-wire-seg-group v9-caret-seg" role="group" aria-label="Drift trajectories">${mkSegBtn("data-wire-trails", "1", "Trajectories", c.showTrails !== false)}${mkSegBtn("data-wire-trails", "0", "Off", c.showTrails === false)}</div>`
      : (preset === "volume" ? `<div class="v9-wire-seg-group v9-caret-seg" role="group" aria-label="Right axis overlay">${mkSegBtn("data-wire-overlay", "p95_kb", "P95 KB", ov === "p95_kb")}${mkSegBtn("data-wire-overlay", "p95_ms", "P95 ms", ov === "p95_ms")}${mkSegBtn("data-wire-overlay", "off", "Off", ov === "off")}</div>` : callsGrp);
    const clearBtn = selN > 0 ? `<button type="button" class="v9-wire-clear-btn v9-speed-reset-btn" data-wire-clear="1">Clear (${fmtNum(selN)})</button>` : "";
    return `<div class="v9-speed-bridge-bar v9-wire-bridge-bar" role="toolbar" aria-label="Wire chart controls">${selects}${srvGrp}${modeCtrl}${clearBtn}</div>`;
  }
  function buildShareHeaderHtml(sortState) {
    const ss = sortState && typeof sortState === "object" ? sortState : {}, act = ss.sortKey === "sharePct" || ss.sortKey === "share";
    const aria = act ? (ss.sortDir === "asc" ? "ascending" : "descending") : "none", chev = act ? (ss.sortDir === "asc" ? "\u25B4" : "\u25BE") : "\u25B4\u25BE";
    const lblHtml = V9.CaliperBars?.formatShareHeaderHtml ? V9.CaliperBars.formatShareHeaderHtml("Share %", ss.scaleMax) : `<span class="v9-th-lbl">Share %</span>`;
    return `<th scope="col" class="num v9-wire-col-share" aria-sort="${aria}"><button type="button" class="v9-wire-sort-btn${act ? " is-active" : ""}" data-wire-sort="sharePct">${lblHtml}<span class="v9-wire-sort-chev" aria-hidden="true">${chev}</span></button></th>`;
  }
  function buildShareSparkCellHtml(row, scaleMax, color) {
    const r = row && typeof row === "object" ? row : {}, sharePct = fin(r.share_pct ?? r.sharePct, 0);
    const l5 = r.last_5h?.share_pct ?? r.last5hPct, l7 = r.last_7d?.share_pct ?? r.last7dPct, col = safeCol(color, "var(--v9-chart-1, #2563EB)");
    if (V9.CaliperBars?.renderCaliperShareBar) return V9.CaliperBars.renderCaliperShareBar({ sharePct, last5hPct: l5, last7dPct: l7, scaleMax, color: col, singleColor: true, spanTag: r.span_tag });
    const fillW = Math.max(0, Math.min(100, (sharePct / Math.max(1, fin(scaleMax, 100))) * 100)).toFixed(1);
    const tip = `Share ${sharePct.toFixed(1)}%${l5 != null ? ` \u00b7 5h ${fin(l5).toFixed(1)}%` : ""}${l7 != null ? ` \u00b7 7d ${fin(l7).toFixed(1)}%` : ""}`;
    return `<div class="v9-spk v9-spk-inline" data-caliper="1" title="${esc(tip)}"><span class="v9-spk-track" role="img" aria-label="${esc(tip)}"><span class="v9-spk-rail"><span class="v9-caret-fill v9-spk-fill" style="inline-size:${fillW}%;background:${esc(col)}"></span></span></span><span class="v9-spk-val v9-mono-num">${sharePct.toFixed(1)}%</span></div>`;
  }
  function buildFooterLegendHtml(viewMode, tokens, opts) {
    const t = readTokens(tokens), o = opts && typeof opts === "object" ? opts : {};
    const sw = (cls, col, txt) => `<span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot ${cls}" style="background:${safeCol(col)}"></span>${esc(txt)}</span>`;
    const base = `${sw("is-ide", t.ide, "agy-praxis")}${sw("is-gemini", t.gemOk, "agy-nexus \u226420 KB")}${sw("is-gem-over", t.gemDanger, "agy-nexus >20 KB")}`;
    const cap = `<span class="v9-lg-item v9-lg-limit"><span class="v9-lg-sw is-limit-line"></span>20 KB Gemini cap</span>`, fade = `<span class="v9-lg-item">0\u20135h (95%) \u00b7 5h\u20137d (45%) \u00b7 older (16%)</span>`;
    if (viewMode !== "time") return `<div class="v9-table-footer-legend v9-wire-footer-legend" role="note" aria-label="Wire scatter legend">${base}${fade}<span class="v9-lg-item">1 dot = 1 call</span>${cap}<span class="v9-lg-item"><span class="v9-lg-sw v9-lg-m-ring" aria-hidden="true">M</span>server median \u2192 7d \u2192 5h</span><span class="v9-lg-hint">Tap row to compare</span></div>`;
    const preset = o.timePreset || "volume";
    if (preset === "kb_env") return `<div class="v9-table-footer-legend v9-wire-footer-legend" role="note" aria-label="Payload envelope legend">${base}<span class="v9-lg-item">\u2014 P50 KB \u00b7 --- P95 KB</span>${cap}${fade}<span class="v9-lg-hint">Tap row to compare</span></div>`;
    if (preset === "ms_env") return `<div class="v9-table-footer-legend v9-wire-footer-legend" role="note" aria-label="Latency envelope legend">${base}<span class="v9-lg-item">\u2014 P50 ms \u00b7 --- P95 ms</span>${fade}<span class="v9-lg-hint">Tap row to compare</span></div>`;
    return `<div class="v9-table-footer-legend v9-wire-footer-legend" role="note" aria-label="Wire volume legend">${base}${o.timeOverlay === "p95_ms" ? `<span class="v9-lg-item">--- P95 ms</span>` : (o.timeOverlay === "off" ? "" : `<span class="v9-lg-item">--- P95 KB</span>`)}<span class="v9-lg-hint">Tap row to compare</span></div>`;
  }
  const api = { RECENCY_OPACITY, parseTsMs, resolveRecencyTier, computeMedianPoint, LOG_KB_FLOOR, LOG_MS_FLOOR, LOG_MS_DEFAULT_FLOOR, SUB_MS_FLOOR_THRESHOLD, LOG_MS_TICKS, LOG_MS_TICKS_1MS, resolveMsFloor, getMsTicks, fmtMs, fmtMsTick, clampLogKb, buildLogKbAxis, buildDriftTrajectorySeries, buildTimeSeriesOption, buildHeaderSwitcherHtml, buildBridgeToolbarHtml, buildShareHeaderHtml, buildShareSparkCellHtml, buildFooterLegendHtml };
  V9.WireTime = api;
  if (root.V9 && root.V9 !== V9) root.V9.WireTime = api; else if (!root.V9) root.V9 = V9;
})(typeof window !== "undefined" ? window : globalThis);
