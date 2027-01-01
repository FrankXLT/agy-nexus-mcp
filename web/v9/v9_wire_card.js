/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Unified MCP Wire Footprint Card, Scatter/Time Views, Filters & Sub-Tools Table */
((root) => {
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const FIVE_H_MS = 5 * 3600 * 1000, SEVEN_D_MS = 7 * 86400 * 1000, RES_ORDER = ["1h", "6h", "12h", "1d", "1w"];
  const HS_WIRE_RE = /^(?:\[rpc:)?(?:prompts\/list|resources\/list|tools\/list|initialize|notifications\/|ping(?=$|[\]\s:]))/i;
  const LOCAL_IDE_RE = /antigravity|\bide\b|praxis|polyglot|dashboard/i, GEMINI_CAP_RE = /gemini|cloud|mobile|web/i;
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const TIME_PRESETS = new Set(["volume", "kb_env", "ms_env"]), OVERLAYS = new Set(["p95_kb", "p95_ms", "off"]);
  const FOCUS_ATTRS = ["data-wire-view", "data-wire-preset", "data-wire-res", "data-wire-sort", "data-wire-server", "data-wire-calls", "data-wire-trails", "data-wire-overlay", "data-wire-key"];
  const state = { viewMode: "scatter", timePreset: "volume", timeRes: "", timeOverlay: "p95_kb", showCalls: true, showTrails: true, serverFilter: "", selectedSubtools: new Set(), sortKey: "calls", sortDir: "desc", serversExpanded: false, _scopeKey: "" };
  let lastBundle = null, lastDeps = null, wireChart = null, wireHost = null, wireResizeOff = null;
  const boundCards = typeof WeakSet === "function" ? new WeakSet() : null, boundHosts = typeof WeakSet === "function" ? new WeakSet() : null;

  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(Number(n || 0)).toLocaleString("en-US"));
  const fmtBytes = (b) => { if (typeof V9.fmtBytes === "function") return V9.fmtBytes(b); const v = Number(b || 0); return v >= 1048576 ? `${(v / 1048576).toFixed(1)} MB` : (v >= 1024 ? `${(v / 1024).toFixed(1)} KB` : `${Math.round(v)} B`); };
  const fmtKb = (kb, deps) => (deps?.fmtKb ? deps.fmtKb(kb) : `${Number(kb || 0).toFixed(1)} KB`);
  const fin = (v, fb = 0) => { const n = Number(v ?? fb); return Number.isFinite(n) ? n : fb; };
  const fmtMs = (v) => (V9.WireTime?.fmtMs ? V9.WireTime.fmtMs(v) : (() => { const n = Math.max(0, fin(v)); return n < 100 ? String(Number(n.toFixed(2))) : String(Math.round(n)); })());
  const fmtKbCell = (v) => { const n = fin(v); return n >= 100 ? n.toFixed(0) : (n >= 10 ? n.toFixed(1) : n.toFixed(2).replace(/\.00$/, ".0")); };
  const fmtPct = (v) => `${Number(v ?? 100).toFixed(1).replace(/\.0$/, "")}%`;
  const safeCol = (c, fb = "#2563EB") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDarkTheme = () => String((typeof document !== "undefined" && (document?.documentElement?.dataset?.theme || document?.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const callKb = (c) => { const r = c?.bytes, b = typeof r === "number" ? r : (typeof r === "string" && r.trim() !== "" ? Number(r) : NaN); if (Number.isFinite(b) && b >= 0) return b / 1024; const n = Number(c?.kb ?? c?.bytes_kb ?? 0); return Number.isFinite(n) ? Math.max(0, n) : 0; };
  const callMs = (c) => { const v = c?.duration_ms ?? c?.ms ?? c?.latency_ms, n = (v != null && typeof v !== "boolean" && (typeof v !== "string" || v.trim() !== "")) ? Number(v) : NaN; return Number.isFinite(n) && n >= 0 ? n : 0; };
  const isOver20 = (c, kb = callKb(c)) => kb > 20 || c?.under_20kb_budget === false;
  const extractRawCalls = (w) => (Array.isArray(w?.window_calls) && w.window_calls.length ? w.window_calls : (Array.isArray(w?.recent_calls) && w.recent_calls.length ? w.recent_calls : (Array.isArray(w?.calls) ? w.calls : [])));
  const isWsRow = (s, deps) => (deps?.isWorkspaceMcpRow ? deps.isWorkspaceMcpRow(s) : Boolean(s && String(s.scope || "").toLowerCase() === "workspace"));
  const srvKeyOf = (s, deps) => (deps?.srvKeyOf ? deps.srvKeyOf(s) : String((s && (s.server || s.name || s.key)) || "").trim());
  const REC_TIERS = [["older", 0.16], ["7d", 0.45], ["5h", 0.95]];
  const recInfo = (c, anchorMs) => {
    if (V9.WireTime?.resolveRecencyTier) { const r = V9.WireTime.resolveRecencyTier(c, anchorMs), op = fin(r?.opacity, 0.95); return { tier: op <= 0.25 ? "older" : (op <= 0.7 ? "7d" : "5h"), opacity: op }; }
    const ts = parseTsMs(c?.ts ?? c?.timestamp), age = anchorMs > 0 && ts > 0 ? Math.max(0, anchorMs - ts) : 0;
    return !age || age <= FIVE_H_MS ? { tier: "5h", opacity: 0.95 } : (age <= SEVEN_D_MS ? { tier: "7d", opacity: 0.45 } : { tier: "older", opacity: 0.16 });
  };
  const recOpacity = (c, anchorMs) => recInfo(c, anchorMs).opacity;
  const LOCAL_NAIVE_RE = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?$/;
  const parseTsMs = (raw) => {
    if (V9.WireTime?.parseTsMs) return V9.WireTime.parseTsMs(raw);
    if (raw == null || raw === "" || typeof raw === "boolean") return 0;
    const s = String(raw).trim();
    if (typeof raw === "number" || /^\d+(?:\.\d+)?$/.test(s)) { const n = Number(raw); return !Number.isFinite(n) || n <= 0 ? 0 : (n < 1e11 ? Math.round(n * 1000) : Math.round(n)); }
    const m = LOCAL_NAIVE_RE.exec(s);
    if (m) { const t = new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)).getTime(); return Number.isFinite(t) && t > 0 ? t : 0; }
    const p = Date.parse(s); return Number.isFinite(p) && p > 0 ? p : 0;
  };
  function resolveAnchorMs(wire, calls) {
    const raw = Number(wire?.window_anchor_ts ?? wire?.anchor_ts ?? 0), exp = Number.isFinite(raw) && raw > 0 ? raw : Number(wire?.anchor_ts || 0);
    if (Number.isFinite(exp) && exp > 0) return exp < 1e11 ? exp * 1000 : exp;
    return (calls || []).reduce((mx, c) => Math.max(mx, parseTsMs(c?.ts ?? c?.timestamp)), 0);
  }
  function resolveWireTimeRes(wire) {
    const tb = wire?.time_buckets, byRes = tb?.by_res && typeof tb.by_res === "object" ? tb.by_res : null;
    const srcRes = Array.isArray(tb?.available_res) && tb.available_res.length ? tb.available_res : tb?.resolutions;
    const byKeys = byRes ? Object.keys(byRes).filter((k) => byRes[k]) : [];
    const hasTb = Boolean((Array.isArray(srcRes) && srcRes.length) || byKeys.length);
    const raw = Array.isArray(srcRes) && srcRes.length ? srcRes : (byKeys.length ? byKeys : RES_ORDER);
    const avail = RES_ORDER.filter((r) => raw.includes(r)).concat(raw.filter((r) => !RES_ORDER.includes(r)));
    const ok = (r) => Boolean(r && avail.includes(r) && (!byRes || byRes[r]));
    return { res: ok(state.timeRes) ? state.timeRes : (hasTb ? (ok(tb?.base_res) ? tb.base_res : (avail.find(ok) || avail[0] || "")) : ""), avail };
  }
  function classifyTransport(product) { const s = String(product || "").trim().toLowerCase(); return (!s || LOCAL_IDE_RE.test(s)) ? "local_ide" : (GEMINI_CAP_RE.test(s) ? "gemini_cap" : "local_ide"); }
  function parseSubtoolParts(rawTool, rawServer) {
    const t = String(rawTool || "").trim(), s0 = String(rawServer || "").trim();
    if (t.startsWith("mcp_")) { const rest = t.slice(4), idx = rest.indexOf("_"); if (idx > 0 && idx < rest.length - 1) return { server: s0 || rest.slice(0, idx), subtool: rest.slice(idx + 1) }; }
    return /^(?:praxis|polyglot)_/i.test(t) ? { server: s0 || "agy-praxis", subtool: t } : { server: s0 || "agy-nexus", subtool: t || s0 || "call" };
  }
  function pctLinear(sorted, p) {
    const n = sorted.length; if (!n) return 0; if (n === 1) return sorted[0];
    const idx = (n - 1) * p, lo = Math.floor(idx), hi = Math.ceil(idx);
    return lo === hi ? sorted[lo] : sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
  }
  function isHandshakeCall(c, deps) {
    if (deps?.isHandshakeWireCall) return deps.isHandshakeWireCall(c);
    return !c || typeof c !== "object" || c.is_handshake === true || c.isHandshake === true || [c.rpc, c.tool, c.subtool, c.method, c.server].some((v) => { const r = String(v == null ? "" : v).trim(); return r === "-" || HS_WIRE_RE.test(r); });
  }
  function resolveScopeCtx(bundle, deps) {
    if (deps?.resolveMcpScopeContext) return deps.resolveMcpScopeContext(bundle);
    const ps = bundle?.project_scope || null, pid = String(ps?.project_id || V9.state?.selectedProjectId || V9.state?.soloProject || "").trim();
    const wp = String(ps?.workspace_path || ps?.code_health?.workspace_path || "").trim().replace(/\/+$/, "");
    const tokens = new Set([pid, wp, wp ? wp.split("/").pop() : "", String(ps?.project_name || "").trim()].filter(Boolean).map((x) => x.toLowerCase()));
    const wsList = Array.isArray(ps?.workspace_mcp_servers) ? ps.workspace_mcp_servers : null, wsServerKeys = new Set();
    (wsList || []).forEach((it) => { const k = typeof it === "string" ? it : srvKeyOf(it, deps); if (k) wsServerKeys.add(k.toLowerCase()); });
    return { active: Boolean(ps || pid), isProjectScoped: Boolean(ps), tokens, wsList, wsServerKeys };
  }
  function filterScopedCalls(rawCalls, scopeCtx, scopedServers, deps) {
    if (deps?.filterScopedWireCalls) return deps.filterScopedWireCalls(rawCalls, scopeCtx, scopedServers);
    const nonHs = (rawCalls || []).filter((c) => c && !isHandshakeCall(c, deps));
    if (!scopeCtx?.isProjectScoped) return nonHs;
    const wsNames = new Set(scopeCtx.wsServerKeys || []); (scopedServers || []).forEach((s) => { const k = srvKeyOf(s, deps).toLowerCase(); if (k) wsNames.add(k); });
    if (!wsNames.size && !scopeCtx.tokens?.size) return [];
    return nonHs.filter((c) => {
      const pid = String(c.project_id || "").trim().toLowerCase(), ws = String(c.workspace_path || c.workspace || "").trim().replace(/\/+$/, "").toLowerCase(), base = ws ? ws.split("/").pop() : "";
      if ((pid && scopeCtx.tokens.has(pid)) || (ws && scopeCtx.tokens.has(ws)) || (base && scopeCtx.tokens.has(base))) return true;
      if (pid || ws) return false;
      const srv = String(c.server || c.mcp_server || "").trim().toLowerCase();
      return srv ? wsNames.has(srv) : Array.from(wsNames).some((nm) => String(c.tool || c.rpc || "").toLowerCase().includes(nm));
    });
  }
  const resolveScopedServers = (wire, scopeCtx, deps) => {
    const hs = wire?.protocol_handshakes || {}, raw = [hs.mcp_servers, wire?.mcp_servers, hs.schema_servers, wire?.schema_servers].find(Array.isArray) || [];
    const scoped = scopeCtx.active ? (deps?.collectScopedServers ? deps.collectScopedServers(raw, scopeCtx) : raw) : raw;
    return scopeCtx.isProjectScoped ? scoped.filter((s) => isWsRow(s, deps)) : scoped;
  };
  const getScopedWireCalls = (wire, scopeCtx, deps, rowsIn) => {
    const raw = extractRawCalls(wire), nonHs = raw.filter((c) => c && !isHandshakeCall(c, deps));
    return { rawCount: raw.length, nonHsCount: nonHs.length, scopedCalls: scopeCtx?.isProjectScoped ? filterScopedCalls(nonHs, scopeCtx, rowsIn || resolveScopedServers(wire, scopeCtx, deps), deps) : nonHs };
  };
  function readTokens(inTok) {
    const d = isDarkTheme(), b = inTok || (V9.Charts?.readThemeTokens ? V9.Charts.readThemeTokens() : {});
    const ide = safeCol(b.chart1 || readCss("--v9-chart-1", d ? "#60A5FA" : "#2563EB"), d ? "#60A5FA" : "#2563EB"), gemOk = safeCol(b.ok || readCss("--status-ok", d ? "#34D399" : "#059669"), d ? "#34D399" : "#059669");
    const amber = safeCol(readCss("--status-warn", d ? "#FBBF24" : "#D97706"), d ? "#FBBF24" : "#D97706"), plum = safeCol(b.chart3 || readCss("--v9-chart-3", d ? "#A78BFA" : "#7C3AED"), d ? "#A78BFA" : "#7C3AED"), sky = d ? "#38BDF8" : "#0284C7";
    const gemDanger = safeCol(b.danger || readCss("--status-danger", d ? "#F87171" : "#B91C1C"), d ? "#F87171" : "#B91C1C");
    return {
      text: b.text || readCss("--text-primary", d ? "#F1F5F9" : "#0F172A"), sub: b.sub || readCss("--text-secondary", d ? "#CBD5E1" : "#334155"),
      muted: b.muted || readCss("--text-muted", d ? "#94A3B8" : "#475569"), grid: b.grid || readCss("--border-hairline", d ? "#1E293B" : "#E2E8F0"),
      spine: b.spine || readCss("--border-strong", d ? "#334155" : "#CBD5E1"), elev: b.elev || readCss("--bg-elevated", d ? "#1E293B" : "#F8FAFC"),
      surface: b.surface || readCss("--bg-surface", d ? "#0F172A" : "#FFFFFF"), ide, gemOk, gemDanger,
      amber, plum, sky, comparePool: [ide, gemOk, amber, plum, sky, d ? "#F472B6" : "#BE185D"],
    };
  }
  function buildCallStatsMap(scopedCalls, anchorMs = 0) {
    const acc = new Map(), out = new Map(), total = (scopedCalls || []).length || 1;
    (scopedCalls || []).forEach((c) => {
      if (!c) return;
      const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""), key = `${p.server}:${p.subtool}`;
      const kb = callKb(c), ms = callMs(c), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap", overCap = isGem && isOver20(c, kb), ts = parseTsMs(c.ts ?? c.timestamp);
      let g = acc.get(key); if (!g) { g = { server: p.server, subtool: p.subtool, key, msArr: [], kbArr: [], msSum: 0, kbSum: 0, gemCalls: 0, ideCalls: 0, gemOver: 0, u20: 0, ms5: [], kb5: [], ms7: [], kb7: [] }; acc.set(key, g); }
      g.msArr.push(ms); g.kbArr.push(kb); g.msSum += ms; g.kbSum += kb; if (!isOver20(c, kb)) g.u20 += 1;
      if (anchorMs > 0 && ts > 0) { const age = Math.max(0, anchorMs - ts); if (age <= SEVEN_D_MS) { g.ms7.push(ms); g.kb7.push(kb); if (age <= FIVE_H_MS) { g.ms5.push(ms); g.kb5.push(kb); } } }
      if (isGem) { g.gemCalls += 1; if (overCap) g.gemOver += 1; } else g.ideCalls += 1;
    });
    let tot5 = 0, tot7 = 0; acc.forEach((g) => { tot5 += g.ms5.length; tot7 += g.ms7.length; });
    const winSt = (m, k, tot) => { if (!m.length) return null; m.sort((a, b) => a - b); k.sort((a, b) => a - b); return { calls: m.length, share_pct: tot > 0 ? (m.length / tot) * 100 : 0, p50_ms: pctLinear(m, 0.5), p50_kb: pctLinear(k, 0.5) }; };
    acc.forEach((g, key) => {
      const n = g.msArr.length || 1, tr = g.gemCalls > g.ideCalls ? "gemini_cap" : "local_ide", sharePct = (n / total) * 100;
      g.msArr.sort((a, b) => a - b); g.kbArr.sort((a, b) => a - b);
      out.set(key, { server: g.server, subtool: g.subtool, key, transport: tr, product: tr === "gemini_cap" ? "Gemini Web & Cloud" : "Antigravity IDE", calls: n, sharePct, share_pct: sharePct, last_5h: winSt(g.ms5, g.kb5, tot5), last_7d: winSt(g.ms7, g.kb7, tot7), gemCalls: g.gemCalls, ideCalls: g.ideCalls, avgMs: g.msSum / n, p50Ms: pctLinear(g.msArr, 0.5), p95Ms: pctLinear(g.msArr, 0.95), maxMs: g.msArr[n - 1] || 0, avgKb: g.kbSum / n, p50Kb: pctLinear(g.kbArr, 0.5), p95Kb: pctLinear(g.kbArr, 0.95), maxKb: g.kbArr[n - 1] || 0, under20Pct: (g.u20 / n) * 100, gemUnder20Pct: g.gemCalls > 0 ? ((g.gemCalls - g.gemOver) / g.gemCalls) * 100 : null, gemOver20Count: g.gemOver });
    });
    return out;
  }
  function sortSubtoolRows(rows) {
    const k = state.sortKey || "calls", dir = state.sortDir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      if (k === "subtool") return dir * a.subtool.localeCompare(b.subtool) || a.server.localeCompare(b.server);
      if (k === "sharePct" || k === "share") return dir * ((a.sharePct ?? a.share_pct ?? 0) - (b.sharePct ?? b.share_pct ?? 0)) || (b.calls - a.calls) || a.subtool.localeCompare(b.subtool);
      if (k === "gemUnder20Pct") { const ag = a.gemCalls > 0, bg = b.gemCalls > 0; if (ag !== bg) return ag ? -1 : 1; return !ag ? (b.calls - a.calls) || a.subtool.localeCompare(b.subtool) : dir * ((a.gemUnder20Pct ?? 100) - (b.gemUnder20Pct ?? 100)) || (b.gemOver20Count - a.gemOver20Count) || (b.calls - a.calls); }
      if (k === "p95Ms") return dir * (a.p95Ms - b.p95Ms) || dir * (a.p50Ms - b.p50Ms) || (b.calls - a.calls);
      if (k === "p95Kb") return dir * (a.p95Kb - b.p95Kb) || dir * (a.p50Kb - b.p50Kb) || (b.calls - a.calls);
      return dir * (a.calls - b.calls) || (b.p95Kb - a.p95Kb) || a.subtool.localeCompare(b.subtool);
    });
  }
  function aggregateTopSubtools(wire, scopedCalls, scopeCtx) {
    const statsMap = buildCallStatsMap(scopedCalls, resolveAnchorMs(wire, scopedCalls));
    const pre = Array.isArray(wire?.top_subtools) ? wire.top_subtools.filter((r) => r && !isHandshakeCall({ tool: r.subtool || r.tool, server: r.server })) : [];
    const usePre = !scopeCtx?.isProjectScoped && pre.length > 0, preTot = usePre ? Math.max(1, Number(wire?.total_recorded_calls || 0) || pre.reduce((s, r) => s + Math.max(1, Number(r.calls ?? r.count ?? 1)), 0)) : 1;
    const rows = usePre ? pre.map((r) => {
      const p = parseSubtoolParts(r.subtool || r.tool || "", r.server || ""), key = `${p.server}:${p.subtool}`, fb = statsMap.get(key), calls = Math.max(1, Number(r.calls ?? r.count ?? fb?.calls ?? 1));
      const avgKb = Number(r.avg_kb ?? r.kb ?? (r.bytes != null ? Number(r.bytes) / 1024 / calls : fb?.avgKb ?? 0)), avgMs = Number(r.avg_ms ?? r.duration_ms ?? r.ms ?? fb?.avgMs ?? 0);
      const rawProd = r.product || fb?.product || "Antigravity IDE", tr = classifyTransport(rawProd), hasGem = r.gemini_calls != null || r.gem_calls != null || r.gemCalls != null;
      const gemCalls = hasGem ? Number(r.gemini_calls ?? r.gem_calls ?? r.gemCalls ?? 0) : (fb ? fb.gemCalls : (tr === "gemini_cap" ? calls : 0));
      const ideCalls = r.ide_calls != null || r.local_ide_calls != null ? Number(r.ide_calls ?? r.local_ide_calls) : (fb ? fb.ideCalls : Math.max(0, calls - gemCalls));
      const rawGemPct = r.gemini_under_20kb_pct ?? r.gem_under_20kb_pct ?? r.gemUnder20Pct ?? (tr === "gemini_cap" && !hasGem && !fb ? r.under_20kb_pct : undefined);
      const rawGemOver = r.gemini_over_20kb_count ?? r.gem_over_20_count ?? r.gemOver20Count, gemOver20Count = rawGemOver != null ? Number(rawGemOver) : (fb ? fb.gemOver20Count : (gemCalls > 0 && rawGemPct != null ? Math.round(gemCalls * (1 - Number(rawGemPct) / 100)) : 0));
      const gemUnder20Pct = gemCalls > 0 ? (rawGemPct != null ? Number(rawGemPct) : (fb?.gemUnder20Pct != null ? fb.gemUnder20Pct : ((gemCalls - gemOver20Count) / gemCalls) * 100)) : null, sharePct = fin(r.share_pct ?? r.sharePct, (calls / preTot) * 100);
      return { server: p.server, subtool: p.subtool, key, product: rawProd, transport: gemCalls > ideCalls ? "gemini_cap" : tr, calls, sharePct, share_pct: sharePct, last_5h: r.last_5h || fb?.last_5h || null, last_7d: r.last_7d || fb?.last_7d || null, span_tag: r.span_tag, gemCalls, ideCalls, avgMs, p50Ms: Number(r.p50_ms ?? r.p50Ms ?? fb?.p50Ms ?? avgMs), p95Ms: Number(r.p95_ms ?? r.p95Ms ?? fb?.p95Ms ?? Number(r.max_ms ?? avgMs)), maxMs: Number(r.max_ms ?? r.maxMs ?? fb?.maxMs ?? avgMs), avgKb, p50Kb: Number(r.p50_kb ?? r.p50Kb ?? fb?.p50Kb ?? avgKb), p95Kb: Number(r.p95_kb ?? r.p95Kb ?? fb?.p95Kb ?? Number(r.max_kb ?? avgKb)), maxKb: Number(r.max_kb ?? r.maxKb ?? fb?.maxKb ?? avgKb), under20Pct: Number(r.under_20kb_pct ?? fb?.under20Pct ?? (r.under_20kb_budget === false ? 0 : 100)), gemUnder20Pct, gemOver20Count };
    }) : Array.from(statsMap.values());
    const sorted = sortSubtoolRows(rows), top = sorted.slice(0, 12);
    if (state.selectedSubtools.size > 0) { const seen = new Set(top.map((r) => r.key)); sorted.forEach((r) => { if (state.selectedSubtools.has(r.key) && !seen.has(r.key)) { top.push(r); seen.add(r.key); } }); }
    return top;
  }
  function visibleSelectedKeys(calls) {
    if (!state.selectedSubtools.size) return [];
    const present = new Set(); (calls || []).forEach((c) => { const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""); present.add(`${p.server}:${p.subtool}`); });
    return Array.from(state.selectedSubtools).filter((k) => present.has(k));
  }
  function isGemMeta(key, meta) {
    if (meta && meta.gemCalls !== meta.ideCalls) return meta.gemCalls > meta.ideCalls;
    if (meta?.transport === "gemini_cap" || meta?.transport === "local_ide") return meta.transport === "gemini_cap";
    const srv = String(meta?.server || String(key || "").split(":")[0] || ""); return /nexus/i.test(srv) || classifyTransport(srv) === "gemini_cap";
  }
  function assignCompareColors(selectedKeys, metaByKey, t) {
    const map = new Map(), used = new Set(), pool = t.comparePool || [t.ide, t.gemOk, t.amber, t.plum, t.sky], list = Array.isArray(selectedKeys) ? selectedKeys : [];
    if (list.length === 1) { const k = list[0]; map.set(k, isGemMeta(k, metaByKey?.get?.(k)) ? t.gemOk : t.ide); return map; }
    list.forEach((key, idx) => {
      if (metaByKey && !metaByKey.has(key)) return;
      const pref = isGemMeta(key, metaByKey?.get?.(key)) ? t.gemOk : t.ide, col = !used.has(pref) ? pref : (pool.find((c) => !used.has(c)) || pool[idx % pool.length]);
      used.add(col); map.set(key, col);
    });
    return map;
  }
  const kbFl = () => V9.WireTime?.LOG_KB_FLOOR ?? 0.1, msDefFl = () => V9.WireTime?.LOG_MS_DEFAULT_FLOOR ?? 1, clampLogKb = (kb) => (V9.WireTime?.clampLogKb ? V9.WireTime.clampLogKb(kb) : Math.max(kbFl(), fin(kb, 0)));
  const fbSub = (v) => { const n = v != null && typeof v !== "boolean" && (typeof v !== "string" || v.trim() !== "") ? Number(v) : NaN; return Number.isFinite(n) && n > 0 && n < 0.95; }, fbStat = (x, d = 0) => (x == null ? false : (typeof x !== "object" ? fbSub(x) : (!isHandshakeCall(x, lastDeps) && ((x.calls ?? x.count) == null || (x.calls ?? x.count) === "" || Number(x.calls ?? x.count) > 0) && ([x.p50_ms, x.p50Ms, x.ms, x.rawMs, x.p95_ms, x.p95Ms].some(fbSub) || (d === 0 && (fbStat(x.span, 1) || fbStat(x.last_7d, 1) || fbStat(x.last_5h, 1)))))));
  const resolveMsFloor = (calls, extraVals) => (V9.WireTime?.resolveMsFloor ? V9.WireTime.resolveMsFloor(calls, extraVals) : ((Array.isArray(calls) && calls.some((c) => c && !isHandshakeCall(c, lastDeps) && fbSub(c.duration_ms ?? c.ms ?? c.latency_ms))) || (Array.isArray(extraVals) && extraVals.some((x) => fbStat(x))) ? 0.2 : 1)), getMsTicks = (fl) => (V9.WireTime?.getMsTicks ? V9.WireTime.getMsTicks(fl) : (fin(fl, 1) < 1 ? [0.2, 1, 10, 100, 1000, 10000, 100000, 1e6] : [1, 10, 100, 1000, 10000, 100000, 1e6]));
  const collectDriftExtraVals = (mw) => { if (!mw || typeof mw !== "object") return []; const out = [], tb = mw.time_buckets, sk = Array.isArray(tb?.server_keys) ? tb.server_keys : Object.keys(mw.by_server || {}), push = (m) => (m instanceof Map ? Array.from(m.entries()) : (m && typeof m === "object" ? Object.entries(m) : [])).forEach(([k, v]) => { const sn = /^\d+$/.test(String(k)) ? (sk[Number(k)] || "") : k; if (v && typeof v === "object" && (!sn || !HS_WIRE_RE.test(String(sn)))) out.push(v); }); push(mw.by_server); push(tb?.server_horizons); if (Array.isArray(mw.top_subtools)) mw.top_subtools.forEach((r) => { if (r && !isHandshakeCall(r, lastDeps)) out.push(r); }); return out; };
  function buildLogYAxis(maxKb, t, axisFont) {
    if (V9.WireTime?.buildLogKbAxis) return V9.WireTime.buildLogKbAxis(maxKb, t, { axisFont });
    const fl = kbFl(), tgt = Math.max(50, fin(maxKb, 0) * 1.15), logMax = tgt > 1000 ? Math.ceil(tgt / 500) * 500 : ([50, 100, 200, 300, 500, 1000].find((s) => s >= tgt) || 1000);
    return { type: "log", logBase: 10, min: fl, max: logMax, name: "KB (log)", nameGap: 8, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, hideOverlap: true }, splitLine: { show: true, lineStyle: { color: t.grid, type: "dashed" } } };
  }
  function buildDriftSeries(keys, calls, metaWire, anchorMs, t, yMax, opts) {
    if (state.showTrails === false || !V9.WireTime?.buildDriftTrajectorySeries) return [];
    const o = opts || {}, fl = kbFl(), xf = fin(o.xMin, 0) > 0 ? Math.max(0.2, fin(o.xMin)) : resolveMsFloor(calls, collectDriftExtraVals(metaWire));
    if (o.mode === "server") {
      const callsBySrv = new Map(), srvMeta = new Map();
      (calls || []).forEach((c) => { const srv = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "").server, arr = callsBySrv.get(srv) || []; arr.push(c); callsBySrv.set(srv, arr); });
      if (metaWire?.by_server && typeof metaWire.by_server === "object") Object.entries(metaWire.by_server).forEach(([k, v]) => srvMeta.set(k, v));
      return V9.WireTime.buildDriftTrajectorySeries([], callsBySrv, srvMeta, anchorMs, t, { mode: "server", wire: metaWire, calls, isProjectScoped: Boolean(o.isProjectScoped), serverFilter: state.serverFilter, showTrails: state.showTrails, useLogKb: true, spanLabel: "M", yMin: fl, yMax, xMin: xf, zBase: 5 });
    }
    const callsByKey = new Map(), metaByKey = new Map();
    (calls || []).forEach((c) => { const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""), k = `${p.server}:${p.subtool}`, arr = callsByKey.get(k) || []; arr.push(c); callsByKey.set(k, arr); });
    (Array.isArray(metaWire?.top_subtools) ? metaWire.top_subtools : []).forEach((r) => { if (r) { const p = parseSubtoolParts(r.subtool || r.tool || "", r.server || ""); metaByKey.set(`${p.server}:${p.subtool}`, r); } });
    return V9.WireTime.buildDriftTrajectorySeries(keys || [], callsByKey, metaByKey, anchorMs, t, { mode: "subtool", spanLabel: "M", yMin: fl, yMax, zBase: 5, showTrails: state.showTrails, useLogKb: true, ...o, xMin: xf });
  }
  const attachCapMarkLine = (series, capLine) => { const target = capLine && (series.find((s) => s.type === "scatter" && Array.isArray(s.data) && s.data.length > 0) || series.find((s) => s.type === "scatter") || series[0]); if (target) target.markLine = capLine; };
  const makeCapMarkLine = (t, showCap) => (!showCap ? null : { silent: true, symbol: "none", lineStyle: { color: t.gemDanger, type: "dashed", width: 1.8 }, data: [{ yAxis: 20, label: { formatter: "20 KB Gemini cap", position: "insideEndTop", distance: 6, color: t.gemDanger, fontSize: sfs(11), fontWeight: 600, backgroundColor: t.surface, borderColor: t.gemDanger, borderWidth: 1, padding: [2, 6], borderRadius: 3, textBorderColor: t.surface, textBorderWidth: 3 } }] });
  const filterActiveCalls = (allCalls) => { const srvF = state.serverFilter.trim().toLowerCase(); return !srvF ? allCalls : allCalls.filter((c) => parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "").server.toLowerCase() === srvF); };
  function buildWireTooltip(d) {
    if (d?.isDriftStop) return "";
    const v = Array.isArray(d) ? d : (Array.isArray(d?.value) ? d.value : [msDefFl(), 0]);
    if (d?.isMedian) {
      const gemLine = d.gemCalls > 0 ? `<br>Gemini &le;20 KB: ${fmtPct(d.gemPct)} (${fmtNum(d.gemOver)} over of ${fmtNum(d.gemCalls)})` : "<br>Local IDE transport (no 20 KB cap)";
      return `<strong>M &middot; ${esc(d.tool)}</strong> (${esc(d.server)})<br>${fmtNum(d.calls)} calls<br>Latency P50 ${fmtMs(d.p50Ms)} ms &middot; P95 ${fmtMs(d.p95Ms)} ms &middot; Max ${fmtMs(d.maxMs)} ms<br>Payload P50 ${fin(d.p50Kb).toFixed(2)} KB &middot; P95 ${fin(d.p95Kb).toFixed(2)} KB &middot; Max ${fin(d.maxKb).toFixed(2)} KB${gemLine}`;
    }
    const kbVal = fin(d?.rawKb ?? (v.length >= 3 ? v[2] : v[1])), msVal = fmtMs(d?.rawMs ?? (v.length >= 4 ? v[3] : v[0]));
    return `<strong>${esc(d?.tool || "rpc")}</strong><br>${esc(d?.product || "MCP Client")}${d?.overCap ? " &middot; Over 20 KB Gemini cap" : ""}<br>${kbVal.toFixed(2)} KB &middot; ${msVal} ms`;
  }
  function buildSelectedSeries(calls, t, symSz, selKeys, anchorMs, metaWire, scopeCtx, yMax, xMin) {
    const xf = fin(xMin, 0) > 0 ? Math.max(0.2, fin(xMin)) : resolveMsFloor(calls, collectDriftExtraVals(metaWire)), selSet = new Set(selKeys), showCalls = state.showCalls !== false, bgPts = [], groups = new Map(), statsMap = new Map();
    calls.forEach((c) => {
      const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""), key = `${p.server}:${p.subtool}`, r0 = callMs(c), ms = Math.max(xf, Number.isFinite(r0) ? r0 : xf), kb = callKb(c), plotKb = clampLogKb(kb), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap", overCap = isGem && isOver20(c, kb), op = recOpacity(c, anchorMs);
      const pt = { value: [ms, plotKb, kb, r0], rawKb: kb, rawMs: r0, tool: p.subtool, product: isGem ? "Gemini Web / Cloud" : "Antigravity IDE", overCap };
      if (!selSet.has(key)) { if (showCalls) bgPts.push(pt); return; }
      if (!groups.has(key)) { groups.set(key, []); statsMap.set(key, { server: p.server, subtool: p.subtool, ms: [], kb: [], gemCalls: 0, ideCalls: 0, gemOver: 0 }); }
      if (showCalls) groups.get(key).push({ ...pt, itemStyle: overCap ? { borderColor: t.gemDanger, borderWidth: 1.4, opacity: op } : { opacity: op } });
      const st = statsMap.get(key); st.ms.push(r0); st.kb.push(kb); if (isGem) { st.gemCalls += 1; if (overCap) st.gemOver += 1; } else st.ideCalls += 1;
    });
    const colMeta = new Map(statsMap); if (Array.isArray(metaWire?.top_subtools)) metaWire.top_subtools.forEach((r) => { const p = parseSubtoolParts(r?.subtool || r?.tool || "", r?.server || ""), k = `${p.server}:${p.subtool}`; if (r && !colMeta.has(k)) colMeta.set(k, { server: p.server, subtool: p.subtool, gemCalls: fin(r.gem_calls ?? r.gemini_calls), ideCalls: fin(r.ide_calls ?? r.local_ide_calls) }); else if (r && (r.gem_calls != null || r.gemini_calls != null)) colMeta.set(k, { ...colMeta.get(k), gemCalls: fin(r.gem_calls ?? r.gemini_calls), ideCalls: fin(r.ide_calls ?? r.local_ide_calls) }); });
    const colMap = assignCompareColors(Array.from(state.selectedSubtools), colMeta, t), medianPts = [], legendData = [], series = [{ name: "Other calls", type: "scatter", symbolSize: Math.max(3, symSz - 1), large: bgPts.length >= 600, largeThreshold: 600, progressive: 0, itemStyle: { color: t.muted, opacity: 0.12 }, silent: true, tooltip: { show: false }, z: 1, data: bgPts }];
    selKeys.forEach((key) => {
      const pts = groups.get(key), st = statsMap.get(key), col = colMap.get(key) || t.ide; if (!st?.ms.length) return;
      st.ms.sort((a, b) => a - b); st.kb.sort((a, b) => a - b); const p50Ms = pctLinear(st.ms, 0.5), p50Kb = pctLinear(st.kb, 0.5); legendData.push(st.subtool);
      series.push({ name: st.subtool, type: "scatter", symbolSize: Math.max(symSz + 1.5, 6), large: false, z: 5, itemStyle: { color: col, opacity: 0.9 }, data: showCalls ? (pts || []) : [] });
      medianPts.push({ value: [Math.max(xf, Number.isFinite(p50Ms) ? p50Ms : xf), clampLogKb(p50Kb), p50Kb, p50Ms], rawKb: p50Kb, rawMs: p50Ms, isMedian: true, tool: st.subtool, server: st.server, calls: st.ms.length, p50Ms, p95Ms: pctLinear(st.ms, 0.95), maxMs: st.ms[st.ms.length - 1] || 0, p50Kb, p95Kb: pctLinear(st.kb, 0.95), maxKb: st.kb[st.kb.length - 1] || 0, gemCalls: st.gemCalls, gemOver: st.gemOver, gemPct: st.gemCalls > 0 ? ((st.gemCalls - st.gemOver) / st.gemCalls) * 100 : null, itemStyle: { color: t.surface, borderColor: col, borderWidth: 2.2 }, label: { show: true, formatter: "M", color: col, fontWeight: 700, fontSize: 10, position: "inside" } });
    });
    const drift = buildDriftSeries(selKeys, calls, metaWire, anchorMs, t, yMax, { mode: "subtool", resting: false, colorByKey: colMap, colorMap: colMap, useLogKb: true, xMin: xf, isProjectScoped: Boolean(scopeCtx?.isProjectScoped) });
    if (drift.length) drift.forEach((ds) => series.push(ds)); else if (state.showTrails !== false && medianPts.length) series.push({ name: "Median", type: "scatter", symbol: "circle", symbolSize: 20, z: 6, data: medianPts });
    attachCapMarkLine(series, makeCapMarkLine(t, true)); return { series, legendData };
  }
  function makeTieredSeries(name, color, flat, buckets, isLarge, symSz) {
    const base = { name, type: "scatter", symbolSize: symSz, large: isLarge, largeThreshold: 600, progressive: 0 };
    if (!isLarge) return [{ ...base, itemStyle: { color }, data: flat }];
    const out = REC_TIERS.filter(([k]) => buckets[k].length).map(([k, op]) => ({ ...base, itemStyle: { color, opacity: op }, data: buckets[k] }));
    return out.length ? out : [{ ...base, itemStyle: { color }, data: [] }];
  }
  function buildDefaultSeries(calls, t, symSz, isLarge, anchorMs, metaWire, scopeCtx, yMax, xMin) {
    const xf = fin(xMin, 0) > 0 ? Math.max(0.2, fin(xMin)) : resolveMsFloor(calls, collectDriftExtraVals(metaWire)), showCalls = state.showCalls !== false, idePts = [], gemOkPts = [], gemOverPts = [], ideBuckets = { older: [], "7d": [], "5h": [] }, gemBuckets = { older: [], "7d": [], "5h": [] }; let hasIde = false, hasGemOk = false, hasGemOver = false;
    for (let i = 0; i < calls.length; i += 1) {
      const c = calls[i], rawMs = callMs(c), ms = Math.max(xf, Number.isFinite(rawMs) ? rawMs : xf), kb = callKb(c), plotKb = clampLogKb(kb), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap", over = isGem && isOver20(c, kb);
      if (isGem) { if (over) hasGemOver = true; else hasGemOk = true; } else hasIde = true; if (!showCalls) continue;
      const info = recInfo(c, anchorMs), ptBase = { value: [ms, plotKb, kb, rawMs], rawKb: kb, rawMs, tool: c.tool || c.rpc || "rpc", product: isGem ? "Gemini Web / Cloud" : "Antigravity IDE" }, pt = isLarge ? ptBase : { ...ptBase, itemStyle: { opacity: info.opacity } };
      if (isGem) { if (over) gemOverPts.push({ ...ptBase, overCap: true, itemStyle: { opacity: info.opacity } }); else if (isLarge) gemBuckets[info.tier].push(pt); else gemOkPts.push(pt); } else if (isLarge) ideBuckets[info.tier].push(pt); else idePts.push(pt);
    }
    const incIde = hasIde || !state.serverFilter, incGem = hasGemOk || !state.serverFilter, series = [], legendData = [];
    if (incIde) { makeTieredSeries("Antigravity IDE", t.ide, idePts, ideBuckets, isLarge, symSz).forEach((s) => series.push(s)); legendData.push("Antigravity IDE"); }
    if (incGem) { makeTieredSeries("Gemini Web / Cloud", t.gemOk, gemOkPts, gemBuckets, isLarge, symSz).forEach((s) => series.push(s)); legendData.push("Gemini Web / Cloud"); }
    if (hasGemOver) { series.push({ name: "Gemini >20 KB", type: "scatter", symbolSize: Math.max(symSz + 2.5, 7), z: 4, itemStyle: { color: t.gemDanger, borderColor: t.surface, borderWidth: 1 }, data: showCalls ? gemOverPts : [] }); legendData.push("Gemini >20 KB"); }
    buildDriftSeries(null, calls, metaWire, anchorMs, t, yMax, { mode: "server", xMin: xf, isProjectScoped: Boolean(scopeCtx?.isProjectScoped) }).forEach((ds) => series.push(ds));
    attachCapMarkLine(series, makeCapMarkLine(t, true)); return { series, legendData };
  }
  function buildWireScatterOption(b, tokens, cardW) {
    const wire = b?.wire_telemetry || {}, scopeCtx = resolveScopeCtx(b, lastDeps), { nonHsCount, scopedCalls: allCalls } = getScopedWireCalls(wire, scopeCtx, lastDeps);
    if (!nonHsCount) return { warmupCount: 0, opt: null, emptyMsg: "Warming up \u2014 0 samples collected" };
    if (!allCalls.length) return { warmupCount: 0, opt: null, emptyMsg: "0 repo-scoped samples" };
    let allMaxKb = 0, allMaxMs = 0; for (let i = 0; i < allCalls.length; i += 1) { const kb = callKb(allCalls[i]), ms = callMs(allCalls[i]); if (kb > allMaxKb) allMaxKb = kb; if (ms > allMaxMs) allMaxMs = ms; }
    const calls = filterActiveCalls(allCalls); if (!calls.length) return { warmupCount: 0, opt: null, emptyMsg: "No wire calls match active filters" };
    const t = readTokens(tokens), n = calls.length, symSz = n > 2000 ? 4 : (n > 500 ? 5.5 : 8.5), narrow = Number(cardW || 600) < 480, axisFont = readCss("--font-mono", "monospace");
    const anchorMs = resolveAnchorMs(wire, calls), visSel = visibleSelectedKeys(calls), metaWire = !scopeCtx.isProjectScoped ? wire : null, yAxis = buildLogYAxis(allMaxKb, t, axisFont), xMin = resolveMsFloor(allCalls, collectDriftExtraVals(metaWire));
    const { series, legendData } = visSel.length > 0 ? buildSelectedSeries(calls, t, symSz, visSel, anchorMs, metaWire, scopeCtx, yAxis.max, xMin) : buildDefaultSeries(calls, t, symSz, n >= 600, anchorMs, metaWire, scopeCtx, yAxis.max, xMin);
    const opt = {
      animation: false, independentXSpan: true, yUnit: "wire_kb", backgroundColor: "transparent",
      legend: { show: true, top: 2, right: 12, itemWidth: 8, itemHeight: 8, icon: "circle", selectedMode: false, textStyle: { color: t.sub, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont }, data: legendData },
      tooltip: { trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: sfs(12) }, formatter: (p) => buildWireTooltip(p?.data) },
      grid: { left: narrow ? 48 : 54, right: narrow ? 42 : 44, top: 34, bottom: 44, containLabel: false },
      xAxis: (() => { const xTgt = Math.max(10, allMaxMs * 1.15), xMax = xTgt > 1e6 ? Math.ceil(xTgt / 1e6) * 1e6 : ([10, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000, 1e6].find((s) => s >= xTgt) || 1e6), xTicks = getMsTicks(xMin).filter((v) => v >= xMin && v <= xMax), fmtX = V9.WireTime?.fmtMsTick || ((v) => { const n0 = fin(v, 0); return n0 >= 1000 ? `${Number((n0 / 1000).toFixed(1))}s` : (n0 <= 0 ? "0" : `${n0 < 1 ? Number(n0.toFixed(2)) : Math.round(n0)}ms`); }); return { type: "log", logBase: 10, name: "latency", nameLocation: "middle", nameGap: 24, min: xMin, max: xMax, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { lineStyle: { color: t.spine } }, axisTick: { show: false, customValues: xTicks }, axisLabel: { customValues: xTicks, color: t.muted, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont, hideOverlap: true, formatter: fmtX }, splitLine: { show: true, lineStyle: { color: t.grid, type: "dashed", opacity: 0.65 } } }; })(),
      yAxis, series,
    };
    return { warmupCount: n, opt, emptyMsg: "" };
  }
  function buildWireOption(b, tokens, cardW) {
    if (state.viewMode !== "time" || !V9.WireTime?.buildTimeSeriesOption) return buildWireScatterOption(b, tokens, cardW);
    const wire = b?.wire_telemetry || {}, scopeCtx = resolveScopeCtx(b, lastDeps), { nonHsCount, scopedCalls } = getScopedWireCalls(wire, scopeCtx, lastDeps);
    if (!nonHsCount || !scopedCalls.length) return { warmupCount: 0, opt: null, emptyMsg: !nonHsCount ? "Warming up \u2014 0 samples collected" : "0 repo-scoped samples" };
    const anchor = wire.anchor_ts ?? wire.window_anchor_ts, wireTime = scopeCtx.isProjectScoped ? { ...wire, window_calls: scopedCalls, recent_calls: scopedCalls, calls: scopedCalls, time_buckets: null, top_subtools: null, by_server: null, anchor_ts: anchor } : (wire.anchor_ts ? wire : { ...wire, anchor_ts: anchor });
    const activeCalls = filterActiveCalls(scopedCalls), visSel = visibleSelectedKeys(activeCalls), t = readTokens(tokens), colMeta = buildCallStatsMap(activeCalls, resolveAnchorMs(wireTime, activeCalls));
    if (Array.isArray(wireTime.top_subtools)) wireTime.top_subtools.forEach((r) => { const p = parseSubtoolParts(r?.subtool || r?.tool || "", r?.server || ""), k = `${p.server}:${p.subtool}`; if (r && (!colMeta.has(k) || r.gem_calls != null || r.gemini_calls != null)) colMeta.set(k, { ...(colMeta.get(k) || {}), server: p.server, subtool: p.subtool, gemCalls: fin(r.gem_calls ?? r.gemini_calls), ideCalls: fin(r.ide_calls ?? r.local_ide_calls) }); });
    const colorByKey = visSel.length ? assignCompareColors(Array.from(state.selectedSubtools), colMeta, t) : null;
    return V9.WireTime.buildTimeSeriesOption(wireTime, { ...state, timeRes: resolveWireTimeRes(wireTime).res, showCalls: state.showCalls, serverFilter: state.serverFilter, selectedKeys: visSel, colorByKey, isProjectScoped: scopeCtx.isProjectScoped }, t, cardW);
  }
  function clearWireLoadingStatus(doc, cardEl, scatterWrap) {
    (cardEl || doc)?.querySelectorAll?.(".v9-wire-loading-note").forEach?.((n) => { n.textContent = ""; n.hidden = true; n.remove?.(); });
    [doc?.getElementById?.("v9WireChart"), scatterWrap].forEach((el) => {
      if (!el) return;
      if (el.childNodes?.length) Array.from(el.childNodes).forEach((cn) => { if (cn?.nodeType === 3 && /loading wire calls/i.test(String(cn.textContent || ""))) { cn.textContent = ""; cn.remove?.(); } });
      else if (/loading wire calls/i.test(String(el.textContent || ""))) el.textContent = "";
    });
    const sub = doc?.getElementById?.("v9WireSub");
    if (sub && /loading wire calls/i.test(String(sub.textContent || ""))) sub.textContent = String(sub.textContent).replace(/\s*(?:\u00b7|\u2022)?\s*Loading wire calls\.{0,3}/gi, "").trim();
  }
  function disposeWireChart() {
    if (wireResizeOff) { wireResizeOff(); wireResizeOff = null; }
    if (wireChart) { try { if (!wireChart.isDisposed?.()) wireChart.dispose?.(); } catch (_e) {} wireChart = null; } wireHost = null;
  }
  function renderWireChart(b, tokens, cardW) {
    const doc = typeof document !== "undefined" ? document : null, host = doc?.getElementById?.("v9WireScatterWrap") || null;
    if (!b || host?.closest?.('[data-v9-below-fold="1"]')) return null;
    const winW = typeof window !== "undefined" ? Number(window.innerWidth || 1024) : 1024;
    const pkg = buildWireOption(b, tokens, cardW || Math.max(280, Math.round(host?.clientWidth || doc?.getElementById?.("v9ModelChart")?.clientWidth || (winW - 48))));
    if (!host) return pkg;
    if (!b?.wire_telemetry?.wire_deferred) clearWireLoadingStatus(doc, doc?.getElementById?.("v9WireCard"), host);
    if (!pkg.opt) { disposeWireChart(); host.innerHTML = `<div class="v9-warmup-box">${esc(pkg.emptyMsg || "Warming up \u2014 0 samples collected")}</div>`; return pkg; }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    const ec = typeof window !== "undefined" ? window.echarts : null, w = Math.round(host.clientWidth || 0), h = Math.round(host.clientHeight || 0);
    if (!ec?.init || host.closest?.("[hidden],.is-wlu-hidden") || w <= 0 || h <= 0) return pkg;
    if (!wireChart || wireHost !== host || wireChart.getDom?.() !== host || wireChart.isDisposed?.()) {
      disposeWireChart(); wireChart = ec.init(host, null, { renderer: "svg" }); wireHost = host;
      if (typeof window !== "undefined" && typeof window.ResizeObserver === "function") { const ro = new window.ResizeObserver(() => { if (wireChart && !wireChart.isDisposed?.() && host.clientWidth && host.clientHeight) wireChart.resize?.({ width: Math.round(host.clientWidth), height: Math.round(host.clientHeight) }); }); ro.observe(host); wireResizeOff = () => ro.disconnect(); }
    }
    if (Math.abs((wireChart.getWidth?.() || 0) - w) > 1 || Math.abs((wireChart.getHeight?.() || 0) - h) > 1) wireChart.resize?.({ width: w, height: h });
    wireChart.setOption?.(pkg.opt, true); return pkg;
  }
  const calcShareScaleMax = (rows) => { if (V9.CaliperBars?.computeTableScaleMax) return V9.CaliperBars.computeTableScaleMax(rows); let mx = 0; (rows || []).forEach((r) => { mx = Math.max(mx, fin(r?.share_pct ?? r?.sharePct), fin(r?.last_5h?.share_pct ?? r?.last5hPct), fin(r?.last_7d?.share_pct ?? r?.last7dPct)); }); return mx <= 50 ? 50 : (mx <= 75 ? 75 : 100); };
  const sortThHtml = (k, lbl, cls, innerHtml) => { const act = state.sortKey === k, aria = act ? (state.sortDir === "asc" ? "ascending" : "descending") : "none", chev = act ? (state.sortDir === "asc" ? "\u25B4" : "\u25BE") : "\u25B4\u25BE"; return `<th scope="col" class="${cls}" aria-sort="${aria}"><button type="button" class="v9-wire-sort-btn${act ? " is-active" : ""}" data-wire-sort="${k}"><span class="v9-th-lbl">${innerHtml || esc(lbl)}</span><span class="v9-wire-sort-chev" aria-hidden="true">${chev}</span></button></th>`; };
  const shareCellFallback = (r, scaleMax, col) => { const pct = fin(r.share_pct ?? r.sharePct, 0), w = Math.max(0, Math.min(100, (pct / Math.max(1, scaleMax)) * 100)).toFixed(1); return `<div class="v9-spk v9-spk-inline" title="${esc(`Share ${pct.toFixed(1)}%`)}"><span class="v9-spk-track"><span class="v9-spk-rail"><span class="v9-caret-fill v9-spk-fill" style="inline-size:${w}%;background:${safeCol(col)}"></span></span></span><span class="v9-spk-val v9-mono-num">${pct.toFixed(1)}%</span></div>`; };
  function renderWireSubtoolsHtml(rows, includeHead) {
    if (!Array.isArray(rows) || !rows.length) return "";
    const t = readTokens(), rowMap = new Map(rows.map((r) => [r.key, r])), visSel = Array.from(state.selectedSubtools).filter((k) => rowMap.has(k)), hasSel = visSel.length > 0, colMap = hasSel ? assignCompareColors(visSel, rowMap, t) : new Map(), scaleMax = calcShareScaleMax(rows);
    const shareTh = V9.WireTime?.buildShareHeaderHtml ? V9.WireTime.buildShareHeaderHtml({ sortKey: state.sortKey, sortDir: state.sortDir, scaleMax }) : sortThHtml("sharePct", scaleMax < 100 ? `Share % \u00b7 0\u2013${Math.round(scaleMax)}%` : "Share %", "num v9-wire-col-share");
    const ths = `${sortThHtml("subtool", "Sub-Tool", "v9-wire-col-tool")}${shareTh}${sortThHtml("calls", "Calls", "num v9-wire-col-calls")}${sortThHtml("p95Ms", "P50 / P95 ms", "num v9-wire-col-ms v9-col-prog-740")}${sortThHtml("p95Kb", "P50 / P95 KB", "num v9-wire-col-kb v9-col-prog-740")}${sortThHtml("gemUnder20Pct", "Gemini <20 KB", "num v9-wire-col-gem", '<span class="v9-wire-col-gem-pfx">Gemini </span>&lt;20 KB')}`;
    const body = rows.map((r) => {
      const key = r.key || `${r.server}:${r.subtool}`, isSel = state.selectedSubtools.has(key), isMixed = r.gemCalls > 0 && r.ideCalls > 0, isGemOnly = r.gemCalls > 0 && r.ideCalls === 0, selColor = isSel ? safeCol(colMap.get(key), isGemMeta(key, r) ? t.gemOk : t.ide) : "", dotCls = isMixed ? "is-mixed" : (isGemOnly ? "is-gemini" : "is-ide");
      const dotStyle = isSel ? `background:${selColor}` : (isMixed ? `background:linear-gradient(90deg,${safeCol(t.ide)} 50%,${safeCol(t.gemOk)} 50%)` : `background:${safeCol(isGemOnly ? t.gemOk : t.ide)}`), dotTitle = isMixed ? "Mixed: Antigravity IDE + Gemini Web & Cloud" : (isGemOnly ? "Gemini Web & Cloud" : "Antigravity IDE (no 20 KB cap)");
      const badge = isSel ? `<span class="v9-wire-cmp-badge" style="background:${selColor}" aria-hidden="true"></span>` : "", srvTag = r.server && r.server.toLowerCase() !== String(r.subtool || "").toLowerCase() ? `<span class="v9-wire-srv-tag">${esc(r.server)}</span>` : "", shareCol = isSel ? selColor : (r.gemCalls > r.ideCalls ? t.gemOk : t.ide);
      const shareCell = V9.WireTime?.buildShareSparkCellHtml ? V9.WireTime.buildShareSparkCellHtml(r, scaleMax, shareCol) : shareCellFallback(r, scaleMax, shareCol), msT = `P50: ${fmtMs(r.p50Ms)} ms \u00b7 P95: ${fmtMs(r.p95Ms)} ms \u00b7 Max: ${fmtMs(r.maxMs)} ms`, kbT = `P50: ${fin(r.p50Kb).toFixed(2)} KB \u00b7 P95: ${fin(r.p95Kb).toFixed(2)} KB \u00b7 Max: ${fin(r.maxKb).toFixed(2)} KB`;
      const over = Math.max(0, Number(r.gemOver20Count || 0)), pct = Number(r.gemUnder20Pct ?? 100), selAttrs = isSel ? ` data-selected="1" style="--wire-sel-color:${selColor}"` : "";
      const gemCell = r.gemCalls > 0 ? `<td class="num v9-wire-col-gem v9-mono-num ${over === 0 ? "is-ok" : (pct < 80 ? "is-fault" : "is-warn")}" title="${esc(`${fmtNum(Math.max(0, r.gemCalls - over))} / ${fmtNum(r.gemCalls)} Gemini calls <= 20 KB (${fmtNum(over)} over)`)}">${esc(over > 0 ? `${fmtPct(pct)} (${fmtNum(over)})` : fmtPct(pct))}</td>` : '<td class="num v9-wire-col-gem v9-mono-num is-muted" data-tone="muted" title="No 20 KB cap on local Antigravity IDE transport">\u2014</td>';
      return `<tr class="v9-wire-row${isSel ? " is-selected" : (hasSel ? " is-dim" : "")}" tabindex="0" data-wire-key="${esc(key)}" aria-selected="${isSel ? "true" : "false"}"${selAttrs}><td class="v9-wire-col-tool v9-wire-cell-tool" title="${esc(`${r.server}:${r.subtool} (${dotTitle})`)}"><span class="v9-wire-subtool-cell">${badge}<span class="v9-wire-dot ${dotCls}" style="${dotStyle}" title="${esc(dotTitle)}" aria-label="${esc(dotTitle)}"></span><span class="v9-wire-subtool-name">${esc(r.subtool)}</span>${srvTag}</span></td><td class="num v9-wire-col-share">${shareCell}</td><td class="num v9-wire-col-calls v9-mono-num">${fmtNum(r.calls)}</td><td class="num v9-wire-col-ms v9-col-prog-740 v9-mono-num" title="${esc(msT)}">${fmtMs(r.p50Ms)} / ${fmtMs(r.p95Ms)}</td><td class="num v9-wire-col-kb v9-col-prog-740 v9-mono-num" title="${esc(kbT)}">${fmtKbCell(r.p50Kb)} / ${fmtKbCell(r.p95Kb)}</td>${gemCell}</tr>`;
    }).join("");
    const legend = V9.WireTime?.buildFooterLegendHtml ? V9.WireTime.buildFooterLegendHtml(state.viewMode, t, { timePreset: state.timePreset, timeOverlay: state.timeOverlay, showCap: true, showTrails: state.showTrails !== false, showCalls: state.showCalls !== false })
      : `<div class="v9-table-footer-legend v9-wire-footer-legend" role="note" aria-label="Wire sub-tool legend"><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-ide" style="background:${safeCol(t.ide)}"></span>agy-praxis</span><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-gemini" style="background:${safeCol(t.gemOk)}"></span>agy-nexus &le;20 KB</span><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-gem-over" style="background:${safeCol(t.gemDanger)}"></span>agy-nexus &gt;20 KB</span><span class="v9-lg-item"><span class="v9-lg-sw v9-lg-m-ring" aria-hidden="true">M</span>server median &rarr; 7d &rarr; 5h</span><span class="v9-lg-item v9-lg-limit"><span class="v9-lg-sw is-limit-line"></span>20 KB Gemini cap</span></div>`;
    return `${includeHead ? '<div class="v9-wire-subtools-head">Top MCP Sub-Tools</div>' : ""}<table class="v9-table v9-wire-table v9-wire-subtools-table booktabs" data-v9-table="top_mcp_subtools"><thead><tr>${ths}</tr></thead><tbody>${body}</tbody></table>${legend}`;
  }
  const srvRank = (n) => { const s = String(n || "").toLowerCase(); return s === "agy-nexus" ? 0 : (s === "agy-praxis" ? 1 : (s.startsWith("agy-nexus") ? 2 : (s.startsWith("agy-praxis") ? 3 : 4))); };
  function collectServerPills(wire, allCalls) {
    const map = new Map();
    if (wire?.by_server && typeof wire.by_server === "object") Object.entries(wire.by_server).forEach(([srv, info]) => {
      const name = String(srv || "").trim(), calls = Number(info?.calls ?? info?.count ?? 0), g = Number(info?.gem_calls ?? info?.gemini_calls ?? 0), i = Number(info?.ide_calls ?? info?.local_ide_calls ?? 0); if (!name || calls <= 0) return;
      map.set(name.toLowerCase(), { name, calls, kb: info.kb != null ? Number(info.kb) : Number(info.bytes || 0) / 1024, isGemini: info?.transport ? info.transport === "gemini_cap" : (g > 0 ? g >= i : (i > 0 ? false : (/nexus/i.test(name) || classifyTransport(name) === "gemini_cap"))) });
    });
    if (!map.size) (allCalls || []).forEach((c) => { const srv = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "").server, k = srv.toLowerCase(), cur = map.get(k) || { name: srv, calls: 0, kb: 0, gem: 0, ide: 0 }; cur.calls += 1; cur.kb += callKb(c); if (classifyTransport(c.product || c.client || "") === "gemini_cap") cur.gem += 1; else cur.ide += 1; map.set(k, cur); });
    return Array.from(map.values()).map((s) => (s.isGemini !== undefined ? s : { name: s.name, calls: s.calls, kb: s.kb, isGemini: s.gem > s.ide || (/nexus/i.test(s.name) && s.ide === 0) })).sort((a, b) => (srvRank(a.name) - srvRank(b.name)) || (b.calls - a.calls) || (b.kb - a.kb) || a.name.localeCompare(b.name)).slice(0, 8);
  }
  function renderControlsFallback(servers, selN) {
    const seg = (a, v, l, act) => `<button type="button" class="v9-wire-seg-btn v9-speed-seg-btn${act ? " is-active active" : ""}" ${a}="${esc(v)}" aria-pressed="${act ? "true" : "false"}">${esc(l)}</button>`, srvF = state.serverFilter.trim().toLowerCase();
    const srv = `<div class="v9-wire-seg-group v9-wire-srv-seg v9-caret-seg" role="group" aria-label="MCP server filter">${seg("data-wire-server", "", "All", !srvF)}${servers.map((s) => seg("data-wire-server", s.name, s.name, srvF === s.name.toLowerCase())).join("")}</div>`;
    const calls = `<div class="v9-wire-seg-group v9-caret-seg" role="group" aria-label="Individual calls">${seg("data-wire-calls", "1", "Calls", state.showCalls)}${seg("data-wire-calls", "0", "Off", !state.showCalls)}</div>`, trails = state.viewMode !== "time" ? `<div class="v9-wire-seg-group v9-caret-seg" role="group" aria-label="Drift trajectories">${seg("data-wire-trails", "1", "Trajectories", state.showTrails)}${seg("data-wire-trails", "0", "Off", !state.showTrails)}</div>` : "";
    return `<div class="v9-speed-bridge-bar v9-wire-bridge-bar" role="toolbar" aria-label="Wire chart controls">${srv}${calls}${trails}${selN > 0 ? `<button type="button" class="v9-wire-clear-btn v9-speed-reset-btn" data-wire-clear="1">Clear (${fmtNum(selN)})</button>` : ""}</div>`;
  }
  function renderWireSchemaHtml(wire, scopeCtx, deps) {
    const hs = wire?.protocol_handshakes || {}, rowsIn = resolveScopedServers(wire, scopeCtx, deps), dedup = new Map();
    rowsIn.forEach((s) => {
      const name = srvKeyOf(s, deps) || "mcp", k = name.toLowerCase(), isWs = scopeCtx.isProjectScoped || isWsRow(s, deps), skb = Number((s?.schema_kb != null ? Number(s.schema_kb) : Number(s?.schema_bytes || 0) / 1024).toFixed(1));
      const wsHint = Array.isArray(s?.workspace_names) && s.workspace_names.length ? ` title="${esc(s.workspace_names.join(", "))}"` : "", prev = dedup.get(k);
      if (!prev || (isWs && !prev.isWs) || skb > prev.schemaKb) dedup.set(k, { name, isWs, scopeLabel: isWs ? "Workspace" : "Global", toolCount: Number(s?.tool_count || 0), schemaKb: skb, wsHint });
    });
    const norm = Array.from(dedup.values()), { rawCount, scopedCalls } = getScopedWireCalls(wire, scopeCtx, deps, rowsIn);
    if (!norm.length && !hs.global_mcp_summary && !hs.workspace_mcp_summary) return { html: "", scopedCalls, rawCallsCount: rawCount };
    const totalSrv = norm.length || Number((hs.global_mcp_summary?.server_count || 0) + (hs.workspace_mcp_summary?.server_count || 0));
    const gCnt = norm.length ? norm.filter((r) => !r.isWs).length : Number(hs.global_mcp_summary?.server_count || 0), wCnt = norm.length ? norm.filter((r) => r.isWs).length : Number(hs.workspace_mcp_summary?.server_count || 0);
    const totTools = norm.length ? norm.reduce((a, r) => a + r.toolCount, 0) : Number(hs.total_mcp_tools ?? hs.total_tools ?? 0), totKb = norm.length ? Number(norm.reduce((a, r) => a + r.schemaKb, 0).toFixed(1)) : Number(hs.total_mcp_schema_kb ?? hs.total_schema_kb ?? 0);
    const shown = state.serversExpanded ? [...norm].sort((a, b) => (b.schemaKb - a.schemaKb) || (b.toolCount - a.toolCount) || a.name.localeCompare(b.name)) : [];
    const btn = norm.length ? `<div class="v9-wire-loaded-actions"><button type="button" id="v9WireShowAllBtn" class="v9-ghost-btn v9-ghost-btn-sm" aria-expanded="${state.serversExpanded ? "true" : "false"}" aria-controls="v9WireServersWrap">${state.serversExpanded ? "Collapse" : `Show All ${fmtNum(totalSrv)}`}</button></div>` : "";
    const tbl = shown.length ? `<div id="v9WireServersWrap" class="va-table-wrap"><table class="va-data-table v9-wire-table"><thead><tr><th scope="col">Server</th><th scope="col">Scope</th><th scope="col" class="num">Tools</th><th scope="col" class="num">Schema KB</th></tr></thead><tbody>${shown.map((r) => `<tr><td${r.wsHint}>${esc(r.name)}</td><td>${esc(r.scopeLabel)}</td><td class="num">${fmtNum(r.toolCount)}</td><td class="num">${fmtKb(r.schemaKb, deps)}</td></tr>`).join("")}</tbody></table></div>` : "";
    return { html: `<div id="v9WireMeta" class="v9-wire-loaded-card"><div class="v9-wire-loaded-hdr"><div class="v9-wire-loaded-meta"><strong>Configured IDE MCP Servers</strong><span>${esc(`${fmtNum(totalSrv)} Servers \u00b7 ${fmtNum(gCnt)} Global \u00b7 ${fmtNum(wCnt)} Workspace \u00b7 ${fmtNum(totTools)} Tools \u00b7 ${fmtKb(totKb, deps)}`)}</span></div>${btn}</div>${tbl}</div>`, scopedCalls, rawCallsCount: rawCount };
  }
  function buildSubtitleText(wire, allCalls, activeCalls, scopeCtx, subtoolCount) {
    const filtered = Boolean(state.serverFilter), src = filtered ? activeCalls : allCalls;
    let gemN = 0, gemOver = 0, ideN = 0; src.forEach((c) => { if (classifyTransport(c.product || c.client || "") === "gemini_cap") { gemN += 1; if (isOver20(c)) gemOver += 1; } else ideN += 1; });
    const recTot = Number(wire?.total_recorded_calls || 0), useFull = !filtered && !scopeCtx.isProjectScoped && recTot > allCalls.length && (wire?.gemini_calls != null || wire?.local_ide_calls != null);
    if (useFull) { gemN = Number(wire.gemini_calls || 0); ideN = Number(wire.local_ide_calls || Math.max(0, recTot - gemN)); gemOver = Number(wire.gemini_over_20kb_calls ?? wire.gemini_over_20kb_count ?? (wire.gemini_compliance_pct != null ? Math.round(gemN * (1 - Number(wire.gemini_compliance_pct) / 100)) : (wire.gemini_under_20kb_pct != null ? Math.round(gemN * (1 - Number(wire.gemini_under_20kb_pct) / 100)) : 0))); }
    const tot = filtered ? activeCalls.length : (scopeCtx.isProjectScoped ? allCalls.length : Math.max(recTot, allCalls.length));
    if (tot === 0 && !subtoolCount) return scopeCtx.isProjectScoped ? "0 repo-scoped samples" : "Warming up \u2014 0 samples collected";
    const gemPctTxt = gemN > 0 ? fmtPct(((gemN - gemOver) / gemN) * 100) : "100%", srvTag = filtered ? ` \u00b7 ${state.serverFilter}` : "";
    const truncN = filtered ? activeCalls.length : Number(wire?.plotted_calls_count || allCalls.length || 0), trunc = !filtered && !scopeCtx.isProjectScoped && (wire?.truncated || useFull) && truncN > 0 && tot > truncN ? ` (${fmtNum(truncN)} plotted)` : "";
    return `${fmtNum(tot)} calls \u00b7 ${gemN > 0 ? `Gemini Web ${fmtNum(gemN)} (${gemPctTxt} \u226420 KB \u00b7 ${fmtNum(gemOver)} over)` : "Gemini Web 0"} \u00b7 Local IDE ${fmtNum(ideN)} (no 20 KB cap)${srvTag}${trunc}`;
  }
  const moveNode = (el, dest, ref) => { if (!el || !dest || el.parentElement === dest) return; el.parentElement?.removeChild?.(el); if (ref && dest.insertBefore) dest.insertBefore(el, ref); else dest.appendChild(el); };
  function setCardTitle(doc, titleEl, text) {
    if (!titleEl) return;
    const kids = Array.from(titleEl.children || []), infoBtn = kids.find((el) => el?.classList?.contains?.("v9-info-btn") || el?.getAttribute?.("data-plot-help") === "wire");
    if (!infoBtn) titleEl.textContent = text;
    else { let sp = kids.find((el) => el?.classList?.contains?.("v9-wire-title-text")); if (!sp && typeof doc.createElement === "function") { sp = doc.createElement("span"); sp.className = "v9-wire-title-text"; titleEl.textContent = ""; titleEl.appendChild(sp); titleEl.appendChild(infoBtn); } if (sp) sp.textContent = text; else { titleEl.textContent = text; titleEl.appendChild?.(infoBtn); } }
    V9.PlotHelp?.attach?.("wire", titleEl);
  }
  function ensureCardShell(doc, cardEl, titleEl, subEl, scatterWrap) {
    if (!cardEl || typeof doc.createElement !== "function") return { viewHost: null, ctrlHost: doc.getElementById("v9WireControlsHost") };
    cardEl.classList?.add?.("v9-wire-card");
    let head = titleEl?.closest?.(".v9-card-head") || cardEl.querySelector?.(".v9-card-head");
    if (!head && titleEl && cardEl.insertBefore) { head = doc.createElement("div"); head.className = "v9-card-head v9-speed-head v9-wire-head"; cardEl.insertBefore(head, titleEl); }
    if (head) {
      head.classList?.add?.("v9-speed-head", "v9-wire-head");
      if (!head.querySelector?.(".v9-wire-head-left")) { const l = doc.createElement("div"); l.className = "v9-wire-head-left"; if (head.insertBefore) head.insertBefore(l, titleEl?.parentElement === head ? titleEl : head.firstChild); else head.appendChild(l); moveNode(titleEl, l); moveNode(subEl, l); }
    }
    let viewHost = doc.getElementById("v9WireViewHost"); if (!viewHost && head) { viewHost = doc.createElement("div"); viewHost.id = "v9WireViewHost"; viewHost.className = "v9-wire-head-right"; head.appendChild(viewHost); }
    if (scatterWrap && !scatterWrap.closest?.(".v9-wire-plot-shell") && scatterWrap.parentElement?.insertBefore) { const sh = doc.createElement("div"); sh.className = "v9-wire-plot-shell"; scatterWrap.parentElement.insertBefore(sh, scatterWrap); moveNode(scatterWrap, sh); }
    let ctrlHost = doc.getElementById("v9WireControlsHost");
    if (!ctrlHost) { ctrlHost = doc.createElement("div"); ctrlHost.id = "v9WireControlsHost"; ctrlHost.className = "v9-wire-ctrl-slot"; const anc = doc.getElementById("v9WireFoot") || doc.getElementById("v9WireCallsDrawer") || doc.getElementById("v9WireClientHost"); if (anc?.parentElement === cardEl && cardEl.insertBefore) cardEl.insertBefore(ctrlHost, anc); else cardEl.appendChild(ctrlHost); }
    return { viewHost, ctrlHost };
  }
  function pruneSelectedForActiveFilters() {
    if (!lastBundle || !state.selectedSubtools.size) return;
    const keep = new Set(visibleSelectedKeys(filterActiveCalls(getScopedWireCalls(lastBundle.wire_telemetry || {}, resolveScopeCtx(lastBundle, lastDeps), lastDeps).scopedCalls)));
    state.selectedSubtools.forEach((k) => { if (!keep.has(k)) state.selectedSubtools.delete(k); });
  }
  function rerenderPreservingFocus(cardEl) {
    if (!lastBundle) return;
    const act = typeof document !== "undefined" ? document.activeElement : null; let tok = null;
    if (act && cardEl?.contains?.(act)) { for (const a of FOCUS_ATTRS) { const v = act.getAttribute?.(a); if (v != null) { tok = [a, v]; break; } } if (!tok && act.id === "v9WireShowAllBtn") tok = ["id", "v9WireShowAllBtn"]; }
    renderWireSection(lastBundle, lastDeps); if (!tok || !cardEl) return;
    const el = tok[0] === "id" ? cardEl.querySelector?.(`#${tok[1]}`) : Array.from(cardEl.querySelectorAll?.(`[${tok[0]}]`) || []).find((n) => n.getAttribute?.(tok[0]) === tok[1]);
    el?.focus?.({ preventScroll: true });
  }
  const toggleSubtoolKey = (key, cardEl) => { if (!key) return; if (state.selectedSubtools.has(key)) state.selectedSubtools.delete(key); else state.selectedSubtools.add(key); rerenderPreservingFocus(cardEl || (typeof document !== "undefined" ? document.getElementById("v9WireCard") : null)); };
  function bindCardEvents(cardEl) {
    if (!cardEl || boundCards?.has(cardEl) || typeof cardEl.addEventListener !== "function") return;
    boundCards?.add(cardEl);
    cardEl.addEventListener("click", (ev) => {
      const t = ev?.target; if (!t?.closest) return;
      const hit = (sel) => t.closest(sel), row = hit("tr[data-wire-key]"); let el;
      if (hit("#v9WireShowAllBtn")) state.serversExpanded = !state.serversExpanded;
      else if ((el = hit("[data-wire-view]"))) { const v = el.getAttribute("data-wire-view") === "time" ? "time" : "scatter"; if (state.viewMode === v) return; state.viewMode = v; }
      else if ((el = hit("[data-wire-server]"))) { const v = el.dataset?.wireServer ?? el.getAttribute("data-wire-server") ?? ""; if (!v) { if (!state.serverFilter) return; state.serverFilter = ""; } else state.serverFilter = state.serverFilter.toLowerCase() === v.toLowerCase() ? "" : v; pruneSelectedForActiveFilters(); }
      else if ((el = hit("[data-wire-calls]"))) { const next = (el.dataset?.wireCalls ?? el.getAttribute("data-wire-calls")) !== "0"; if (state.showCalls === next) return; state.showCalls = next; }
      else if ((el = hit("[data-wire-trails]"))) { const next = (el.dataset?.wireTrails ?? el.getAttribute("data-wire-trails")) !== "0"; if (state.showTrails === next) return; state.showTrails = next; }
      else if ((el = hit("[data-wire-overlay]"))) { const v = el.getAttribute("data-wire-overlay") || "p95_kb"; state.timeOverlay = OVERLAYS.has(v) ? v : "p95_kb"; }
      else if (hit("[data-wire-clear],.v9-wire-clear-btn")) state.selectedSubtools.clear();
      else if ((el = hit("[data-wire-sort]"))) { const k = el.getAttribute("data-wire-sort") || "calls"; state.sortDir = state.sortKey === k ? (state.sortDir === "asc" ? "desc" : "asc") : ((k === "subtool" || k === "gemUnder20Pct") ? "asc" : "desc"); state.sortKey = k; }
      else if (row) { toggleSubtoolKey(row.getAttribute("data-wire-key"), cardEl); return; }
      else return;
      rerenderPreservingFocus(cardEl);
    });
    cardEl.addEventListener("change", (ev) => {
      const t = ev?.target; if (!t?.closest) return;
      const pre = t.closest("[data-wire-preset]"), res = t.closest("[data-wire-res]");
      if (pre) { state.timePreset = TIME_PRESETS.has(pre.value) ? pre.value : "volume"; rerenderPreservingFocus(cardEl); }
      else if (res) { state.timeRes = String(res.value || "").trim(); rerenderPreservingFocus(cardEl); }
    });
    cardEl.addEventListener("keydown", (ev) => {
      if (ev?.key !== "Enter" && ev?.key !== " ") return;
      const row = ev?.target?.closest?.("tr[data-wire-key]"); if (row && !ev.target.closest("button")) { ev.preventDefault?.(); toggleSubtoolKey(row.getAttribute("data-wire-key"), cardEl); }
    });
  }
  const renderWireClientStripHtml = (wire) => `<div class="v9-wire-strip"><span class="v9-wire-hs-note va-meta-inline" title="${esc(`${wire?.protocol_handshakes?.calls || 0} calls \u00b7 ${fmtBytes(wire?.protocol_handshakes?.bytes || 0)} \u00b7 tools/list ${Number(wire?.protocol_handshakes?.tools_list_kb || 0).toFixed(1)} KB`)}">Handshakes excluded</span></div>`;
  function renderWireSection(b, deps) {
    lastBundle = b; lastDeps = deps || lastDeps;
    const doc = typeof document !== "undefined" ? document : null; if (!doc) return;
    const cardEl = doc.getElementById("v9WireCard"), titleEl = doc.getElementById("v9WireTitle"), subEl = doc.getElementById("v9WireSub");
    const scatterWrap = doc.getElementById("v9WireScatterWrap"), clientHost = doc.getElementById("v9WireClientHost"), callsHost = doc.getElementById("v9WireCallsHost"), callsDrawer = doc.getElementById("v9WireCallsDrawer");
    const wire = b?.wire_telemetry || {}, scopeCtx = resolveScopeCtx(b, lastDeps), scopeKey = scopeCtx.isProjectScoped ? `${String(b?.project_scope?.project_id || "")}|${String(b?.project_scope?.workspace_path || "")}` : "";
    if (state._scopeKey !== scopeKey) { state._scopeKey = scopeKey; state.selectedSubtools.clear(); state.serverFilter = ""; state.timeRes = ""; }
    setCardTitle(doc, titleEl, "MCP Wire Footprint");
    const { viewHost, ctrlHost } = ensureCardShell(doc, cardEl, titleEl, subEl, scatterWrap);
    if (viewHost) viewHost.innerHTML = V9.WireTime?.buildHeaderSwitcherHtml ? V9.WireTime.buildHeaderSwitcherHtml(state.viewMode) : "";
    const schemaRes = renderWireSchemaHtml(wire, scopeCtx, lastDeps), allCalls = (Array.isArray(schemaRes.scopedCalls) ? schemaRes.scopedCalls : extractRawCalls(wire)).filter((c) => c && !isHandshakeCall(c, lastDeps));
    const activeCalls = filterActiveCalls(allCalls), visSel = visibleSelectedKeys(activeCalls), serverList = collectServerPills(scopeCtx.isProjectScoped ? null : wire, allCalls), resInfo = resolveWireTimeRes(scopeCtx.isProjectScoped ? { time_buckets: null } : wire);
    if (ctrlHost) ctrlHost.innerHTML = V9.WireTime?.buildBridgeToolbarHtml ? V9.WireTime.buildBridgeToolbarHtml({ viewMode: state.viewMode, timePreset: state.timePreset, timeRes: resInfo.res, availableRes: resInfo.avail, timeOverlay: state.timeOverlay, serverFilter: state.serverFilter, servers: serverList, selectedKeys: visSel, showCalls: state.showCalls, showTrails: state.showTrails }) : renderControlsFallback(serverList, visSel.length);
    if (cardEl) bindCardEvents(cardEl);
    else if (clientHost && !boundHosts?.has(clientHost) && typeof clientHost.addEventListener === "function") { boundHosts?.add(clientHost); clientHost.addEventListener("click", (ev) => { if (ev?.target?.closest?.("#v9WireShowAllBtn")) { state.serversExpanded = !state.serversExpanded; if (lastBundle) renderWireSection(lastBundle, lastDeps); } }); }
    if (!wire?.wire_deferred) clearWireLoadingStatus(doc, cardEl, scatterWrap);
    if (V9.Charts?.renderWireChart) V9.Charts.renderWireChart(b); else renderWireChart(b);
    const subtools = aggregateTopSubtools(!scopeCtx.isProjectScoped && !state.serverFilter ? wire : null, activeCalls, scopeCtx);
    if (subEl) subEl.textContent = buildSubtitleText(wire, allCalls, activeCalls, scopeCtx, subtools.length);
    if (clientHost) clientHost.innerHTML = `${renderWireClientStripHtml(wire)}${schemaRes.html}`;
    if (callsDrawer) {
      const sumEl = callsDrawer.querySelector?.("summary"); if (sumEl) sumEl.textContent = subtools.length ? `Top MCP Sub-Tools (${subtools.length})` : "Top MCP Sub-Tools"; callsDrawer.hidden = !subtools.length;
      if (!subtools.length) { callsDrawer.open = false; if (callsDrawer.style) callsDrawer.style.display = "none"; callsDrawer.classList?.add("hidden"); callsDrawer.setAttribute?.("hidden", ""); }
      else { if (callsDrawer.style) callsDrawer.style.display = ""; callsDrawer.classList?.remove("hidden"); callsDrawer.removeAttribute?.("hidden"); if (sumEl && !callsDrawer._wireUserBound && typeof sumEl.addEventListener === "function") { callsDrawer._wireUserBound = true; sumEl.addEventListener("click", () => { if (callsDrawer.dataset) callsDrawer.dataset.userToggled = "1"; }); } if (!callsDrawer.dataset?.userToggled) callsDrawer.open = true; }
    }
    if (callsHost) { callsHost.setAttribute?.("aria-label", "Top MCP Sub-Tools"); callsHost.innerHTML = renderWireSubtoolsHtml(subtools, !callsDrawer); }
  }
  const getState = () => ({ ...state, selectedSubtools: new Set(state.selectedSubtools) });
  function resetState() { Object.assign(state, { viewMode: "scatter", timePreset: "volume", timeRes: "", timeOverlay: "p95_kb", showCalls: true, showTrails: true, serverFilter: "", sortKey: "calls", sortDir: "desc", serversExpanded: false, _scopeKey: "" }); state.selectedSubtools.clear(); }
  const api = { classifyTransport, parseSubtoolParts, resolveAnchorMs, aggregateTopSubtools, buildWireScatterOption, buildWireOption, renderWireChart, renderWireSubtoolsHtml, renderWireSection, getState, resetState };
  V9.WireCard = api;
  if (root.V9 && root.V9 !== V9) root.V9.WireCard = api;
  else if (!root.V9) root.V9 = V9;
})(typeof window !== "undefined" ? window : globalThis);
