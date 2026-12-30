/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Option 1 MCP Wire Footprint Card, Scatter, Filters & Comparison Table */
((root) => {
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const HS_WIRE_RE = /^(?:\[rpc:)?(?:prompts\/list|resources\/list|tools\/list|initialize|notifications\/|ping(?=$|[\]\s:]))/i;
  const LOCAL_IDE_RE = /antigravity|\bide\b|praxis|polyglot|dashboard/i, GEMINI_CAP_RE = /gemini|cloud|mobile|web/i;
  const VALID_COL_RE = /^(#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+(?:\s*,\s*(?:#[0-9a-fA-F]{3,8}|var\(--[a-zA-Z0-9_-]+\)))?\)|rgba?\([0-9.,\s%]+\)|hsla?\([0-9.,\s%]+\))$/;
  const state = { transportFilter: "all", serverFilter: "", selectedSubtools: new Set(), sortKey: "calls", sortDir: "desc", scaleMode: "auto", serversExpanded: false };
  let lastBundle = null, lastDeps = null, wireChart = null, wireHost = null, wireResizeOff = null;
  const boundCards = typeof WeakSet === "function" ? new WeakSet() : null, boundHosts = typeof WeakSet === "function" ? new WeakSet() : null;

  const esc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(Number(n || 0)).toLocaleString("en-US"));
  const fmtBytes = (b) => { if (typeof V9.fmtBytes === "function") return V9.fmtBytes(b); const v = Number(b || 0); return v >= 1048576 ? `${(v / 1048576).toFixed(1)} MB` : (v >= 1024 ? `${(v / 1024).toFixed(1)} KB` : `${Math.round(v)} B`); };
  const fmtKb = (kb, deps) => (deps?.fmtKb ? deps.fmtKb(kb) : `${Number(kb || 0).toFixed(1)} KB`);
  const fmtVol = (kb) => (Number(kb || 0) >= 1024 ? `${(Number(kb) / 1024).toFixed(1)} MB` : `${Number(kb || 0).toFixed(1)} KB`);
  const fmtCompact = (n) => { const v = Number(n || 0); return v >= 1000 ? `${(v / 1000).toFixed(1).replace(/\.0$/, "")}k` : String(Math.round(v)); };
  const fin = (v, fb = 0) => { const n = Number(v ?? fb); return Number.isFinite(n) ? n : fb; };
  const fmtMs = (v) => { const n = fin(v); return n > 0 && n < 10 && n % 1 !== 0 ? n.toFixed(1) : String(Math.round(n)); };
  const fmtKbCell = (v) => { const n = fin(v); return n >= 100 ? n.toFixed(0) : (n >= 10 ? n.toFixed(1) : n.toFixed(2).replace(/\.00$/, ".0")); };
  const fmtPct = (v) => `${Number(v ?? 100).toFixed(1).replace(/\.0$/, "")}%`;
  const safeCol = (c, fb = "#2563EB") => (typeof c === "string" && VALID_COL_RE.test(c.trim()) ? c.trim() : fb);
  const sfs = (px) => (V9.UiShared?.scaleFontPx ? V9.UiShared.scaleFontPx(px, 11) : Math.max(11, Math.round(px)));
  const readCss = (k, fb) => (typeof V9.cssVar === "function" ? V9.cssVar(k, fb) : fb);
  const isDarkTheme = () => String((typeof document !== "undefined" && (document?.documentElement?.dataset?.theme || document?.documentElement?.getAttribute?.("data-theme"))) || V9.state?.theme || "").startsWith("dark");
  const callKb = (c) => { const n = Number(c?.kb ?? c?.bytes_kb ?? (c?.bytes != null ? Number(c.bytes) / 1024 : 0)); return Number.isFinite(n) ? Math.max(0, n) : 0; };
  const callMs = (c) => { const n = Number(c?.duration_ms ?? c?.ms ?? 0); return Number.isFinite(n) ? Math.max(0, n) : 0; };
  const isOver20 = (c, kb = callKb(c)) => kb > 20 || c?.under_20kb_budget === false;
  const extractRawCalls = (w) => (Array.isArray(w?.window_calls) && w.window_calls.length ? w.window_calls : (Array.isArray(w?.recent_calls) && w.recent_calls.length ? w.recent_calls : (Array.isArray(w?.calls) ? w.calls : [])));
  const isWsRow = (s, deps) => (deps?.isWorkspaceMcpRow ? deps.isWorkspaceMcpRow(s) : Boolean(s && String(s.scope || "").toLowerCase() === "workspace"));
  const srvKeyOf = (s, deps) => (deps?.srvKeyOf ? deps.srvKeyOf(s) : String((s && (s.server || s.name || s.key)) || "").trim());
  function classifyTransport(product) {
    const s = String(product || "").trim().toLowerCase();
    if (!s || LOCAL_IDE_RE.test(s)) return "local_ide";
    return GEMINI_CAP_RE.test(s) ? "gemini_cap" : "local_ide";
  }
  function parseSubtoolParts(rawTool, rawServer) {
    const t = String(rawTool || "").trim(), s0 = String(rawServer || "").trim();
    if (t.startsWith("mcp_")) {
      const rest = t.slice(4), idx = rest.indexOf("_");
      if (idx > 0 && idx < rest.length - 1) return { server: s0 || rest.slice(0, idx), subtool: rest.slice(idx + 1) };
    }
    if (/^(?:praxis|polyglot)_/i.test(t)) return { server: s0 || "agy-praxis", subtool: t };
    return { server: s0 || "agy-nexus", subtool: t || s0 || "call" };
  }
  function pctLinear(sorted, p) {
    const n = sorted.length;
    if (!n) return 0;
    if (n === 1) return sorted[0];
    const idx = (n - 1) * p, lo = Math.floor(idx), hi = Math.ceil(idx);
    return lo === hi ? sorted[lo] : sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
  }
  function isHandshakeCall(c, deps) {
    if (deps?.isHandshakeWireCall) return deps.isHandshakeWireCall(c);
    if (!c || typeof c !== "object") return true;
    return [c.rpc, c.tool, c.method, c.server].some((v) => { const r = String(v == null ? "" : v).trim(); return r === "-" || HS_WIRE_RE.test(r); });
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
    const wsNames = new Set(scopeCtx.wsServerKeys || []);
    (scopedServers || []).forEach((s) => { const k = srvKeyOf(s, deps).toLowerCase(); if (k) wsNames.add(k); });
    if (!wsNames.size && !scopeCtx.tokens?.size) return [];
    return nonHs.filter((c) => {
      const pid = String(c.project_id || "").trim().toLowerCase(), ws = String(c.workspace_path || c.workspace || "").trim().replace(/\/+$/, "").toLowerCase(), base = ws ? ws.split("/").pop() : "";
      if ((pid && scopeCtx.tokens.has(pid)) || (ws && scopeCtx.tokens.has(ws)) || (base && scopeCtx.tokens.has(base))) return true;
      if (pid || ws) return false;
      const srv = String(c.server || c.mcp_server || "").trim().toLowerCase();
      return srv ? wsNames.has(srv) : Array.from(wsNames).some((nm) => String(c.tool || c.rpc || "").toLowerCase().includes(nm));
    });
  }
  function resolveScopedServers(wire, scopeCtx, deps) {
    const hs = wire?.protocol_handshakes || {}, raw = [hs.mcp_servers, wire?.mcp_servers, hs.schema_servers, wire?.schema_servers].find(Array.isArray) || [];
    const scoped = scopeCtx.active ? (deps?.collectScopedServers ? deps.collectScopedServers(raw, scopeCtx) : raw) : raw;
    return scopeCtx.isProjectScoped ? scoped.filter((s) => isWsRow(s, deps)) : scoped;
  }
  function getScopedWireCalls(wire, scopeCtx, deps, rowsIn) {
    const raw = extractRawCalls(wire), nonHs = raw.filter((c) => c && !isHandshakeCall(c, deps));
    if (!scopeCtx?.isProjectScoped) return { rawCount: raw.length, nonHsCount: nonHs.length, scopedCalls: nonHs };
    return { rawCount: raw.length, nonHsCount: nonHs.length, scopedCalls: filterScopedCalls(nonHs, scopeCtx, rowsIn || resolveScopedServers(wire, scopeCtx, deps), deps) };
  }
  function readTokens(inTok) {
    const d = isDarkTheme(), b = inTok || (V9.Charts?.readThemeTokens ? V9.Charts.readThemeTokens() : {});
    const ide = b.chart1 || readCss("--v9-chart-1", d ? "#60A5FA" : "#2563EB"), gemOk = b.ok || readCss("--status-ok", d ? "#34D399" : "#059669");
    const amber = readCss("--status-warn", d ? "#FBBF24" : "#D97706"), plum = b.chart3 || readCss("--v9-chart-3", d ? "#A78BFA" : "#7C3AED"), sky = d ? "#38BDF8" : "#0284C7";
    return {
      text: b.text || readCss("--text-primary", d ? "#F1F5F9" : "#0F172A"), sub: b.sub || readCss("--text-secondary", d ? "#CBD5E1" : "#334155"),
      muted: b.muted || readCss("--text-muted", d ? "#94A3B8" : "#475569"), grid: b.grid || readCss("--border-hairline", d ? "#1E293B" : "#E2E8F0"),
      spine: b.spine || readCss("--border-strong", d ? "#334155" : "#CBD5E1"), elev: b.elev || readCss("--bg-elevated", d ? "#1E293B" : "#F8FAFC"),
      surface: b.surface || readCss("--bg-surface", d ? "#0F172A" : "#FFFFFF"), ide, gemOk, gemDanger: b.danger || readCss("--status-danger", d ? "#F87171" : "#DC2626"),
      amber, plum, sky, comparePool: [ide, gemOk, amber, plum, sky, d ? "#F472B6" : "#BE185D"],
    };
  }
  function buildCallStatsMap(scopedCalls) {
    const acc = new Map(), out = new Map();
    (scopedCalls || []).forEach((c) => {
      if (!c) return;
      const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""), key = `${p.server}:${p.subtool}`;
      const kb = callKb(c), ms = callMs(c), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap";
      const overCap = isGem && isOver20(c, kb), u20 = !isOver20(c, kb);
      let g = acc.get(key);
      if (!g) { g = { server: p.server, subtool: p.subtool, key, msArr: [], kbArr: [], msSum: 0, kbSum: 0, gemCalls: 0, ideCalls: 0, gemOver: 0, u20: 0 }; acc.set(key, g); }
      g.msArr.push(ms); g.kbArr.push(kb); g.msSum += ms; g.kbSum += kb; g.u20 += u20 ? 1 : 0;
      if (isGem) { g.gemCalls += 1; if (overCap) g.gemOver += 1; } else g.ideCalls += 1;
    });
    acc.forEach((g, key) => {
      const n = g.msArr.length || 1, tr = g.gemCalls > g.ideCalls ? "gemini_cap" : "local_ide";
      g.msArr.sort((a, b) => a - b); g.kbArr.sort((a, b) => a - b);
      out.set(key, {
        server: g.server, subtool: g.subtool, key, transport: tr, product: tr === "gemini_cap" ? "Gemini Web & Cloud" : "Antigravity IDE",
        calls: n, gemCalls: g.gemCalls, ideCalls: g.ideCalls, avgMs: g.msSum / n, p50Ms: pctLinear(g.msArr, 0.5), p95Ms: pctLinear(g.msArr, 0.95), maxMs: g.msArr[n - 1] || 0,
        avgKb: g.kbSum / n, p50Kb: pctLinear(g.kbArr, 0.5), p95Kb: pctLinear(g.kbArr, 0.95), maxKb: g.kbArr[n - 1] || 0,
        under20Pct: (g.u20 / n) * 100, gemUnder20Pct: g.gemCalls > 0 ? ((g.gemCalls - g.gemOver) / g.gemCalls) * 100 : null, gemOver20Count: g.gemOver,
      });
    });
    return out;
  }
  function sortSubtoolRows(rows) {
    const k = state.sortKey || "calls", dir = state.sortDir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      if (k === "subtool") return dir * a.subtool.localeCompare(b.subtool) || a.server.localeCompare(b.server);
      if (k === "gemUnder20Pct") {
        const ag = a.gemCalls > 0, bg = b.gemCalls > 0;
        if (ag !== bg) return ag ? -1 : 1;
        return !ag ? (b.calls - a.calls) || a.subtool.localeCompare(b.subtool) : dir * ((a.gemUnder20Pct ?? 100) - (b.gemUnder20Pct ?? 100)) || (b.gemOver20Count - a.gemOver20Count) || (b.calls - a.calls);
      }
      if (k === "p95Ms") return dir * (a.p95Ms - b.p95Ms) || dir * (a.p50Ms - b.p50Ms) || (b.calls - a.calls);
      if (k === "p95Kb") return dir * (a.p95Kb - b.p95Kb) || dir * (a.p50Kb - b.p50Kb) || (b.calls - a.calls);
      return dir * (a.calls - b.calls) || (b.p95Kb - a.p95Kb) || a.subtool.localeCompare(b.subtool);
    });
  }
  function aggregateTopSubtools(wire, scopedCalls, scopeCtx) {
    const statsMap = buildCallStatsMap(scopedCalls), pre = Array.isArray(wire?.top_subtools) ? wire.top_subtools : [];
    const usePre = !scopeCtx?.isProjectScoped && pre.length > 0;
    const rows = usePre ? pre.filter((r) => r && !isHandshakeCall({ tool: r.subtool || r.tool, server: r.server })).map((r) => {
      const p = parseSubtoolParts(r.subtool || r.tool || "", r.server || ""), key = `${p.server}:${p.subtool}`, fb = statsMap.get(key);
      const calls = Math.max(1, Number(r.calls ?? r.count ?? fb?.calls ?? 1)), avgKb = Number(r.avg_kb ?? r.kb ?? (r.bytes != null ? Number(r.bytes) / 1024 / calls : fb?.avgKb ?? 0));
      const avgMs = Number(r.avg_ms ?? r.duration_ms ?? r.ms ?? fb?.avgMs ?? 0), rawProd = r.product || fb?.product || "Antigravity IDE", tr = classifyTransport(rawProd);
      const hasGem = r.gemini_calls != null || r.gem_calls != null || r.gemCalls != null;
      const gemCalls = hasGem ? Number(r.gemini_calls ?? r.gem_calls ?? r.gemCalls ?? 0) : (fb ? fb.gemCalls : (tr === "gemini_cap" ? calls : 0));
      const ideCalls = r.ide_calls != null || r.local_ide_calls != null ? Number(r.ide_calls ?? r.local_ide_calls) : (fb ? fb.ideCalls : Math.max(0, calls - gemCalls));
      const rawGemPct = r.gemini_under_20kb_pct ?? r.gem_under_20kb_pct ?? r.gemUnder20Pct ?? (tr === "gemini_cap" && !hasGem && !fb ? r.under_20kb_pct : undefined);
      const rawGemOver = r.gemini_over_20kb_count ?? r.gem_over_20_count ?? r.gemOver20Count;
      const gemOver20Count = rawGemOver != null ? Number(rawGemOver) : (fb ? fb.gemOver20Count : (gemCalls > 0 && rawGemPct != null ? Math.round(gemCalls * (1 - Number(rawGemPct) / 100)) : 0));
      const gemUnder20Pct = gemCalls > 0 ? (rawGemPct != null ? Number(rawGemPct) : (fb?.gemUnder20Pct != null ? fb.gemUnder20Pct : ((gemCalls - gemOver20Count) / gemCalls) * 100)) : null;
      return {
        server: p.server, subtool: p.subtool, key, product: rawProd, transport: gemCalls > ideCalls ? "gemini_cap" : tr, calls, gemCalls, ideCalls, avgMs,
        p50Ms: Number(r.p50_ms ?? r.p50Ms ?? fb?.p50Ms ?? avgMs), p95Ms: Number(r.p95_ms ?? r.p95Ms ?? fb?.p95Ms ?? Number(r.max_ms ?? avgMs)), maxMs: Number(r.max_ms ?? r.maxMs ?? fb?.maxMs ?? avgMs),
        avgKb, p50Kb: Number(r.p50_kb ?? r.p50Kb ?? fb?.p50Kb ?? avgKb), p95Kb: Number(r.p95_kb ?? r.p95Kb ?? fb?.p95Kb ?? Number(r.max_kb ?? avgKb)), maxKb: Number(r.max_kb ?? r.maxKb ?? fb?.maxKb ?? avgKb),
        under20Pct: Number(r.under_20kb_pct ?? fb?.under20Pct ?? (r.under_20kb_budget === false ? 0 : 100)), gemUnder20Pct, gemOver20Count,
      };
    }) : Array.from(statsMap.values());
    const sorted = sortSubtoolRows(rows), top = sorted.slice(0, 12);
    if (state.selectedSubtools.size > 0) {
      const seen = new Set(top.map((r) => r.key));
      sorted.forEach((r) => { if (state.selectedSubtools.has(r.key) && !seen.has(r.key)) { top.push(r); seen.add(r.key); } });
    }
    return top;
  }
  function visibleSelectedKeys(calls) {
    if (!state.selectedSubtools.size) return [];
    const present = new Set();
    (calls || []).forEach((c) => { const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""); present.add(`${p.server}:${p.subtool}`); });
    return Array.from(state.selectedSubtools).filter((k) => present.has(k));
  }
  function assignCompareColors(selectedKeys, callsByKey, t) {
    const map = new Map(), used = new Set(), pool = t.comparePool || [t.ide, t.gemOk, t.amber, t.plum, t.sky];
    selectedKeys.filter((k) => callsByKey.has(k)).forEach((key, idx) => {
      const meta = callsByKey.get(key), pref = meta && meta.gemCalls > meta.ideCalls ? t.gemOk : t.ide;
      let col = !used.has(pref) ? pref : (pool.find((c) => !used.has(c)) || pool[idx % pool.length]);
      if (idx === 0 && meta) col = pref;
      used.add(col); map.set(key, col);
    });
    return map;
  }
  function attachCapMarkLine(series, capLine) {
    const target = capLine && series.find((s) => Array.isArray(s.data) && s.data.length > 0);
    if (target) target.markLine = capLine;
  }
  function computeYScale(yRaw) {
    if (typeof window !== "undefined" && window.QuietSvgLayout?.niceScale125) return window.QuietSvgLayout.niceScale125(0, yRaw, { targetTicks: 7, includeZero: true });
    const base = yRaw / 6, pow = 10 ** Math.floor(Math.log10(base || 1)), f = base / pow, step = (f > 5 ? 10 : f > 2 ? 5 : f > 1 ? 2 : 1) * pow;
    return { max: Number((Math.ceil(yRaw / step - 1e-9) * step).toFixed(10)), step: Number(step.toFixed(10)) };
  }

  const makeCapMarkLine = (t, showCap) => (!showCap ? null : {
    silent: true, symbol: "none", lineStyle: { color: t.gemDanger, type: "dashed", width: 1.4 },
    data: [{ yAxis: 20, label: { formatter: "20 KB Gemini cap", position: "insideEndTop", distance: 6, color: t.gemDanger, fontSize: sfs(11), fontWeight: 600, backgroundColor: t.surface, borderColor: t.gemDanger, borderWidth: 1, padding: [2, 6], borderRadius: 3, textBorderColor: t.surface, textBorderWidth: 3 } }],
  });
  function filterActiveCalls(allCalls) {
    const srvF = state.serverFilter.trim().toLowerCase(), trF = state.transportFilter;
    return allCalls.filter((c) => {
      if (srvF && parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "").server.toLowerCase() !== srvF) return false;
      return trF === "all" || classifyTransport(c.product || c.client || "") === trF;
    });
  }
  function buildWireTooltip(d) {
    const v = Array.isArray(d) ? d : (Array.isArray(d?.value) ? d.value : [1, 0]);
    if (d?.isMedian) {
      const gemLine = d.gemCalls > 0 ? `<br>Gemini &le;20 KB: ${fmtPct(d.gemPct)} (${fmtNum(d.gemOver)} over of ${fmtNum(d.gemCalls)})` : "<br>Local IDE transport (no 20 KB cap)";
      return `<strong>M &middot; ${esc(d.tool)}</strong> (${esc(d.server)})<br>${fmtNum(d.calls)} calls<br>Latency P50 ${fmtMs(d.p50Ms)} ms &middot; P95 ${fmtMs(d.p95Ms)} ms &middot; Max ${fmtMs(d.maxMs)} ms<br>Payload P50 ${fin(d.p50Kb).toFixed(2)} KB &middot; P95 ${fin(d.p95Kb).toFixed(2)} KB &middot; Max ${fin(d.maxKb).toFixed(2)} KB${gemLine}`;
    }
    return `<strong>${esc(d?.tool || v[3] || "rpc")}</strong><br>${esc(d?.product || v[4] || "MCP Client")}${d?.overCap ? " &middot; Over 20 KB Gemini cap" : ""}<br>${fin(v[1]).toFixed(2)} KB &middot; ${Math.round(fin(d?.rawMs ?? v[2] ?? v[0]))} ms`;
  }
  function buildSelectedSeries(calls, allMaxKb, t, symSz, selKeys) {
    const selSet = new Set(selKeys), bgPts = [], groups = new Map(), statsMap = new Map();
    let selMaxKb = 0;
    calls.forEach((c) => {
      const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""), key = `${p.server}:${p.subtool}`;
      const r0 = callMs(c), ms = Math.max(1, r0 || 1), kb = callKb(c), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap";
      const overCap = isGem && isOver20(c, kb), pt = { value: [ms, kb, r0], tool: p.subtool, product: isGem ? "Gemini Web / Cloud" : "Antigravity IDE", overCap };
      if (!selSet.has(key)) { bgPts.push(pt); return; }
      if (kb > selMaxKb) selMaxKb = kb;
      if (!groups.has(key)) { groups.set(key, []); statsMap.set(key, { server: p.server, subtool: p.subtool, ms: [], kb: [], gemCalls: 0, ideCalls: 0, gemOver: 0 }); }
      groups.get(key).push(overCap ? { ...pt, itemStyle: { borderColor: t.gemDanger, borderWidth: 1.4 } } : pt);
      const st = statsMap.get(key); st.ms.push(r0); st.kb.push(kb); if (isGem) { st.gemCalls += 1; if (overCap) st.gemOver += 1; } else st.ideCalls += 1;
    });
    const colMap = assignCompareColors(selKeys, statsMap, t), showCap = state.transportFilter !== "local_ide" && (selMaxKb >= 14 || state.transportFilter === "gemini_cap");
    const yRaw = state.scaleMode === "full" ? Math.max(showCap ? 22 : 1, Math.ceil(allMaxKb * 1.15)) : Math.max(showCap ? 26 : 1, Math.ceil((selMaxKb || allMaxKb) * 1.25));
    const capLine = makeCapMarkLine(t, showCap), medianPts = [], legendData = [];
    const series = [{ name: "Other calls", type: "scatter", symbolSize: Math.max(3, symSz - 1), large: bgPts.length >= 600, largeThreshold: 600, progressive: 0, itemStyle: { color: t.muted, opacity: 0.12 }, silent: true, tooltip: { show: false }, z: 1, data: bgPts }];
    selKeys.forEach((key) => {
      const pts = groups.get(key), st = statsMap.get(key), col = colMap.get(key) || t.ide;
      if (!pts?.length || !st) return;
      st.ms.sort((a, b) => a - b); st.kb.sort((a, b) => a - b);
      const p50Ms = pctLinear(st.ms, 0.5), p50Kb = pctLinear(st.kb, 0.5);
      legendData.push(st.subtool);
      series.push({ name: st.subtool, type: "scatter", symbolSize: Math.max(symSz + 1.5, 6), large: false, z: 5, itemStyle: { color: col, opacity: 0.9 }, data: pts });
      medianPts.push({
        value: [Math.max(1, p50Ms), p50Kb, p50Ms], isMedian: true, tool: st.subtool, server: st.server, calls: pts.length,
        p50Ms, p95Ms: pctLinear(st.ms, 0.95), maxMs: st.ms[st.ms.length - 1] || 0, p50Kb, p95Kb: pctLinear(st.kb, 0.95), maxKb: st.kb[st.kb.length - 1] || 0,
        gemCalls: st.gemCalls, gemOver: st.gemOver, gemPct: st.gemCalls > 0 ? ((st.gemCalls - st.gemOver) / st.gemCalls) * 100 : null,
        itemStyle: { color: t.surface, borderColor: col, borderWidth: 2.2 }, label: { show: true, formatter: "M", color: col, fontWeight: 700, fontSize: 10, position: "inside" },
      });
    });
    if (medianPts.length) series.push({ name: "Median", type: "scatter", symbol: "circle", symbolSize: 20, z: 6, data: medianPts });
    attachCapMarkLine(series, capLine);
    return { series, legendData, yRaw };
  }
  function buildDefaultSeries(calls, allMaxKb, t, symSz, isLarge) {
    const idePts = [], gemOkPts = [], gemOverPts = [];
    let maxKb = 0, gemMaxKb = 0;
    for (let i = 0; i < calls.length; i += 1) {
      const c = calls[i], rawMs = callMs(c), ms = Math.max(1, rawMs || 1), kb = callKb(c), isGem = classifyTransport(c.product || c.client || "") === "gemini_cap";
      if (kb > maxKb) maxKb = kb;
      const pt = { value: [ms, kb, rawMs], tool: c.tool || c.rpc || "rpc", product: isGem ? "Gemini Web / Cloud" : "Antigravity IDE" };
      if (isGem) { if (kb > gemMaxKb) gemMaxKb = kb; if (isOver20(c, kb)) gemOverPts.push({ ...pt, overCap: true }); else gemOkPts.push(pt); }
      else idePts.push(pt);
    }
    const trF = state.transportFilter, showCap = trF !== "local_ide" && (trF === "gemini_cap" || maxKb >= 14), capLine = makeCapMarkLine(t, showCap);
    const yRaw = state.scaleMode === "full" ? (showCap ? Math.max(22, Math.ceil(allMaxKb * 1.15)) : (allMaxKb > 0 ? Math.max(0.1, allMaxKb * 1.15) : 1))
      : (trF === "gemini_cap" ? (gemMaxKb <= 40 ? Math.max(30, Math.ceil(gemMaxKb * 1.25)) : Math.max(40, Math.ceil(gemMaxKb * 1.15)))
        : (showCap ? Math.max(22, Math.ceil(maxKb * 1.15)) : (maxKb > 0 ? Math.max(0.1, maxKb * 1.15) : 1)));
    const ideS = { name: "Antigravity IDE", type: "scatter", symbolSize: symSz, large: isLarge, largeThreshold: 600, progressive: 0, itemStyle: { color: t.ide }, data: idePts };
    const gemS = { name: "Gemini Web / Cloud", type: "scatter", symbolSize: symSz, large: isLarge, largeThreshold: 600, progressive: 0, itemStyle: { color: t.gemOk }, data: gemOkPts };
    const ovrS = gemOverPts.length ? { name: "Gemini >20 KB", type: "scatter", symbolSize: Math.max(symSz + 2.5, 7), z: 4, itemStyle: { color: t.gemDanger, borderColor: t.surface, borderWidth: 1 }, data: gemOverPts } : null;
    const series = trF === "local_ide" ? [ideS] : (trF === "gemini_cap" ? (ovrS ? [gemS, ovrS] : [gemS]) : (ovrS ? [ideS, gemS, ovrS] : [ideS, gemS]));
    const legendData = trF === "local_ide" ? ["Antigravity IDE"] : (trF === "gemini_cap" ? (ovrS ? ["Gemini Web / Cloud", "Gemini >20 KB"] : ["Gemini Web / Cloud"]) : (ovrS ? ["Antigravity IDE", "Gemini Web / Cloud", "Gemini >20 KB"] : ["Antigravity IDE", "Gemini Web / Cloud"]));
    attachCapMarkLine(series, capLine);
    return { series, legendData, yRaw };
  }
  function buildWireScatterOption(b, tokens, cardW) {
    const wire = b?.wire_telemetry || {}, scopeCtx = resolveScopeCtx(b, lastDeps);
    const { nonHsCount, scopedCalls: allCalls } = getScopedWireCalls(wire, scopeCtx, lastDeps);
    if (!nonHsCount) return { warmupCount: 0, opt: null, emptyMsg: "Warming up \u2014 0 samples collected" };
    if (!allCalls.length) return { warmupCount: 0, opt: null, emptyMsg: "0 repo-scoped samples" };
    let allMaxKb = 0; for (let i = 0; i < allCalls.length; i += 1) { const kb = callKb(allCalls[i]); if (kb > allMaxKb) allMaxKb = kb; }
    const calls = filterActiveCalls(allCalls);
    if (!calls.length) return { warmupCount: 0, opt: null, emptyMsg: "No wire calls match active filters" };
    const t = readTokens(tokens), n = calls.length, symSz = n > 2000 ? 4 : (n > 500 ? 5.5 : 8.5), narrow = Number(cardW || 600) < 480, axisFont = readCss("--font-mono", "monospace");
    const visSel = visibleSelectedKeys(calls);
    const { series, legendData, yRaw } = visSel.length > 0 ? buildSelectedSeries(calls, allMaxKb, t, symSz, visSel) : buildDefaultSeries(calls, allMaxKb, t, symSz, n >= 600);
    const ySc = computeYScale(yRaw), opt = {
      animation: false, independentXSpan: true, yUnit: "wire_kb", backgroundColor: "transparent",
      legend: { show: true, top: 2, right: 12, itemWidth: 8, itemHeight: 8, icon: "circle", selectedMode: false, textStyle: { color: t.sub, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont }, data: legendData },
      tooltip: { trigger: "item", confine: true, backgroundColor: t.elev, borderColor: t.spine, textStyle: { color: t.text, fontSize: sfs(12) }, formatter: (p) => buildWireTooltip(p?.data) },
      grid: { left: narrow ? 48 : 54, right: narrow ? 42 : 44, top: 34, bottom: 44, containLabel: false },
      xAxis: { type: "log", name: "latency", nameLocation: "middle", nameGap: 24, min: 1, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { lineStyle: { color: t.spine } }, axisLabel: { color: t.muted, fontSize: sfs(narrow ? 10 : 11), fontFamily: axisFont, hideOverlap: true, formatter: (v) => { const n0 = Number(v || 0); return n0 >= 1000 ? `${Number((n0 / 1000).toFixed(2))}s` : (Math.round(n0) === 0 ? "0" : `${Math.round(n0)}ms`); } }, splitLine: { show: false } },
      yAxis: { type: "value", name: "KB", nameGap: 12, min: 0, max: ySc.max, interval: ySc.step, nameTextStyle: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont }, axisLine: { show: false }, axisLabel: { color: t.muted, fontSize: sfs(11), fontFamily: axisFont, margin: 8, hideOverlap: true }, splitLine: { lineStyle: { color: t.grid, type: "dashed" } } },
      series,
    };
    return { warmupCount: n, opt, emptyMsg: "" };
  }
  function disposeWireChart() {
    if (wireResizeOff) { wireResizeOff(); wireResizeOff = null; }
    if (wireChart) { try { if (!wireChart.isDisposed?.()) wireChart.dispose?.(); } catch (_e) {} wireChart = null; }
    wireHost = null;
  }
  function renderWireChart(b, tokens, cardW) {
    const doc = typeof document !== "undefined" ? document : null, host = doc?.getElementById?.("v9WireScatterWrap") || null;
    if (!b || host?.closest?.('[data-v9-below-fold="1"]')) return null;
    const winW = typeof window !== "undefined" ? Number(window.innerWidth || 1024) : 1024, fullW = cardW || Math.max(280, Math.round(host?.clientWidth || doc?.getElementById?.("v9ModelChart")?.clientWidth || (winW - 48))), pkg = buildWireScatterOption(b, tokens, fullW);
    if (!host) return pkg;
    if (!pkg.opt) { disposeWireChart(); host.innerHTML = `<div class="v9-warmup-box">${esc(pkg.emptyMsg || "Warming up \u2014 0 samples collected")}</div>`; return pkg; }
    if (host.querySelector?.(".v9-warmup-box")) host.innerHTML = "";
    const ec = typeof window !== "undefined" ? window.echarts : null, w = Math.round(host.clientWidth || 0), h = Math.round(host.clientHeight || 0);
    if (!ec?.init || host.closest?.("[hidden],.is-wlu-hidden") || w <= 0 || h <= 0) return pkg;
    if (!wireChart || wireHost !== host || wireChart.getDom?.() !== host || wireChart.isDisposed?.()) {
      disposeWireChart(); wireChart = ec.init(host, null, { renderer: "svg" }); wireHost = host;
      if (typeof window !== "undefined" && typeof window.ResizeObserver === "function") { const ro = new window.ResizeObserver(() => { if (wireChart && !wireChart.isDisposed?.() && host.clientWidth && host.clientHeight) wireChart.resize?.({ width: Math.round(host.clientWidth), height: Math.round(host.clientHeight) }); }); ro.observe(host); wireResizeOff = () => ro.disconnect(); }
    }
    if (Math.abs((wireChart.getWidth?.() || 0) - w) > 1 || Math.abs((wireChart.getHeight?.() || 0) - h) > 1) wireChart.resize?.({ width: w, height: h });
    wireChart.setOption?.(pkg.opt, true);
    return pkg;
  }
  function renderWireSubtoolsHtml(rows, includeHead) {
    if (!Array.isArray(rows) || !rows.length) return "";
    const t = readTokens(), rowMap = new Map(rows.map((r) => [r.key, r])), visSel = Array.from(state.selectedSubtools).filter((k) => rowMap.has(k)), hasSel = visSel.length > 0;
    const colMap = hasSel ? assignCompareColors(visSel, rowMap, t) : new Map();
    const cols = [["subtool", "Sub-Tool", "v9-wire-col-tool"], ["calls", "Calls", "num v9-wire-col-calls"], ["p95Ms", "P50 / P95 ms", "num v9-wire-col-ms"], ["p95Kb", "P50 / P95 KB", "num v9-wire-col-kb"], ["gemUnder20Pct", "Gemini <20 KB", "num v9-wire-col-gem"]];
    const ths = cols.map(([k, lbl, cls]) => {
      const act = state.sortKey === k, aria = act ? (state.sortDir === "asc" ? "ascending" : "descending") : "none", chev = act ? (state.sortDir === "asc" ? "\u25B4" : "\u25BE") : "\u25B4\u25BE";
      return `<th scope="col" class="${cls}" aria-sort="${aria}"><button type="button" class="v9-wire-sort-btn${act ? " is-active" : ""}" data-wire-sort="${k}"><span>${esc(lbl)}</span><span class="v9-wire-sort-chev" aria-hidden="true">${chev}</span></button></th>`;
    }).join("");
    const body = rows.map((r) => {
      const key = r.key || `${r.server}:${r.subtool}`, isSel = state.selectedSubtools.has(key), isMixed = r.gemCalls > 0 && r.ideCalls > 0, isGemOnly = r.gemCalls > 0 && r.ideCalls === 0;
      const dotCls = isMixed ? "is-mixed" : (isGemOnly ? "is-gemini" : "is-ide"), dotStyle = isMixed ? `background:linear-gradient(90deg,${safeCol(t.ide)} 50%,${safeCol(t.gemOk)} 50%)` : `background:${safeCol(isGemOnly ? t.gemOk : t.ide)}`;
      const dotTitle = isMixed ? "Mixed: Antigravity IDE + Gemini Web & Cloud" : (isGemOnly ? "Gemini Web & Cloud" : "Antigravity IDE (no 20 KB cap)");
      const badge = isSel ? `<span class="v9-wire-cmp-badge" style="background:${safeCol(colMap.get(key), t.ide)}" aria-hidden="true"></span>` : "";
      const srvTag = r.server && r.server.toLowerCase() !== String(r.subtool || "").toLowerCase() ? `<span class="v9-wire-srv-tag">${esc(r.server)}</span>` : "";
      const msT = `P50: ${fmtMs(r.p50Ms)} ms \u00b7 P95: ${fmtMs(r.p95Ms)} ms \u00b7 Max: ${fmtMs(r.maxMs)} ms`, kbT = `P50: ${fin(r.p50Kb).toFixed(2)} KB \u00b7 P95: ${fin(r.p95Kb).toFixed(2)} KB \u00b7 Max: ${fin(r.maxKb).toFixed(2)} KB`;
      const over = Math.max(0, Number(r.gemOver20Count || 0)), pct = Number(r.gemUnder20Pct ?? 100);
      const gemCell = r.gemCalls > 0
        ? `<td class="num v9-mono-num ${over === 0 ? "is-ok" : (pct < 80 ? "is-fault" : "is-warn")}" title="${esc(`${fmtNum(Math.max(0, r.gemCalls - over))} / ${fmtNum(r.gemCalls)} Gemini calls <= 20 KB (${fmtNum(over)} over)`)}">${esc(over > 0 ? `${fmtPct(pct)} (${fmtNum(over)})` : fmtPct(pct))}</td>`
        : '<td class="num v9-mono-num is-muted" data-tone="muted" title="No 20 KB cap on local Antigravity IDE transport">\u2014</td>';
      return `<tr class="v9-wire-row${isSel ? " is-selected" : (hasSel ? " is-dim" : "")}" tabindex="0" data-wire-key="${esc(key)}" aria-selected="${isSel ? "true" : "false"}"><td class="v9-wire-cell-tool" title="${esc(`${r.server}:${r.subtool} (${dotTitle})`)}"><span class="v9-wire-subtool-cell">${badge}<span class="v9-wire-dot ${dotCls}" style="${dotStyle}" title="${esc(dotTitle)}" aria-label="${esc(dotTitle)}"></span><span class="v9-wire-subtool-name">${esc(r.subtool)}</span>${srvTag}</span></td><td class="num v9-mono-num">${fmtNum(r.calls)}</td><td class="num v9-mono-num" title="${esc(msT)}">${fmtMs(r.p50Ms)} / ${fmtMs(r.p95Ms)}</td><td class="num v9-mono-num" title="${esc(kbT)}">${fmtKbCell(r.p50Kb)} / ${fmtKbCell(r.p95Kb)}</td>${gemCell}</tr>`;
    }).join("");
    const head = includeHead ? '<div class="v9-wire-subtools-head">Top MCP Sub-Tools</div>' : "";
    const legend = `<div class="v9-table-footer-legend v9-wire-footer-legend" role="note" aria-label="Wire sub-tool legend"><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-ide" style="background:${safeCol(t.ide)}"></span>Antigravity IDE (no 20 KB cap)</span><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-gemini" style="background:${safeCol(t.gemOk)}"></span>Gemini Web &amp; Cloud (&le;20 KB)</span><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-gem-over" style="background:${safeCol(t.gemDanger)}"></span>Gemini &gt;20 KB (clipping risk)</span><span class="v9-lg-item"><span class="v9-lg-sw v9-lg-m-ring" aria-hidden="true">M</span>Median anchor</span><span class="v9-lg-item v9-lg-limit"><span class="v9-lg-sw is-limit-line"></span>20 KB Gemini cap</span></div>`;
    return `${head}<table class="v9-table v9-wire-table v9-wire-subtools-table booktabs" data-v9-table="top_mcp_subtools"><thead><tr>${ths}</tr></thead><tbody>${body}</tbody></table>${legend}`;
  }
  function collectServerPills(wire, allCalls) {
    const map = new Map();
    if (wire?.by_server && typeof wire.by_server === "object") {
      Object.entries(wire.by_server).forEach(([srv, info]) => {
        const name = String(srv || "").trim(), calls = Number(info?.calls ?? info?.count ?? 0);
        if (name && calls > 0) map.set(name.toLowerCase(), { name, calls, kb: info.kb != null ? Number(info.kb) : Number(info.bytes || 0) / 1024 });
      });
    }
    if (!map.size) allCalls.forEach((c) => {
      const srv = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || "").server, k = srv.toLowerCase();
      const cur = map.get(k) || { name: srv, calls: 0, kb: 0 }; cur.calls += 1; cur.kb += callKb(c); map.set(k, cur);
    });
    return Array.from(map.values()).sort((a, b) => (b.calls - a.calls) || (b.kb - a.kb) || a.name.localeCompare(b.name)).slice(0, 8);
  }
  function renderControlsHtml(wire, allCalls, activeCalls) {
    const segs = [["all", "All"], ["gemini_cap", "Gemini Cap"], ["local_ide", "Local IDE"]].map(([val, lbl]) => {
      const act = state.transportFilter === val;
      return `<button type="button" class="v9-wire-seg-btn${act ? " is-active" : ""}" data-wire-transport="${val}" aria-pressed="${act ? "true" : "false"}">${lbl}</button>`;
    }).join("");
    const visSelN = visibleSelectedKeys(activeCalls ?? allCalls).length, showScale = state.transportFilter === "gemini_cap" || visSelN > 0;
    const scaleHtml = showScale ? `<div class="v9-wire-seg-group v9-wire-scale-group" role="group" aria-label="Y-axis scale mode"><button type="button" class="v9-wire-seg-btn${state.scaleMode === "auto" ? " is-active" : ""}" data-wire-scale="auto" aria-pressed="${state.scaleMode === "auto" ? "true" : "false"}">Auto-Zoom</button><button type="button" class="v9-wire-seg-btn${state.scaleMode === "full" ? " is-active" : ""}" data-wire-scale="full" aria-pressed="${state.scaleMode === "full" ? "true" : "false"}">Full Scale</button></div>` : "";
    const clearHtml = visSelN > 0 ? `<button type="button" class="v9-wire-clear-btn" data-wire-clear="1">Clear (${visSelN})</button>` : "";
    const srvList = collectServerPills(wire, allCalls);
    const srvHtml = srvList.length ? `<div class="v9-wire-server-strip" role="group" aria-label="Filter wire calls by MCP server">${srvList.map((s) => {
      const act = state.serverFilter.toLowerCase() === s.name.toLowerCase();
      return `<button type="button" class="v9-wire-srv-pill${act ? " is-active" : ""}" data-wire-server="${esc(s.name)}" aria-pressed="${act ? "true" : "false"}" title="${esc(`Filter by ${s.name}`)}"><span>${esc(s.name)}</span><span class="v9-wire-srv-meta">\u00b7 ${fmtCompact(s.calls)} \u00b7 ${fmtVol(s.kb)}</span></button>`;
    }).join("")}</div>` : "";
    return `<div class="v9-wire-ctrl-primary"><div class="v9-wire-seg-group" role="group" aria-label="Filter wire calls by transport">${segs}</div><div class="v9-wire-ctrl-actions">${scaleHtml}${clearHtml}</div></div>${srvHtml}`;
  }
  function renderWireSchemaHtml(wire, scopeCtx, deps) {
    const hs = wire?.protocol_handshakes || {}, rowsIn = resolveScopedServers(wire, scopeCtx, deps), dedup = new Map();
    rowsIn.forEach((s) => {
      const name = srvKeyOf(s, deps) || "mcp", k = name.toLowerCase(), isWs = scopeCtx.isProjectScoped || isWsRow(s, deps);
      const skb = Number((s?.schema_kb != null ? Number(s.schema_kb) : Number(s?.schema_bytes || 0) / 1024).toFixed(1));
      const wsHint = Array.isArray(s?.workspace_names) && s.workspace_names.length ? ` title="${esc(s.workspace_names.join(", "))}"` : "";
      const prev = dedup.get(k);
      if (!prev || (isWs && !prev.isWs) || skb > prev.schemaKb) dedup.set(k, { name, isWs, scopeLabel: isWs ? "Workspace" : "Global", toolCount: Number(s?.tool_count || 0), schemaKb: skb, wsHint });
    });
    const norm = Array.from(dedup.values()), { rawCount, scopedCalls } = getScopedWireCalls(wire, scopeCtx, deps, rowsIn);
    if (!norm.length && !hs.global_mcp_summary && !hs.workspace_mcp_summary) return { html: "", scopedCalls, rawCallsCount: rawCount };
    const totalSrv = norm.length || Number((hs.global_mcp_summary?.server_count || 0) + (hs.workspace_mcp_summary?.server_count || 0));
    const gCnt = norm.length ? norm.filter((r) => !r.isWs).length : Number(hs.global_mcp_summary?.server_count || 0), wCnt = norm.length ? norm.filter((r) => r.isWs).length : Number(hs.workspace_mcp_summary?.server_count || 0);
    const totTools = norm.length ? norm.reduce((a, r) => a + r.toolCount, 0) : Number(hs.total_mcp_tools ?? hs.total_tools ?? 0);
    const totKb = norm.length ? Number(norm.reduce((a, r) => a + r.schemaKb, 0).toFixed(1)) : Number(hs.total_mcp_schema_kb ?? hs.total_schema_kb ?? 0);
    const shown = state.serversExpanded ? [...norm].sort((a, b) => (b.schemaKb - a.schemaKb) || (b.toolCount - a.toolCount) || a.name.localeCompare(b.name)) : [];
    const btn = norm.length ? `<div class="v9-wire-loaded-actions"><button type="button" id="v9WireShowAllBtn" class="v9-ghost-btn v9-ghost-btn-sm" aria-expanded="${state.serversExpanded ? "true" : "false"}" aria-controls="v9WireServersWrap">${state.serversExpanded ? "Collapse" : `Show All ${fmtNum(totalSrv)}`}</button></div>` : "";
    const tbl = shown.length ? `<div id="v9WireServersWrap" class="va-table-wrap"><table class="va-data-table v9-wire-table"><thead><tr><th scope="col">Server</th><th scope="col">Scope</th><th scope="col" class="num">Tools</th><th scope="col" class="num">Schema KB</th></tr></thead><tbody>${shown.map((r) => `<tr><td${r.wsHint}>${esc(r.name)}</td><td>${esc(r.scopeLabel)}</td><td class="num">${fmtNum(r.toolCount)}</td><td class="num">${fmtKb(r.schemaKb, deps)}</td></tr>`).join("")}</tbody></table></div>` : "";
    const meta = `${fmtNum(totalSrv)} Servers \u00b7 ${fmtNum(gCnt)} Global \u00b7 ${fmtNum(wCnt)} Workspace \u00b7 ${fmtNum(totTools)} Tools \u00b7 ${fmtKb(totKb, deps)}`;
    return { html: `<div id="v9WireMeta" class="v9-wire-loaded-card"><div class="v9-wire-loaded-hdr"><div class="v9-wire-loaded-meta"><strong>Configured IDE MCP Servers</strong><span>${esc(meta)}</span></div>${btn}</div>${tbl}</div>`, scopedCalls, rawCallsCount: rawCount };
  }
  function buildSubtitleText(wire, allCalls, activeCalls, scopeCtx, subtoolCount) {
    const filtered = Boolean(state.serverFilter || state.transportFilter !== "all"), src = filtered ? activeCalls : allCalls;
    let gemN = 0, gemOver = 0, ideN = 0;
    src.forEach((c) => { if (classifyTransport(c.product || c.client || "") === "gemini_cap") { gemN += 1; if (isOver20(c)) gemOver += 1; } else ideN += 1; });
    const recTot = Number(wire?.total_recorded_calls || 0), useFull = !state.serverFilter && !scopeCtx.isProjectScoped && recTot > allCalls.length && (wire?.gemini_calls != null || wire?.local_ide_calls != null);
    if (useFull) {
      gemN = Number(wire.gemini_calls || 0); ideN = Number(wire.local_ide_calls || Math.max(0, recTot - gemN));
      gemOver = Number(wire.gemini_over_20kb_calls ?? wire.gemini_over_20kb_count ?? (wire.gemini_compliance_pct != null ? Math.round(gemN * (1 - Number(wire.gemini_compliance_pct) / 100)) : (wire.gemini_under_20kb_pct != null ? Math.round(gemN * (1 - Number(wire.gemini_under_20kb_pct) / 100)) : 0)));
    }
    const tot = filtered ? (useFull ? (state.transportFilter === "gemini_cap" ? gemN : ideN) : activeCalls.length) : (scopeCtx.isProjectScoped ? allCalls.length : Math.max(recTot, allCalls.length));
    if (tot === 0 && !subtoolCount) return scopeCtx.isProjectScoped ? "0 repo-scoped samples" : "Warming up \u2014 0 samples collected";
    const gemPctTxt = gemN > 0 ? fmtPct(((gemN - gemOver) / gemN) * 100) : "100%", srvTag = state.serverFilter ? ` \u00b7 Server: ${state.serverFilter}` : "";
    const truncN = filtered ? activeCalls.length : Number(wire?.plotted_calls_count || allCalls.length || 0);
    const trunc = !state.serverFilter && !scopeCtx.isProjectScoped && (wire?.truncated || useFull) && truncN > 0 && tot > truncN ? ` (${fmtNum(truncN)} plotted)` : "";
    if (state.transportFilter === "gemini_cap") return `${fmtNum(gemN)} Gemini calls \u00b7 ${gemPctTxt} \u226420 KB \u00b7 ${fmtNum(gemOver)} over cap${srvTag}${trunc}`;
    if (state.transportFilter === "local_ide") return `${fmtNum(ideN)} local IDE calls (no 20 KB cap)${srvTag}${trunc}`;
    const gemSeg = gemN > 0 ? `Gemini Web ${fmtNum(gemN)} (${gemPctTxt} \u226420 KB \u00b7 ${fmtNum(gemOver)} over)` : "Gemini Web 0";
    return `${fmtNum(tot)} calls \u00b7 ${gemSeg} \u00b7 Local IDE ${fmtNum(ideN)} (no 20 KB cap)${srvTag}${trunc}`;
  }
  function pruneSelectedForActiveFilters() {
    if (!lastBundle || !state.selectedSubtools.size) return;
    const keep = new Set(visibleSelectedKeys(filterActiveCalls(getScopedWireCalls(lastBundle.wire_telemetry || {}, resolveScopeCtx(lastBundle, lastDeps), lastDeps).scopedCalls)));
    state.selectedSubtools.forEach((k) => { if (!keep.has(k)) state.selectedSubtools.delete(k); });
  }
  function rerenderPreservingFocus(cardEl) {
    if (!lastBundle) return;
    const act = typeof document !== "undefined" ? document.activeElement : null;
    let tok = null;
    if (act && cardEl?.contains?.(act)) {
      for (const a of ["data-wire-sort", "data-wire-transport", "data-wire-server", "data-wire-scale", "data-wire-key"]) { const v = act.getAttribute?.(a); if (v != null) { tok = [a, v]; break; } }
      if (!tok && act.id === "v9WireShowAllBtn") tok = ["id", "v9WireShowAllBtn"];
    }
    renderWireSection(lastBundle, lastDeps);
    if (!tok || !cardEl) return;
    const el = tok[0] === "id" ? cardEl.querySelector?.(`#${tok[1]}`) : Array.from(cardEl.querySelectorAll?.(`[${tok[0]}]`) || []).find((n) => n.getAttribute?.(tok[0]) === tok[1]);
    el?.focus?.({ preventScroll: true });
  }
  function toggleSubtoolKey(key, cardEl) {
    if (!key) return;
    if (state.selectedSubtools.has(key)) state.selectedSubtools.delete(key); else state.selectedSubtools.add(key);
    rerenderPreservingFocus(cardEl || (typeof document !== "undefined" ? document.getElementById("v9WireCard") : null));
  }
  function bindCardEvents(cardEl) {
    if (!cardEl || boundCards?.has(cardEl) || typeof cardEl.addEventListener !== "function") return;
    boundCards?.add(cardEl);
    cardEl.addEventListener("click", (ev) => {
      const tgt = ev?.target; if (!tgt?.closest) return;
      const trBtn = tgt.closest("[data-wire-transport]"), srvBtn = tgt.closest("[data-wire-server]"), scBtn = tgt.closest("[data-wire-scale]"), sortBtn = tgt.closest("[data-wire-sort]"), row = tgt.closest("tr[data-wire-key]");
      if (tgt.closest("#v9WireShowAllBtn")) { state.serversExpanded = !state.serversExpanded; rerenderPreservingFocus(cardEl); }
      else if (trBtn) { const v = trBtn.getAttribute("data-wire-transport") || "all"; if (state.transportFilter !== v) { state.transportFilter = v; state.scaleMode = "auto"; pruneSelectedForActiveFilters(); rerenderPreservingFocus(cardEl); } }
      else if (srvBtn) { const v = srvBtn.getAttribute("data-wire-server") || ""; state.serverFilter = state.serverFilter.toLowerCase() === v.toLowerCase() ? "" : v; pruneSelectedForActiveFilters(); rerenderPreservingFocus(cardEl); }
      else if (scBtn) { state.scaleMode = scBtn.getAttribute("data-wire-scale") === "full" ? "full" : "auto"; rerenderPreservingFocus(cardEl); }
      else if (tgt.closest("[data-wire-clear]")) { state.selectedSubtools.clear(); state.scaleMode = "auto"; rerenderPreservingFocus(cardEl); }
      else if (sortBtn) { const k = sortBtn.getAttribute("data-wire-sort") || "calls"; state.sortDir = state.sortKey === k ? (state.sortDir === "asc" ? "desc" : "asc") : ((k === "subtool" || k === "gemUnder20Pct") ? "asc" : "desc"); state.sortKey = k; rerenderPreservingFocus(cardEl); }
      else if (row) toggleSubtoolKey(row.getAttribute("data-wire-key"), cardEl);
    });
    cardEl.addEventListener("keydown", (ev) => {
      if (ev?.key !== "Enter" && ev?.key !== " ") return;
      const row = ev?.target?.closest?.("tr[data-wire-key]");
      if (row && !ev.target.closest("button")) { ev.preventDefault?.(); toggleSubtoolKey(row.getAttribute("data-wire-key"), cardEl); }
    });
  }
  const renderWireClientStripHtml = (wire) => `<div class="v9-wire-strip"><span class="v9-wire-hs-note va-meta-inline" title="${esc(`${wire?.protocol_handshakes?.calls || 0} calls \u00b7 ${fmtBytes(wire?.protocol_handshakes?.bytes || 0)} \u00b7 tools/list ${Number(wire?.protocol_handshakes?.tools_list_kb || 0).toFixed(1)} KB`)}">Handshakes excluded</span></div>`;
  function renderWireSection(b, deps) {
    lastBundle = b; lastDeps = deps || lastDeps;
    const doc = typeof document !== "undefined" ? document : null;
    if (!doc) return;
    const cardEl = doc.getElementById("v9WireCard"), titleEl = doc.getElementById("v9WireTitle"), subEl = doc.getElementById("v9WireSub");
    const scatterWrap = doc.getElementById("v9WireScatterWrap"), clientHost = doc.getElementById("v9WireClientHost"), callsHost = doc.getElementById("v9WireCallsHost"), callsDrawer = doc.getElementById("v9WireCallsDrawer");
    if (titleEl) titleEl.textContent = "MCP Wire Footprint vs. 20 KB Gemini Cap";
    const wire = b?.wire_telemetry || {}, scopeCtx = resolveScopeCtx(b, lastDeps), schemaRes = renderWireSchemaHtml(wire, scopeCtx, lastDeps);
    const allCalls = (Array.isArray(schemaRes.scopedCalls) ? schemaRes.scopedCalls : extractRawCalls(wire)).filter((c) => c && !isHandshakeCall(c, lastDeps)), activeCalls = filterActiveCalls(allCalls);
    let ctrlHost = doc.getElementById("v9WireControlsHost");
    if (!ctrlHost && cardEl && scatterWrap && typeof doc.createElement === "function" && typeof cardEl.insertBefore === "function") {
      ctrlHost = doc.createElement("div"); ctrlHost.id = "v9WireControlsHost"; ctrlHost.className = "v9-wire-controls"; cardEl.insertBefore(ctrlHost, scatterWrap);
    }
    if (ctrlHost) ctrlHost.innerHTML = renderControlsHtml(scopeCtx.isProjectScoped ? null : wire, allCalls, activeCalls);
    if (cardEl) bindCardEvents(cardEl);
    else if (clientHost && !boundHosts?.has(clientHost) && typeof clientHost.addEventListener === "function") {
      boundHosts?.add(clientHost);
      clientHost.addEventListener("click", (ev) => { if (ev?.target?.closest?.("#v9WireShowAllBtn")) { state.serversExpanded = !state.serversExpanded; if (lastBundle) renderWireSection(lastBundle, lastDeps); } });
    }
    if (V9.Charts?.renderWireChart) V9.Charts.renderWireChart(b); else renderWireChart(b);
    const subtools = aggregateTopSubtools(!scopeCtx.isProjectScoped && state.transportFilter === "all" && !state.serverFilter ? wire : null, activeCalls, scopeCtx);
    if (subEl) subEl.textContent = buildSubtitleText(wire, allCalls, activeCalls, scopeCtx, subtools.length);
    if (clientHost) clientHost.innerHTML = `${renderWireClientStripHtml(wire)}${schemaRes.html}`;
    if (callsDrawer) {
      const sumEl = callsDrawer.querySelector?.("summary");
      if (sumEl) sumEl.textContent = subtools.length ? `Top MCP Sub-Tools (${subtools.length})` : "Top MCP Sub-Tools";
      callsDrawer.hidden = !subtools.length;
      if (!subtools.length) { callsDrawer.open = false; if (callsDrawer.style) callsDrawer.style.display = "none"; callsDrawer.classList?.add("hidden"); callsDrawer.setAttribute?.("hidden", ""); }
      else { if (callsDrawer.style) callsDrawer.style.display = ""; callsDrawer.classList?.remove("hidden"); callsDrawer.removeAttribute?.("hidden"); if (sumEl && !callsDrawer._wireUserBound && typeof sumEl.addEventListener === "function") { callsDrawer._wireUserBound = true; sumEl.addEventListener("click", () => { if (callsDrawer.dataset) callsDrawer.dataset.userToggled = "1"; }); } if (!callsDrawer.dataset?.userToggled) callsDrawer.open = true; }
    }
    if (callsHost) { callsHost.setAttribute?.("aria-label", "Top MCP Sub-Tools"); callsHost.innerHTML = renderWireSubtoolsHtml(subtools, !callsDrawer); }
  }

  const getState = () => ({ ...state, selectedSubtools: new Set(state.selectedSubtools) });
  function resetState() {
    state.transportFilter = "all"; state.serverFilter = ""; state.selectedSubtools.clear();
    state.sortKey = "calls"; state.sortDir = "desc"; state.scaleMode = "auto"; state.serversExpanded = false;
  }
  const api = { classifyTransport, parseSubtoolParts, aggregateTopSubtools, buildWireScatterOption, renderWireChart, renderWireSubtoolsHtml, renderWireSection, getState, resetState };
  V9.WireCard = api;
  if (root.V9 && root.V9 !== V9) root.V9.WireCard = api;
  else if (!root.V9) root.V9 = V9;
})(typeof window !== "undefined" ? window : globalThis);
