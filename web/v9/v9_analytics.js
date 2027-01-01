/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Analytics Orchestration, Cadence Sync, Wire Schemas & Atomic Hydration */
(() => {
  const V9 = window.AgyV9;
  const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const hydrationMeta = new WeakMap(), boundWireHosts = new WeakSet();
  let hydrationState = { bundle: null, io: null, ioCtor: null, nodes: new Set() };
  let wireServersExpanded = false, lastWireBundle = null, wireHydrateSeq = 0, wireHydratingBundle = null;

  function formatResetCountdown(bucket, kind) {
    if (!bucket || typeof bucket !== "object") return "No LS data";
    if (!bucket.has_active_reset || !bucket.reset_time) return Number(bucket.used_pct || 0) > 0.05 ? "Active \u00b7 no timer" : "Standby \u00b7 100% left";
    const targetMs = Date.parse(String(bucket.reset_time));
    if (!Number.isFinite(targetMs)) return "Timer active";
    const diffMs = targetMs - Date.now();
    if (diffMs <= 0) return "Reset due";
    const totalMin = Math.max(1, Math.floor(diffMs / 60000)), totalHr = Math.floor(totalMin / 60), remMin = totalMin % 60;
    const days = Math.floor(totalHr / 24), remHr = totalHr % 24;
    const rel = days >= 1 ? `in ${days}d ${remHr}h` : (totalHr >= 1 ? `in ${totalHr}h ${remMin}m` : `in ${totalMin}m`);
    let clock = "";
    try {
      const targetDate = new Date(targetMs), fmtOpts = (kind === "weekly" || days >= 1) ? { weekday: "short", hour: "numeric", minute: "2-digit" } : { hour: "numeric", minute: "2-digit" };
      clock = (V9 && typeof V9.fmtClock === "function") ? V9.fmtClock(targetDate, fmtOpts) : new Intl.DateTimeFormat(undefined, fmtOpts).format(targetDate);
    } catch (_err) { clock = ""; }
    return clock ? `${rel} (${clock})` : rel;
  }
  function formatSnapshotAge(ageSec) {
    if (ageSec == null || !Number.isFinite(Number(ageSec))) return "offline";
    const s = Math.max(0, Number(ageSec));
    return s < 90 ? "live" : (s < 3600 ? `${Math.round(s / 60)}m ago` : (s < 86400 ? `${Math.round(s / 3600)}h ago` : `${Math.round(s / 86400)}d ago`));
  }
  function renderKpiCards(b) {
    const grid = document.getElementById("v9KpiGrid");
    if (!grid || (b && b.project_scope && V9.ProjectView && V9.ProjectView.renderProjectKpis(b))) return;
    if (grid.classList) grid.classList.remove("is-two-up");
    V9.QuotaCards?.renderFourTileSummaryStrip?.(b);
  }
  function renderBootSummary(bootDoc) { if (bootDoc && !(V9.state && V9.state.soloProject)) V9.QuotaCards?.renderBootSummary?.(bootDoc); }

  function resolveEffResolution(b, useDefault) {
    const pg = V9.PeriodGrid, stRes = V9.state?.preferredResolution !== undefined ? V9.state.preferredResolution : V9.state?.resolution;
    if (!pg || (!stRes && !useDefault)) return "";
    const p = (b && b.period) || {}, tf = p.timeframe || V9.state?.timeframe || "month";
    const hm = p.horizon_mode || V9.state?.mode || "to_date", off = p.offset != null ? p.offset : V9.state?.offset, pw = pg.measureActivePlotWidth?.();
    return stRes ? (pg.autoCoarsenResolution?.(tf, hm, stRes, pw, { bundle: b, offset: off }) || stRes) : (pg.defaultResolutionFor?.(tf, hm, b, pw, { offset: off }) || "");
  }

  function resolveCadenceTag(b) {
    const pg = V9.PeriodGrid, eff = resolveEffResolution(b, false);
    if (eff && pg?.CADENCE_TAGS?.[eff]) return pg.CADENCE_TAGS[eff];
    const ms = (b && (b.model_series || b.velocity_series || b.subagent_series)) || {}, p = (b && b.period) || {};
    const msRes = String(ms.resolution || "").toLowerCase(), pRes = String(p.resolution || "").toLowerCase(), dates = Array.isArray(ms.dates) ? ms.dates : [];
    if (dates.length) {
      const daySet = new Set(); let hasHours = false;
      dates.forEach((d) => { const s = String(d || "").trim(); if (/(?:T|\s)\d{2}(?::\d{2})?$/.test(s)) hasHours = true; daySet.add(s.slice(0, 10)); });
      if (daySet.size > 92 || msRes.includes("week") || pRes.includes("week") || Number(ms.step_hours || 0) >= 168) return "(Weekly)";
      if (daySet.size <= 3 && (hasHours || msRes === "1h" || msRes === "hourly" || pRes === "1h" || pRes === "hourly")) return "(Hourly)";
      if (pg?.CADENCE_TAGS) { const d = resolveEffResolution(b, true); if (d && pg.CADENCE_TAGS[d]) return pg.CADENCE_TAGS[d]; }
      return "(Daily)";
    }
    if (msRes.includes("week") || pRes.includes("week") || Number(ms.step_hours || 0) >= 168) return "(Weekly)";
    if (msRes === "1h" || msRes.includes("hour") || pRes === "1h" || pRes.includes("hour") || Number(ms.step_hours || 0) === 1) return "(Hourly)";
    if (pg?.CADENCE_TAGS) { const d = resolveEffResolution(b, true); if (d && pg.CADENCE_TAGS[d]) return pg.CADENCE_TAGS[d]; }
    const tf = String(p.timeframe || V9.state?.timeframe || "").toLowerCase(), days = Number(p.total_days || p.window_days || 0);
    return tf === "year" && (days === 0 || days > 92) ? "(Weekly)" : "(Daily)";
  }

  function syncCadenceTags(viewB) {
    const tagText = resolveCadenceTag(viewB);
    ["v9ModelCadenceTag", "v9SubCadenceTag"].forEach((id) => { const el = document.getElementById(id); if (el) { el.textContent = tagText; if (el.dataset) delete el.dataset.metric; el.removeAttribute?.("data-metric"); } });
    const projTag = document.getElementById("v9ProjCadenceTag"), projTitle = document.getElementById("v9ProjPlotTitle");
    if (projTag) { projTag.textContent = tagText; if (projTag.dataset) delete projTag.dataset.metric; projTag.removeAttribute?.("data-metric"); return; }
    if (!projTitle) return;
    const base = String(projTitle.textContent || "").replace(/\s*\((?:6h|12h|Hourly|Daily|2-Day|Weekly|2-Week|Monthly)\)\s*$/i, "").trim() || (viewB && viewB.project_scope ? "Project Sessions" : "Top Projects");
    if (typeof projTitle.innerHTML === "string" && typeof document.createElement === "function") projTitle.innerHTML = `<span id="v9ProjPlotLabel">${V9.escHtml(base)}</span> <span id="v9ProjCadenceTag" class="v9-cadence-tag">${V9.escHtml(tagText)}</span>`;
    if (!String(projTitle.textContent || "").includes(tagText)) projTitle.textContent = `${base} ${tagText}`;
  }

  const isWorkspaceMcpRow = (s) => Boolean(s && String(s.scope || "").toLowerCase() === "workspace");
  function resolveMcpScopeContext(bundle) {
    const ps = (bundle && bundle.project_scope) || null, activePid = String((ps && ps.project_id) || (V9.state && (V9.state.selectedProjectId || V9.state.soloProject)) || "").trim();
    const wsPath = String((ps && (ps.workspace_path || ps.code_health?.workspace_path)) || "").trim().replace(/\/+$/, "");
    const tokens = new Set([activePid, wsPath, wsPath ? wsPath.split("/").pop() : "", String((ps && ps.project_name) || "").trim()].filter(Boolean).map((x) => x.toLowerCase()));
    const wsList = Array.isArray(ps && ps.workspace_mcp_servers) ? ps.workspace_mcp_servers : null, wsServerKeys = new Set();
    (wsList || []).forEach((item) => { const k = typeof item === "string" ? item : (item && (item.server || item.name || item.key)); if (k) wsServerKeys.add(String(k).trim().toLowerCase()); });
    return { active: Boolean(ps || activePid), isProjectScoped: Boolean(ps), tokens, wsList, wsServerKeys };
  }
  function matchesActiveProjectScope(s, scopeCtx) {
    if (!s || !scopeCtx || !scopeCtx.active) return true;
    const srvKey = String(s.server || s.name || s.key || "").trim().toLowerCase(), inWsList = Boolean(srvKey && scopeCtx.wsServerKeys && scopeCtx.wsServerKeys.has(srvKey));
    if (!isWorkspaceMcpRow(s)) return scopeCtx.isProjectScoped ? inWsList : true;
    if (inWsList) return true;
    if (Array.isArray(scopeCtx.wsList) && scopeCtx.wsList.length === 0) return false;
    const tokens = scopeCtx.tokens, hasTok = (arr) => (Array.isArray(arr) ? arr : []).some((x) => tokens.has(String(x || "").trim().toLowerCase()));
    const hitPath = (Array.isArray(s.workspaces) ? s.workspaces : []).some((p) => { const norm = String(p || "").trim().replace(/\/+$/, "").toLowerCase(), base = norm ? norm.split("/").pop() : ""; return (norm && tokens.has(norm)) || (base && tokens.has(base)); });
    return hasTok(s.project_ids) || hasTok(s.workspace_names) || hitPath || Boolean(s.project_id && tokens.has(String(s.project_id).trim().toLowerCase()));
  }
  const WIRE_TOKENS = { unused_mcps: "Unused MCPs", active_run_errors: "Active-Run Errors", timeout_stream_drop: "Timeout or Stream Drop", provider_overload_5xx: "Provider Overload 5xx", failed_tool_steps: "Failed Tool Steps", startup_probes: "Startup Probes" };
  const WIRE_ACRO = new Set(["mcp", "mcps", "kb", "mb", "gb", "api", "id", "ls", "ui", "rpc", "sse", "ide"]);
  const fmtKb = (kb) => `${Number(kb || 0).toFixed(1)} KB`, srvKeyOf = (s) => String((s && (s.server || s.name || s.key)) || "").trim();
  function humanizeSnakeCase(text) {
    const raw = String(text == null ? "" : text);
    return !raw ? "" : raw.replace(/(?<![./])\b([a-z0-9]+(?:_[a-z0-9]+)+)\b(?!\.[a-z0-9]{1,6}\b)/gi, (tok) => {
      const low = tok.toLowerCase();
      return WIRE_TOKENS[low] || low.split("_").filter(Boolean).map((w) => (WIRE_ACRO.has(w) ? (w === "mcps" ? "MCPs" : w.toUpperCase()) : (/^\d+(?:xx|s|ms|kb)?$/i.test(w) ? w : w[0].toUpperCase() + w.slice(1)))).join(" ");
    });
  }
  const isGeminiWireProduct = (name) => { const p = String(name || ""); return /(?:gemini|cloud|mobile|web)/i.test(p) && !/(?:antigravity|\bide\b|praxis|polyglot|dashboard)/i.test(p); };
  function resolveWireProductMeta(name) { const g = isGeminiWireProduct(name); return { kind: g ? "gemini" : "ide", label: g ? "Gemini Web & Cloud" : "Antigravity IDE", color: typeof V9.getSeriesColor === "function" ? V9.getSeriesColor(g ? 1 : 0) : (g ? "#0D9488" : "#2563EB") }; }
  function normalizeWireClientName(name) { const raw = String(name || "").trim(); return !raw ? "MCP Client" : (/antigravity|\bide\b|praxis|polyglot|dashboard/i.test(raw) ? "Antigravity IDE" : (isGeminiWireProduct(raw) ? "Gemini Web & Cloud" : humanizeSnakeCase(raw))); }
  function matchToolToServer(toolOrRpc, names) {
    const tool = String(toolOrRpc || "").trim().toLowerCase();
    for (const name of names) { const norm = name.replace(/[^a-z0-9]+/g, "_"); if (tool.startsWith(`mcp_${name}_`) || tool.startsWith(`mcp_${norm}_`) || tool.startsWith(`${name}/`) || tool.startsWith(`${name}:`) || tool === name) return name; }
    return "";
  }
  function collectScopedServers(rawServers, scopeCtx) {
    const matched = rawServers.filter((s) => matchesActiveProjectScope(s, scopeCtx));
    if (!scopeCtx.isProjectScoped || !Array.isArray(scopeCtx.wsList) || !scopeCtx.wsList.length) return matched;
    const seen = new Set(matched.map((s) => srvKeyOf(s).toLowerCase()).filter(Boolean));
    scopeCtx.wsList.forEach((item) => {
      const name = typeof item === "string" ? item.trim() : srvKeyOf(item);
      if (!name || seen.has(name.toLowerCase())) return;
      seen.add(name.toLowerCase());
      matched.push(typeof item === "object" && item ? { ...item, server: name, scope: "workspace" } : { server: name, scope: "workspace", tool_count: 0, schema_kb: 0 });
    });
    return matched;
  }
  const HS_WIRE_RE = /^(?:\[rpc:)?(?:prompts\/list|resources\/list|tools\/list|initialize|notifications\/|ping(?=$|[\]\s:]))/i;
  function isHandshakeWireCall(c) { return !c || typeof c !== "object" || [c.rpc, c.tool, c.method, c.server].some((v) => { const r = String(v == null ? "" : v).trim(); return r === "-" || HS_WIRE_RE.test(r); }); }

  function filterScopedWireCalls(rawCalls, scopeCtx, scopedServers) {
    const nonHsCalls = (rawCalls || []).filter((c) => c && !isHandshakeWireCall(c));
    if (!scopeCtx || !scopeCtx.isProjectScoped) return nonHsCalls;
    const wsNames = new Set(scopeCtx.wsServerKeys || []);
    (scopedServers || []).forEach((s) => { const k = srvKeyOf(s).toLowerCase(); if (k) wsNames.add(k); });
    if (!wsNames.size && !scopeCtx.tokens.size) return [];
    return nonHsCalls.filter((c) => {
      const pid = String(c.project_id || "").trim().toLowerCase(), ws = String(c.workspace_path || c.workspace || "").trim().replace(/\/+$/, "").toLowerCase(), wsBase = ws ? ws.split("/").pop() : "";
      if ((pid && scopeCtx.tokens.has(pid)) || (ws && scopeCtx.tokens.has(ws)) || (wsBase && scopeCtx.tokens.has(wsBase))) return true;
      if (pid || ws) return false;
      const srv = String(c.server || c.mcp_server || "").trim().toLowerCase();
      return srv ? wsNames.has(srv) : Boolean(matchToolToServer(c.tool || c.rpc, wsNames));
    });
  }

  function parseSubtoolParts(rawTool, rawServer) {
    if (V9.WireCard?.parseSubtoolParts) return V9.WireCard.parseSubtoolParts(rawTool, rawServer);
    const t = String(rawTool || "").trim(), s0 = String(rawServer || "").trim();
    if (t.startsWith("mcp_")) { const rest = t.slice(4), idx = rest.indexOf("_"); if (idx > 0 && idx < rest.length - 1) return { server: s0 || rest.slice(0, idx), subtool: rest.slice(idx + 1) }; }
    return /^(?:praxis|polyglot)_/i.test(t) ? { server: s0 || "agy-praxis", subtool: t } : { server: s0 || "agy-nexus", subtool: t || s0 || "call" };
  }
  function aggregateTopSubtools(wire, scopedCalls, scopeCtx, rawCount) {
    if (V9.WireCard?.aggregateTopSubtools) return V9.WireCard.aggregateTopSubtools(wire, scopedCalls, scopeCtx, rawCount);
    const pre = Array.isArray(wire?.top_subtools) ? wire.top_subtools : [];
    if (pre.length && !(scopeCtx?.isProjectScoped && rawCount > 0 && scopedCalls.length === 0)) {
      return pre.filter((r) => r && !isHandshakeWireCall({ tool: r.subtool || r.tool, server: r.server })).map((r) => {
        const p = parseSubtoolParts(r.subtool || r.tool || "", r.server || ""), calls = Math.max(1, Number(r.calls ?? r.count ?? 1));
        return { server: p.server, subtool: p.subtool, product: r.product || "Antigravity IDE", calls, avgMs: Number(r.avg_ms ?? r.duration_ms ?? r.ms ?? 0), avgKb: Number(r.avg_kb ?? r.kb ?? (r.bytes != null ? Number(r.bytes) / 1024 / calls : 0)), under20Pct: Number(r.under_20kb_pct ?? (r.under_20kb_budget === false ? 0 : 100)) };
      }).slice(0, 12);
    }
    const acc = new Map();
    (scopedCalls || []).forEach((c) => {
      const p = parseSubtoolParts(c.tool || c.rpc || "", c.server || c.mcp_server || ""), key = `${p.server}:${p.subtool}`, kb = Number(c.kb != null ? c.kb : Number(c.bytes || 0) / 1024);
      const u20 = c.under_20kb_budget !== undefined ? Boolean(c.under_20kb_budget) : kb <= 20, g = acc.get(key) || { server: p.server, subtool: p.subtool, calls: 0, kb: 0, ms: 0, u20: 0, prods: new Map() };
      g.calls += 1; g.kb += kb; g.ms += Number(c.duration_ms ?? c.ms ?? 0); g.u20 += u20 ? 1 : 0; const pk = resolveWireProductMeta(c.product).kind; g.prods.set(pk, (g.prods.get(pk) || 0) + 1); acc.set(key, g);
    });
    return Array.from(acc.values()).map((g) => ({ server: g.server, subtool: g.subtool, product: (g.prods.get("gemini") || 0) > (g.prods.get("ide") || 0) ? "Gemini Web & Cloud" : "Antigravity IDE", calls: g.calls, avgMs: g.ms / g.calls, avgKb: g.kb / g.calls, under20Pct: (g.u20 / g.calls) * 100 })).sort((a, b) => (b.calls - a.calls) || (b.avgKb - a.avgKb) || a.subtool.localeCompare(b.subtool)).slice(0, 12);
  }
  function renderWireSubtoolsHtml(rows, includeHead) {
    if (V9.WireCard?.renderWireSubtoolsHtml) return V9.WireCard.renderWireSubtoolsHtml(rows, includeHead);
    if (!rows.length) return "";
    const ideCol = resolveWireProductMeta("Antigravity IDE").color, gemCol = resolveWireProductMeta("Gemini Web & Cloud").color, esc = V9.escHtml || ((s) => String(s ?? ""));
    const body = rows.map((r) => {
      const pm = resolveWireProductMeta(r.product), srvNorm = String(r.server || "").trim(), showSrv = srvNorm && srvNorm.toLowerCase() !== String(r.subtool || "").toLowerCase();
      const msTxt = r.avgMs > 0 && r.avgMs < 10 && r.avgMs % 1 !== 0 ? r.avgMs.toFixed(1) : String(Math.round(r.avgMs));
      const kbCls = r.avgKb > 20 ? " is-over-limit" : "", pctCls = r.under20Pct < 80 ? " is-fault" : (r.under20Pct < 100 ? " is-warn" : " is-ok"), pctTxt = `${Number(r.under20Pct).toFixed(1).replace(/\.0$/, "")}%`;
      return `<tr><td class="v9-wrap-anywhere" title="${esc(`${srvNorm}:${r.subtool} (${pm.label})`)}"><span class="v9-wire-subtool-cell"><span class="v9-wire-dot is-${pm.kind}" style="background:${pm.color}" title="${esc(pm.label)}" aria-label="${esc(pm.label)}"></span><span class="v9-wire-subtool-name">${esc(r.subtool)}</span>${showSrv ? `<span class="v9-wire-srv-tag">${esc(srvNorm)}</span>` : ""}</span></td><td class="num v9-mono-num">${V9.fmtNum(r.calls)}</td><td class="num v9-mono-num">${msTxt} ms</td><td class="num v9-mono-num${kbCls}">${Number(r.avgKb || 0).toFixed(2)} KB</td><td class="num v9-mono-num${pctCls}">${pctTxt}</td></tr>`;
    }).join("");
    return `${includeHead ? '<div class="v9-wire-subtools-head">Top MCP Sub-Tools</div>' : ""}<table class="v9-table v9-wire-table v9-wire-subtools-table booktabs" data-v9-table="top_mcp_subtools"><thead><tr><th scope="col">Sub-Tool</th><th scope="col" class="num">Calls</th><th scope="col" class="num">Avg ms</th><th scope="col" class="num">Avg KB</th><th scope="col" class="num">&lt;20 KB %</th></tr></thead><tbody>${body}</tbody></table><div class="v9-table-footer-legend v9-wire-footer-legend" role="note" aria-label="Wire sub-tool legend"><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-ide" style="background:${ideCol}"></span>Antigravity IDE</span><span class="v9-lg-item"><span class="v9-lg-sw v9-wire-dot is-gemini" style="background:${gemCol}"></span>Gemini Web &amp; Cloud</span><span class="v9-lg-item v9-lg-limit"><span class="v9-lg-sw is-limit-line"></span>20 KB Wire Limit</span></div>`;
  }

  function renderWireSchemaHtml(wire, bundle, scopeCtxIn) {
    const hs = (wire && wire.protocol_handshakes) || {}, scopeCtx = scopeCtxIn || resolveMcpScopeContext(bundle);
    const rawServers = [hs.mcp_servers, wire?.mcp_servers, hs.schema_servers, wire?.schema_servers].find(Array.isArray) || [];
    const scopedServers = scopeCtx.active ? collectScopedServers(rawServers, scopeCtx) : rawServers;
    const rawTableRows = scopeCtx.isProjectScoped ? scopedServers.filter((s) => isWorkspaceMcpRow(s)) : scopedServers;
    const dedupMap = new Map();
    rawTableRows.forEach((s) => {
      const name = srvKeyOf(s) || "mcp", key = name.toLowerCase(), isWs = scopeCtx.isProjectScoped || isWorkspaceMcpRow(s);
      const skb = Number((s?.schema_kb != null ? Number(s.schema_kb) : Number(s?.schema_bytes || 0) / 1024).toFixed(1)), tc = Number(s?.tool_count || 0);
      const wsHint = Array.isArray(s?.workspace_names) && s.workspace_names.length ? ` title="${V9.escHtml(s.workspace_names.join(", "))}"` : "";
      const prev = dedupMap.get(key);
      if (!prev || (isWs && !prev.isWs) || skb > prev.schemaKb) dedupMap.set(key, { name, isWs, scopeLabel: isWs ? "Workspace" : "Global", toolCount: tc, schemaKb: skb, wsHint });
    });
    const normRows = Array.from(dedupMap.values());
    const rawCalls = Array.isArray(wire?.window_calls) ? wire.window_calls : (Array.isArray(wire?.recent_calls) ? wire.recent_calls : (Array.isArray(wire?.calls) ? wire.calls : []));
    const scopedCalls = filterScopedWireCalls(rawCalls, scopeCtx, rawTableRows);
    if (!normRows.length && !hs.global_mcp_summary && !hs.workspace_mcp_summary) return { html: "", scopedServers: [], scopedCalls, rawCallsCount: rawCalls.length };
    const totalServers = normRows.length || Number((hs.global_mcp_summary?.server_count || 0) + (hs.workspace_mcp_summary?.server_count || 0));
    const globalCount = normRows.length ? normRows.filter((r) => !r.isWs).length : Number(hs.global_mcp_summary?.server_count || 0);
    const workspaceCount = normRows.length ? normRows.filter((r) => r.isWs).length : Number(hs.workspace_mcp_summary?.server_count || 0);
    const totalTools = normRows.length ? normRows.reduce((a, r) => a + r.toolCount, 0) : Number(hs.total_mcp_tools ?? hs.total_tools ?? 0);
    const totalKb = normRows.length ? Number(normRows.reduce((a, r) => a + r.schemaKb, 0).toFixed(1)) : Number(hs.total_mcp_schema_kb ?? hs.total_schema_kb ?? 0);
    const shownRows = wireServersExpanded ? [...normRows].sort((a, b) => (b.schemaKb - a.schemaKb) || (b.toolCount - a.toolCount) || a.name.localeCompare(b.name)) : [];
    const toggleBtn = normRows.length > 0 ? `<button type="button" id="v9WireShowAllBtn" class="v9-ghost-btn v9-ghost-btn-sm" aria-expanded="${wireServersExpanded ? "true" : "false"}" aria-controls="v9WireServersWrap">${wireServersExpanded ? "Collapse" : `Show All ${V9.fmtNum(totalServers)}`}</button>` : "";
    const rowsHtml = shownRows.map((r) => `<tr><td${r.wsHint}>${V9.escHtml(r.name)}</td><td>${V9.escHtml(r.scopeLabel)}</td><td class="num">${V9.fmtNum(r.toolCount)}</td><td class="num">${fmtKb(r.schemaKb)}</td></tr>`).join("");
    const tableHtml = rowsHtml ? `<div id="v9WireServersWrap" class="va-table-wrap"><table class="va-data-table v9-wire-table"><thead><tr><th scope="col">Server</th><th scope="col">Scope</th><th scope="col" class="num">Tools</th><th scope="col" class="num">Schema KB</th></tr></thead><tbody>${rowsHtml}</tbody></table></div>` : "";
    const metaText = `${V9.fmtNum(totalServers)} Servers \u00b7 ${V9.fmtNum(globalCount)} Global \u00b7 ${V9.fmtNum(workspaceCount)} Workspace \u00b7 ${V9.fmtNum(totalTools)} Tools \u00b7 ${fmtKb(totalKb)}`;
    const actionsHtml = toggleBtn ? `<div class="v9-wire-loaded-actions">${toggleBtn}</div>` : "";
    return { html: `<div id="v9WireMeta" class="v9-wire-loaded-card"><div class="v9-wire-loaded-hdr"><div class="v9-wire-loaded-meta"><strong>Configured IDE MCP Servers</strong><span>${V9.escHtml(metaText)}</span></div>${actionsHtml}</div>${tableHtml}</div>`, scopedServers: rawTableRows, scopedCalls, rawCallsCount: rawCalls.length };
  }

  function bindWireToggleHost(clientHost) {
    if (!clientHost || boundWireHosts.has(clientHost) || typeof clientHost.addEventListener !== "function") return;
    boundWireHosts.add(clientHost);
    clientHost.addEventListener("click", (ev) => {
      if (ev?.target && (ev.target.id === "v9WireShowAllBtn" || ev.target.closest?.("#v9WireShowAllBtn"))) { wireServersExpanded = !wireServersExpanded; if (lastWireBundle) renderWireSection(lastWireBundle); }
    });
  }

  function renderWireClientStripHtml(wire) {
    const entries = Object.entries(wire.by_product || {}), hs = wire.protocol_handshakes || {};
    const buckets = new Map();
    entries.forEach(([name, info]) => {
      const pm = resolveWireProductMeta(name), cur = buckets.get(pm.kind) || { label: pm.label, color: pm.color, calls: 0, kb: 0 };
      cur.calls += Number(info?.calls || 0);
      cur.kb += info?.kb != null ? Number(info.kb) : Number(info?.bytes || 0) / 1024;
      buckets.set(pm.kind, cur);
    });
    const list = buckets.size ? Array.from(buckets.values()) : [{ ...resolveWireProductMeta("Antigravity IDE"), calls: 0, kb: 0 }, { ...resolveWireProductMeta("Gemini Web & Cloud"), calls: 0, kb: 0 }];
    const legItems = list.map((it) => `<span class="v9-wire-client-item"><span class="v9-swatch-dot" style="background:${V9.escHtml(V9.safeCol ? V9.safeCol(it.color) : (/^#[0-9a-f]{3,8}$|^var\(--[\w-]+\)$/i.test(String(it.color || "")) ? it.color : "var(--accent-primary)"))}"></span><span>${V9.escHtml(it.label)}: ${V9.fmtNum(it.calls)} (${fmtKb(it.kb)})</span></span>`).join("");
    const hsTitle = `${hs.calls || 0} calls \u00b7 ${V9.fmtBytes(hs.bytes || 0)} \u00b7 tools/list ${Number(hs.tools_list_kb || 0).toFixed(1)} KB`;
    return `<div class="v9-wire-strip"><div class="v9-wire-clients">${legItems}</div><span class="v9-wire-hs-note va-meta-inline" title="${V9.escHtml(hsTitle)}">Handshakes excluded</span></div>`;
  }

  function setWireLoadingStatus() {
    const subEl = typeof document !== "undefined" ? document.getElementById("v9WireSub") : null;
    const metaEl = typeof document !== "undefined" ? document.getElementById("v9WireMeta") : null;
    const chartEl = typeof document !== "undefined" ? (document.getElementById("v9WireChart") || document.getElementById("v9WireScatterWrap")) : null;
    if (subEl && !String(subEl.textContent || "").includes("Loading")) subEl.textContent = subEl.textContent ? `${subEl.textContent} \u00b7 Loading wire calls...` : "Loading wire calls...";
    if (metaEl) {
      let note = metaEl.querySelector?.(".v9-wire-loading-note");
      if (!note && typeof document.createElement === "function") { note = document.createElement("span"); note.className = "v9-wire-loading-note va-meta-inline"; metaEl.appendChild?.(note); }
      if (note) note.textContent = "Loading wire calls..."; else metaEl.textContent = "Loading wire calls...";
    }
    if (chartEl && !String(chartEl.textContent || "").trim()) chartEl.textContent = "Loading wire calls...";
  }
  function clearWireLoadingStatus(clearSub = true) {
    if (typeof document === "undefined") return;
    document.querySelectorAll?.("#v9WireMeta .v9-wire-loading-note").forEach((n) => n.remove?.());
    const metaEl = document.getElementById("v9WireMeta");
    if (metaEl && /loading wire calls/i.test(String(metaEl.textContent || "")) && !metaEl.children?.length) metaEl.textContent = "";
    [document.getElementById("v9WireChart"), document.getElementById("v9WireScatterWrap")].forEach((el) => {
      if (el && /^\s*loading wire calls/i.test(String(el.textContent || "")) && !el.children?.length) el.textContent = "";
    });
    if (clearSub) {
      const sub = document.getElementById("v9WireSub");
      if (sub && /loading wire calls/i.test(String(sub.textContent || ""))) sub.textContent = String(sub.textContent).replace(/\s*(?:\u00b7|\u2022)?\s*Loading wire calls\.{0,3}/gi, "").trim();
    }
  }
  function triggerWireHydration(b) {
    if (!b || !b.wire_telemetry?.wire_deferred || V9.state?.demoMode || wireHydratingBundle === b) return false;
    const authed = V9.isLiveAuthenticated ? V9.isLiveAuthenticated() : Boolean(V9.state && !V9.state.demoMode && (V9.state.sessionUnlocked || V9.state.passphrase));
    if (!authed) return false;
    const sl = V9.SmartLoader, p = V9.state?.statsParams || { timeframe: V9.state?.timeframe, horizon_mode: V9.state?.mode, offset: V9.state?.offset, anchor_date: V9.state?.anchorDate || "", project_id: V9.state?.soloProject || "" };
    const req = typeof V9.hydrateWireSlice === "function" ? V9.hydrateWireSlice()
      : (sl?.ensureWireSlice && V9.apiFetch ? sl.ensureWireSlice(V9.state?.baseKey || sl.makeBaseKey?.(p) || "", p, V9.apiFetch, b).then((r) => (r && !r.stale ? (b.wire_telemetry && !b.wire_telemetry.wire_deferred ? b : { ...b, wire_telemetry: { ...b.wire_telemetry, ...(r.slice || {}), wire_deferred: false } }) : null)) : null);
    if (!req || typeof req.then !== "function") return false;
    wireHydratingBundle = b; const seq = ++wireHydrateSeq; setWireLoadingStatus();
    req.then((updated) => {
      if (wireHydratingBundle === b) wireHydratingBundle = null;
      if (seq !== wireHydrateSeq) return;
      clearWireLoadingStatus(true);
      const nextB = updated && updated.wire_telemetry ? updated : (V9.state?.bundle || b);
      if (nextB && nextB.wire_telemetry && !nextB.wire_telemetry.wire_deferred) renderWireSection(nextB);
    }).catch(() => { if (wireHydratingBundle === b) { wireHydratingBundle = null; clearWireLoadingStatus(false); const sub = document.getElementById("v9WireSub"); if (sub && /loading/i.test(sub.textContent || "")) sub.textContent = "Wire telemetry unavailable \u2014 retry on scroll."; } });
    return true;
  }
  function renderWireSection(b) {
    lastWireBundle = b;
    if (V9.WireCard?.renderWireSection) return V9.WireCard.renderWireSection(b, { resolveMcpScopeContext, isHandshakeWireCall, collectScopedServers, isWorkspaceMcpRow, srvKeyOf, filterScopedWireCalls, resolveWireProductMeta, fmtKb });
    V9.Charts?.renderWireChart?.(b);
    const wire = (b && b.wire_telemetry) || {}, scopeCtx = resolveMcpScopeContext(b), subEl = document.getElementById("v9WireSub"), clientHost = document.getElementById("v9WireClientHost"), callsHost = document.getElementById("v9WireCallsHost"), callsDrawer = document.getElementById("v9WireCallsDrawer");
    const rawFallback = Array.isArray(wire?.window_calls) ? wire.window_calls : (Array.isArray(wire?.recent_calls) ? wire.recent_calls : (Array.isArray(wire?.calls) ? wire.calls : []));
    const schemaRes = renderWireSchemaHtml(wire, b, scopeCtx), calls = (Array.isArray(schemaRes.scopedCalls) ? schemaRes.scopedCalls : rawFallback).filter((c) => c && !isHandshakeWireCall(c)), subtools = aggregateTopSubtools(wire, calls, scopeCtx, schemaRes.rawCallsCount ?? rawFallback.length);
    const totalCalls = scopeCtx.isProjectScoped ? calls.length : Number(wire.total_recorded_calls || calls.length || 0), plotted = Number(wire.plotted_calls_count || 0);
    const truncNote = !scopeCtx.isProjectScoped && wire.truncated && plotted > 0 && totalCalls > plotted ? ` (${V9.fmtNum(plotted)} of ${V9.fmtNum(totalCalls)} calls plotted)` : "", emptyTxt = scopeCtx.isProjectScoped ? "0 repo-scoped samples" : "Warming up \u2014 0 samples collected";
    if (subEl) subEl.textContent = totalCalls === 0 && !subtools.length ? emptyTxt : `${V9.fmtNum(totalCalls)} calls \u00b7 avg ${(wire.avg_kb || 0).toFixed(2)} KB \u00b7 max ${(wire.max_kb || 0).toFixed(2)} KB \u00b7 ${wire.budget_compliance_pct != null ? `${wire.budget_compliance_pct}%` : "100%"} <= 20 KB${truncNote}${calls.length === 0 && !subtools.length ? ` \u00b7 ${emptyTxt}` : ""}`;
    if (clientHost) { clientHost.innerHTML = `${renderWireClientStripHtml(wire)}${schemaRes.html}`; bindWireToggleHost(clientHost); }
    if (callsDrawer) {
      const sumEl = callsDrawer.querySelector?.("summary");
      if (sumEl) sumEl.textContent = subtools.length ? `Top MCP Sub-Tools (${subtools.length})` : "Top MCP Sub-Tools";
      callsDrawer.hidden = !subtools.length;
      if (!subtools.length) { callsDrawer.open = false; if (callsDrawer.style) callsDrawer.style.display = "none"; callsDrawer.classList?.add("hidden"); callsDrawer.setAttribute?.("hidden", ""); }
      else {
        if (callsDrawer.style) callsDrawer.style.display = ""; callsDrawer.classList?.remove("hidden"); callsDrawer.removeAttribute?.("hidden");
        if (sumEl && !callsDrawer._wireUserBound && typeof sumEl.addEventListener === "function") { callsDrawer._wireUserBound = true; sumEl.addEventListener("click", () => { if (callsDrawer.dataset) callsDrawer.dataset.userToggled = "1"; }); }
        if (!callsDrawer.dataset?.userToggled) callsDrawer.open = true;
      }
    }
    if (callsHost) { callsHost.setAttribute?.("aria-label", "Top MCP Sub-Tools"); callsHost.innerHTML = renderWireSubtoolsHtml(subtools, !callsDrawer); }
  }
  function renderActivityByHourSection(b) {
    const cadSub = document.getElementById("v9CadenceSub"), cadFoot = document.getElementById("v9CadenceFoot");
    if (cadSub) cadSub.textContent = "Tokens \u2191 \u00b7 Steps \u2193 \u00b7 Span Avg vs. 7d & 5h";
    if (cadFoot) { cadFoot.textContent = ""; cadFoot.hidden = true; cadFoot.classList?.add?.("hidden"); }
    V9.WorkloadUnified?.syncCadenceCard?.(b);
  }
  function renderHealthSection(b) {
    if (typeof V9.ProfileDrawer?.renderHealthDrawer === "function") return V9.ProfileDrawer.renderHealthDrawer(b);
    const drawerEl = typeof document !== "undefined" ? document.getElementById("v9HealthDrawer") : null, av = typeof document !== "undefined" ? document.getElementById("v9AnalyticsView") : null;
    if (drawerEl && av && typeof av.contains === "function" && av.contains(drawerEl)) return false;
    if (b && b.project_scope && V9.ProjectView && V9.ProjectView.renderProjectHealthDrawer(b)) return;
    const titleEl = document.getElementById("v9HealthDrawerTitle"), sumEl = document.getElementById("v9HealthSummary"), bodyEl = document.getElementById("v9HealthBody");
    if (titleEl) titleEl.textContent = "Workstation Code Health, Routing & 3-2-1 Backup";
    const ch = (b && b.code_health) || {}, rt = (b && b.routing_telemetry) || {}, bk = (b && b.backup_321) || {}, mh = ch.modular_hygiene || {};
    if (sumEl) sumEl.textContent = `${mh.compliant_500 || 0}/${mh.total_modules || 0} <=500L \u00b7 ${Number(mh.violations_over_650 || 0)} >650L \u00b7 Slots ${rt.active_slots || 0} \u00b7 Backup ${bk.short_sha || "\u2014"}`;
    if (!bodyEl) return;
    const watch = Array.isArray(mh.watchlist_and_exceptions) ? mh.watchlist_and_exceptions.slice(0, 12) : [];
    bodyEl.innerHTML = `<div class="v9-health-strip" style="padding-block:0.5rem"><span>Release: ${V9.escHtml((ch.version && ch.version.status_label) || (b && b.version) || "5.0.0")}</span><span>Praxis Symbols: ${(ch.polyglot_health && ch.polyglot_health.total_symbols) || 0}</span><span>Pinned Slots: ${rt.active_slots || 0} (${rt.pinned_calls || 0} pinned / ${rt.auto_resolved_calls || 0} auto)</span><span>3-2-1 Backup: ${V9.escHtml(bk.status_label || "\u2014")} (${V9.escHtml(bk.age || "\u2014")})</span></div><div class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Module size watchlist"><table class="v9-table booktabs"><thead><tr><th>Module</th><th class="num">Lines</th><th class="num">Sym</th><th>Status</th></tr></thead><tbody>${watch.map((m) => { const full = String((m && m.name) || ""); return `<tr><td title="${V9.escHtml(full)}">${V9.escHtml(full.replace(/^(?:src\/agy_nexus\/|web\/v9\/|tests\/|scripts\/)/, ""))}</td><td class="num">${m.lines || 0}</td><td class="num">${m.symbols || 0}</td><td><span class="va-pill" data-variant="status" data-state="${m.lines > 650 ? "fault" : (m.lines > 500 ? "warn" : "nominal")}">${V9.escHtml(m.status || "ok")}</span></td></tr>`; }).join("")}</tbody></table></div>`;
  }
  function isAboveOrNearFold(el) {
    if (!el || typeof el.getBoundingClientRect !== "function") return true;
    const r = el.getBoundingClientRect(), vh = Number((typeof window !== "undefined" && window.innerHeight) || 900);
    return !r || (r.top === 0 && r.bottom === 0 && r.height === 0) || r.top <= vh + 350;
  }
  function flushHydratedTargets(targets) {
    const curB = hydrationState.bundle;
    if (!curB || (!(V9.isLiveAuthenticated ? V9.isLiveAuthenticated() : Boolean(V9.state && !V9.state.demoMode && (V9.state.sessionUnlocked || V9.state.passphrase))) && !V9.state?.demoMode)) return;
    let needsChartSync = false;
    (targets || []).forEach((target) => {
      if (!target) return;
      hydrationState.io?.unobserve?.(target);
      const meta = hydrationMeta.get(target);
      if (!meta) return;
      hydrationMeta.delete(target); meta.markHydrated(); meta.hydrate(curB);
      if (meta.hasChart) needsChartSync = true;
    });
    if (needsChartSync && V9.Charts && typeof V9.Charts.renderAllCharts === "function") V9.Charts.renderAllCharts(curB);
  }
  function flushVisibleDeferred() {
    if (!hydrationState.bundle) return;
    const isHidden = typeof document !== "undefined" && Boolean(document.hidden), ready = [];
    hydrationState.nodes.forEach((n) => { if (n && hydrationMeta.has(n) && (isHidden || isAboveOrNearFold(n))) ready.push(n); });
    if (ready.length) flushHydratedTargets(ready);
    if (!isHidden && lastWireBundle?.wire_telemetry?.wire_deferred && !V9.state?.demoMode) {
      const wc = typeof document !== "undefined" ? document.getElementById("v9WireCard") : null;
      if (wc && isAboveOrNearFold(wc)) triggerWireHydration(lastWireBundle);
    }
  }
  function bindHydrationListeners() {
    if (hydrationState.listenersBound) return;
    hydrationState.listenersBound = true;
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") { window.addEventListener("scroll", flushVisibleDeferred, { passive: true }); window.addEventListener("resize", flushVisibleDeferred, { passive: true }); }
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") document.addEventListener("visibilitychange", flushVisibleDeferred);
  }
  function getBelowFoldObserver() {
    const IO = typeof IntersectionObserver === "function" ? IntersectionObserver : (typeof window !== "undefined" && typeof window.IntersectionObserver === "function" ? window.IntersectionObserver : null);
    if (!IO) return null;
    if (hydrationState.io && hydrationState.ioCtor === IO) return hydrationState.io;
    hydrationState.ioCtor = IO;
    hydrationState.io = new IO((entries) => {
      const hit = (entries || []).filter((e) => e && (e.isIntersecting || e.intersectionRatio > 0)).map((e) => e.target);
      if (hit.length) flushHydratedTargets(hit);
      if (hit.some((t) => t && t.id === "v9WireCard") && lastWireBundle?.wire_telemetry?.wire_deferred && !V9.state?.demoMode) triggerWireHydration(lastWireBundle);
    }, { rootMargin: "350px 0px" });
    return hydrationState.io;
  }
  function resetHydration() {
    const clr = (n) => { if (!n) return; hydrationMeta.delete(n); n.removeAttribute?.("data-v9-below-fold"); if (!n.dataset) n.dataset = {}; n.dataset.v9Hydrated = "0"; };
    wireHydrateSeq += 1; wireHydratingBundle = null; lastWireBundle = null;
    hydrationState.bundle = null; hydrationState.io?.disconnect?.(); hydrationState.io = null; hydrationState.ioCtor = null;
    hydrationState.nodes.forEach(clr); hydrationState.nodes.clear();
    if (typeof document !== "undefined") document.querySelectorAll?.("[data-v9-below-fold]")?.forEach(clr); V9.SpeedCard?.reset?.(); V9.TaskSizeCard?.reset?.(); V9.CidrRadar?.reset?.(); V9.PlotHelp?.close?.(false); V9.WorkloadUnified?.reset?.();
  }
  function scheduleBelowFoldGroup(spec, viewB, io) {
    const el = spec.getEl();
    if (el) hydrationState.nodes.add(el);
    spec.nodes().forEach((n) => { if (n) hydrationState.nodes.add(n); });
    const markHydrated = () => spec.nodes().forEach((n) => { if (n) { if (!n.dataset) n.dataset = {}; n.dataset.v9Hydrated = "1"; n.removeAttribute?.("data-v9-below-fold"); } });
    const hydrateNow = () => { io?.unobserve?.(el); hydrationMeta.delete(el); markHydrated(); spec.hydrate(viewB); };
    if (spec.forceSync && spec.forceSync(viewB)) { hydrateNow(); return; }
    if (spec.preShow) spec.preShow(el);
    if (spec.isCleared?.() && el?.dataset) el.dataset.v9Hydrated = "0";
    const alreadyHydrated = Boolean(el?.dataset?.v9Hydrated === "1"), isHidden = typeof document !== "undefined" && Boolean(document.hidden);
    if (!io || !el || alreadyHydrated || isHidden || isAboveOrNearFold(el)) {
      hydrateNow();
      if (el?.id === "v9WireCard" && viewB?.wire_telemetry?.wire_deferred && !V9.state?.demoMode) {
        if (!isHidden && isAboveOrNearFold(el)) triggerWireHydration(lastWireBundle || viewB); else io?.observe?.(el);
      }
      return;
    }
    if (!el.dataset) el.dataset = {};
    el.dataset.v9Hydrated = "0"; el.setAttribute?.("data-v9-below-fold", "1");
    hydrationMeta.set(el, { hydrate: spec.hydrate, markHydrated, hasChart: spec.hasChart });
    io.observe(el);
  }
  function hydrateBelowFoldSections(viewB, actions) {
    hydrationState.bundle = viewB; bindHydrationListeners();
    const io = getBelowFoldObserver(), get = (id) => document.getElementById(id), av = get("v9AnalyticsView");
    const speedCard = get("v9SpeedCard"), taskSizeCard = get("v9TaskSizeCard"), secPair = get("v9SecondaryPair"), cadCard = get("v9CadenceCard"), wireCard = get("v9WireCard"), cidrRadarCard = get("v9CidrRadarCard"), healthCard = get("v9HealthCard"), errCard = get("v9ErrorsCard");
    if (typeof V9.ProfileDrawer?.renderHealthDrawer === "function") V9.ProfileDrawer.renderHealthDrawer(viewB);
    const groups = [
      ...(speedCard ? [{ getEl: () => speedCard, nodes: () => [speedCard], hasChart: false, isCleared: () => Boolean(speedCard.innerHTML === ""), hydrate: (b) => V9.SpeedCard?.render?.(b, actions || {}) }] : []),
      ...(taskSizeCard ? [{ getEl: () => taskSizeCard, nodes: () => [taskSizeCard], hasChart: false, isCleared: () => Boolean(taskSizeCard.innerHTML === ""), hydrate: (b) => V9.TaskSizeCard?.render?.(b, actions || {}) }] : []),
      { getEl: () => errCard, nodes: () => [errCard], hasChart: true, forceSync: (b) => !b || !b.error_summary, preShow: (el) => el?.classList?.remove?.("hidden"), isCleared: () => Boolean(errCard && errCard.innerHTML === ""), hydrate: (b) => V9.ErrorsCard?.render?.(b) },
      ...(secPair ? [{ getEl: () => secPair, nodes: () => [secPair, cadCard, get("v9BillingCard")], hasChart: true, isCleared: () => Boolean(get("v9BillingBody")?.innerHTML === ""), hydrate: (b) => { V9.Billing?.renderBillingCard?.(b); renderActivityByHourSection(b); } }]
        : [{ getEl: () => cadCard, nodes: () => [cadCard], hasChart: true, isCleared: () => Boolean(get("v9CadenceChart")?.innerHTML === ""), hydrate: (b) => renderActivityByHourSection(b) }]),
      { getEl: () => wireCard, nodes: () => [wireCard], hasChart: true, isCleared: () => Boolean(get("v9WireClientHost")?.innerHTML === ""), hydrate: (b) => renderWireSection(b) },
      ...(cidrRadarCard ? [{ getEl: () => cidrRadarCard, nodes: () => [cidrRadarCard], hasChart: true, isCleared: () => Boolean(cidrRadarCard.innerHTML === ""), hydrate: (b) => V9.CidrRadar?.render?.(b) }] : []),
    ];
    if (healthCard && !(av && typeof av.contains === "function" && av.contains(healthCard)) && typeof V9.ProfileDrawer?.renderHealthDrawer !== "function") {
      groups.push({ getEl: () => healthCard, nodes: () => [healthCard], hasChart: false, isCleared: () => Boolean(get("v9HealthBody")?.innerHTML === ""), hydrate: (b) => renderHealthSection(b) });
    }
    groups.forEach((spec) => scheduleBelowFoldGroup(spec, viewB, io));
  }
  const parseIsoParts = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || "")); return m ? { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) } : null; };
  function formatShortSpan(startIso, endIso) {
    const s = parseIsoParts(startIso), e = parseIsoParts(endIso);
    if (!s || !e) return "";
    const sm = SHORT_MONTHS[s.m - 1] || "", em = SHORT_MONTHS[e.m - 1] || "";
    if (s.y === e.y && s.m === e.m && s.d === e.d) return `${sm} ${s.d}`;
    return s.y === e.y && s.m === e.m ? `${sm} ${s.d}\u2013${e.d}` : `${sm} ${s.d}\u2013${em} ${e.d}`;
  }

  function formatPeriodLabels(p, bundle) {
    const period = p || {}, tf = period.timeframe || V9.state?.timeframe || "month", hm = period.horizon_mode || V9.state?.mode || "to_date";
    const off = period.offset != null ? Number(period.offset) : Number(V9.state?.offset || 0), span = formatShortSpan(period.start_date, period.end_date);
    const lbl = String(period.label || "").trim(), rawTag = typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag({ period }) : "", tag = rawTag && rawTag !== "Span" ? rawTag : "";
    let longPrefix = lbl || "Window", shortPrefix = longPrefix;
    if (hm === "rolling") {
      const rTok = { week: "7d", month: "30d", quarter: "90d", year: "52w" }[tf] || "52w";
      longPrefix = off === 0 ? `Last ${rTok}` : rTok; shortPrefix = tag || rTok;
    } else if (tf === "day") {
      longPrefix = off === 0 ? "Today" : (lbl || "Day"); shortPrefix = off === 0 ? "Today" : (span ? "" : (lbl || "Day"));
    } else if (tf === "week") {
      shortPrefix = off === 0 ? (tag || "WTD") : (lbl.split(" ")[0] || "Wk");
      if (!lbl || (off === 0 && /^WTD\s*\(/i.test(lbl))) longPrefix = shortPrefix;
    } else if (tf === "month") {
      shortPrefix = off === 0 ? (tag || "MTD") : (lbl.split(" ")[0] || "Mon");
      if (!lbl) longPrefix = shortPrefix;
    } else if (tf === "quarter") {
      shortPrefix = off === 0 ? (tag || "QTD") : (lbl.split(" ").pop() || "Qtr");
      if (!lbl) longPrefix = shortPrefix;
    } else if (tf === "year") {
      longPrefix = off === 0 ? `${lbl || "Year"} YTD` : (lbl || "Year"); shortPrefix = off === 0 ? (tag || "YTD") : (lbl || "Year");
    } else if (tag) { shortPrefix = tag; if (!lbl) longPrefix = tag; }
    const rawDays = period.active_days ?? bundle?.kpis?.active_days, daysNum = rawDays != null && Number.isFinite(Number(rawDays)) ? Math.max(0, Math.round(Number(rawDays))) : null;
    const daysTxt = daysNum != null ? (typeof V9.formatActiveDaysText === "function" ? V9.formatActiveDaysText(daysNum) : `${daysNum} active ${daysNum === 1 ? "day" : "days"}`) : "";
    return {
      longText: span ? (tf === "day" && off !== 0 && lbl ? longPrefix : `${longPrefix} \u00b7 ${span}`) : longPrefix,
      shortText: span ? (shortPrefix ? `${shortPrefix} \u00b7 ${span}` : span) : shortPrefix,
      fullTitle: `${lbl || longPrefix}${period.start_date ? ` (${period.start_date} .. ${period.end_date || ""})` : ""}${daysTxt ? ` \u00b7 ${daysTxt}` : ""}`,
    };
  }

  function renderAnalytics(b, rerenderFn, actions) {
    V9.CatalogBanner?.render?.(b, { onReload: actions && actions.reloadStats });
    renderKpiCards(b); V9.LiveQuota?.render?.(b); V9.EfficiencyCard?.render?.(b);
    V9.WorkloadTables?.renderModelSection?.(b, rerenderFn); V9.WorkloadTables?.renderSubagentSection?.(b, rerenderFn);
    V9.ProjectView?.renderProjectsOrSessionsCard?.(b, actions || {});
    V9.WorkloadUnified?.sync?.(b, rerenderFn, actions || {});
    if (!document.getElementById("v9SpeedCard")) V9.SpeedCard?.render?.(b, actions || {});
    if (!document.getElementById("v9TaskSizeCard")) V9.TaskSizeCard?.render?.(b, actions || {});
    syncCadenceTags(b); renderActivityByHourSection(b);
    V9.QuotaCaret?.bindCaretToggle?.(() => V9.Charts?.renderAllCharts?.((V9.state && V9.state.bundle) || b));
    hydrateBelowFoldSections(b, actions);
    const heatHdr = document.getElementById("v9HeatHeading");
    if (heatHdr) heatHdr.textContent = (b && b.project_scope) ? "Project Activity Heatmap" : "Activity Heatmap";
    const baseFmt = formatPeriodLabels((b && b.period) || {}, b), effRes = resolveEffResolution(b, true);
    const fmt = (effRes && V9.PeriodGrid?.formatTriggerLabels) ? V9.PeriodGrid.formatTriggerLabels(baseFmt, effRes, b?.period) : baseFmt;
    const trigLabel = document.getElementById("v9PeriodTriggerLabel"), trigBtn = document.getElementById("v9PeriodPickerBtn");
    if (trigLabel) trigLabel.innerHTML = `<span class="v9-p-long">${V9.escHtml(fmt.longText)}</span><span class="v9-p-short" aria-hidden="true">${V9.escHtml(fmt.shortText)}</span>`;
    if (trigBtn) trigBtn.title = fmt.fullTitle; V9.PlotHelp?.attachAll?.();
  }
  V9.Analytics = {
    renderAnalytics, renderKpiCards, renderBootSummary,
    formatResetCountdown, formatSnapshotAge,
    formatShortSpan, formatPeriodLabels, resolveCadenceTag, syncCadenceTags,
    renderWireSchemaHtml, renderWireSection, renderActivityByHourSection, renderHealthSection, resetHydration, humanizeSnakeCase, isHandshakeWireCall,
  };
})();
