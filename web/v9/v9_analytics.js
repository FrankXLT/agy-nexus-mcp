/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Analytics Orchestration, Cadence Sync, Wire Schemas & Atomic Hydration */
(() => {
  const V9 = window.AgyV9;
  const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const hydrationMeta = new WeakMap(), boundWireHosts = new WeakSet();
  let hydrationState = { bundle: null, io: null, ioCtor: null, nodes: new Set() };
  let wireServersExpanded = false, lastWireBundle = null;

  function formatResetCountdown(bucket, kind) {
    if (!bucket || typeof bucket !== "object") return "No LS data";
    if (!bucket.has_active_reset || !bucket.reset_time) {
      return Number(bucket.used_pct || 0) > 0.05 ? "Active · no timer" : "Standby · 100% left";
    }
    const targetMs = Date.parse(String(bucket.reset_time));
    if (!Number.isFinite(targetMs)) return "Timer active";
    const diffMs = targetMs - Date.now();
    if (diffMs <= 0) return "Reset due";
    const totalMin = Math.max(1, Math.floor(diffMs / 60000));
    const totalHr = Math.floor(totalMin / 60), remMin = totalMin % 60;
    const days = Math.floor(totalHr / 24), remHr = totalHr % 24;
    const rel = days >= 1 ? `in ${days}d ${remHr}h` : (totalHr >= 1 ? `in ${totalHr}h ${remMin}m` : `in ${totalMin}m`);
    let clock = "";
    try {
      const targetDate = new Date(targetMs);
      const fmtOpts = (kind === "weekly" || days >= 1)
        ? { weekday: "short", hour: "numeric", minute: "2-digit" }
        : { hour: "numeric", minute: "2-digit" };
      clock = (V9 && typeof V9.fmtClock === "function")
        ? V9.fmtClock(targetDate, fmtOpts)
        : new Intl.DateTimeFormat(undefined, fmtOpts).format(targetDate);
    } catch (_err) { clock = ""; }
    return clock ? `${rel} (${clock})` : rel;
  }

  function formatSnapshotAge(ageSec) {
    if (ageSec == null || !Number.isFinite(Number(ageSec))) return "offline";
    const s = Math.max(0, Number(ageSec));
    if (s < 90) return "live";
    if (s < 3600) return `${Math.round(s / 60)}m ago`;
    if (s < 86400) return `${Math.round(s / 3600)}h ago`;
    return `${Math.round(s / 86400)}d ago`;
  }

  function renderKpiCards(b) {
    const grid = document.getElementById("v9KpiGrid");
    if (!grid) return;
    if (b && b.project_scope && V9.ProjectView && V9.ProjectView.renderProjectKpis(b)) return;
    if (grid.classList) grid.classList.remove("is-two-up");
    const metric = (V9.state && V9.state.metric) || "steps";
    if (V9.QuotaCards && V9.QuotaCards.renderFourTileSummaryStrip) {
      V9.QuotaCards.renderFourTileSummaryStrip(b, metric);
    }
  }

  function renderBootSummary(bootDoc) {
    if (!bootDoc) return;
    if (V9.state && V9.state.soloProject) return;
    const metric = (V9.state && V9.state.metric) || "steps";
    if (V9.QuotaCards && V9.QuotaCards.renderBootSummary) {
      V9.QuotaCards.renderBootSummary(bootDoc, metric);
    }
  }

  function resolveCadenceTag(b) {
    const ms = (b && (b.model_series || b.velocity_series || b.subagent_series)) || {};
    const p = (b && b.period) || {};
    const msRes = String(ms.resolution || "").toLowerCase(), pRes = String(p.resolution || "").toLowerCase();
    const dates = Array.isArray(ms.dates) ? ms.dates : [];
    if (dates.length) {
      const daySet = new Set();
      let hasHours = false;
      dates.forEach((d) => {
        const s = String(d || "").trim();
        if (/(?:T|\s)\d{2}(?::\d{2})?$/.test(s)) hasHours = true;
        daySet.add(s.slice(0, 10));
      });
      if (daySet.size > 92 || msRes.includes("week") || pRes.includes("week") || Number(ms.step_hours || 0) >= 168) return "(Weekly)";
      if (daySet.size <= 3 && (hasHours || msRes === "1h" || msRes === "hourly" || pRes === "1h" || pRes === "hourly")) return "(Hourly)";
      return "(Daily)";
    }
    if (msRes.includes("week") || pRes.includes("week") || Number(ms.step_hours || 0) >= 168) return "(Weekly)";
    if (msRes === "1h" || msRes.includes("hour") || pRes === "1h" || pRes.includes("hour") || Number(ms.step_hours || 0) === 1) return "(Hourly)";
    const tf = String(p.timeframe || (V9.state && V9.state.timeframe) || "").toLowerCase();
    const days = Number(p.total_days || p.window_days || 0);
    return tf === "year" && (days === 0 || days > 92) ? "(Weekly)" : "(Daily)";
  }

  function syncCadenceTags(viewB) {
    const opM = V9.state?.metric === "tokens" ? "tokens" : "steps";
    const tagText = resolveCadenceTag(viewB);
    ["v9ModelCadenceTag", "v9SubCadenceTag"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) { el.textContent = tagText; if (el.dataset) el.dataset.metric = opM; }
    });
    const projTag = document.getElementById("v9ProjCadenceTag"), projTitle = document.getElementById("v9ProjPlotTitle");
    if (projTag) {
      projTag.textContent = tagText;
      if (projTag.dataset) projTag.dataset.metric = opM;
    } else if (projTitle) {
      const base = String(projTitle.textContent || "").replace(/\s*\((?:Hourly|Daily|Weekly)\)\s*$/i, "").trim()
        || (viewB && viewB.project_scope ? "Project Sessions" : "Top Projects");
      if (typeof projTitle.innerHTML === "string" && typeof document.createElement === "function") {
        projTitle.innerHTML = `<span id="v9ProjPlotLabel">${V9.escHtml(base)}</span> <span id="v9ProjCadenceTag" class="v9-cadence-tag" data-metric="${opM}">${V9.escHtml(tagText)}</span>`;
      }
      if (!String(projTitle.textContent || "").includes(tagText)) projTitle.textContent = `${base} ${tagText}`;
    }
  }

  const isWorkspaceMcpRow = (s) => Boolean(s && String(s.scope || "").toLowerCase() === "workspace");

  function resolveMcpScopeContext(bundle) {
    const ps = (bundle && bundle.project_scope) || null;
    const activePid = String((ps && ps.project_id) || (V9.state && (V9.state.selectedProjectId || V9.state.soloProject)) || "").trim();
    const wsPath = String((ps && (ps.workspace_path || ps.code_health?.workspace_path)) || "").trim().replace(/\/+$/, "");
    const tokens = new Set([activePid, wsPath, wsPath ? wsPath.split("/").pop() : "", String((ps && ps.project_name) || "").trim()].filter(Boolean).map((x) => x.toLowerCase()));
    const wsList = Array.isArray(ps && ps.workspace_mcp_servers) ? ps.workspace_mcp_servers : null, wsServerKeys = new Set();
    (wsList || []).forEach((item) => {
      const k = typeof item === "string" ? item : (item && (item.server || item.name || item.key));
      if (k) wsServerKeys.add(String(k).trim().toLowerCase());
    });
    return { active: Boolean(ps || activePid), isProjectScoped: Boolean(ps), tokens, wsList, wsServerKeys };
  }

  function matchesActiveProjectScope(s, scopeCtx) {
    if (!s || !scopeCtx || !scopeCtx.active) return true;
    const srvKey = String(s.server || s.name || s.key || "").trim().toLowerCase();
    const inWsList = Boolean(srvKey && scopeCtx.wsServerKeys && scopeCtx.wsServerKeys.has(srvKey));
    if (!isWorkspaceMcpRow(s)) return scopeCtx.isProjectScoped ? inWsList : true;
    if (inWsList) return true;
    if (Array.isArray(scopeCtx.wsList) && scopeCtx.wsList.length === 0) return false;
    const tokens = scopeCtx.tokens, pids = Array.isArray(s.project_ids) ? s.project_ids : [], wNames = Array.isArray(s.workspace_names) ? s.workspace_names : [], wPaths = Array.isArray(s.workspaces) ? s.workspaces : [];
    const hitId = pids.some((id) => tokens.has(String(id || "").trim().toLowerCase()));
    const hitName = wNames.some((n) => tokens.has(String(n || "").trim().toLowerCase()));
    const hitPath = wPaths.some((p) => { const norm = String(p || "").trim().replace(/\/+$/, "").toLowerCase(), base = norm ? norm.split("/").pop() : ""; return (norm && tokens.has(norm)) || (base && tokens.has(base)); });
    return hitId || hitName || hitPath || Boolean(s.project_id && tokens.has(String(s.project_id).trim().toLowerCase()));
  }

  const WIRE_TOKENS = { unused_mcps: "Unused MCPs", active_run_errors: "Active-Run Errors", timeout_stream_drop: "Timeout or Stream Drop", provider_overload_5xx: "Provider Overload 5xx", failed_tool_steps: "Failed Tool Steps", startup_probes: "Startup Probes" };
  const WIRE_ACRO = new Set(["mcp", "mcps", "kb", "mb", "gb", "api", "id", "ls", "ui", "rpc", "sse", "ide"]);
  const fmtKb = (kb) => `${Number(kb || 0).toFixed(1)} KB`, srvKeyOf = (s) => String((s && (s.server || s.name || s.key)) || "").trim();

  function humanizeSnakeCase(text) {
    const raw = String(text == null ? "" : text);
    if (!raw) return "";
    return raw.replace(/(?<![./])\b([a-z0-9]+(?:_[a-z0-9]+)+)\b(?!\.[a-z0-9]{1,6}\b)/gi, (tok) => {
      const low = tok.toLowerCase();
      return WIRE_TOKENS[low] || low.split("_").filter(Boolean).map((w) => (WIRE_ACRO.has(w) ? (w === "mcps" ? "MCPs" : w.toUpperCase()) : (/^\d+(?:xx|s|ms|kb)?$/i.test(w) ? w : w[0].toUpperCase() + w.slice(1)))).join(" ");
    });
  }

  function normalizeWireClientName(name) {
    const clean = humanizeSnakeCase(String(name || "").trim());
    return !clean ? "MCP Client" : (/gemini\s*web\s*\/\s*cloud/i.test(clean) ? "Gemini Web and Cloud" : clean);
  }

  function matchToolToServer(toolOrRpc, names) {
    const tool = String(toolOrRpc || "").trim().toLowerCase();
    for (const name of names) {
      const norm = name.replace(/[^a-z0-9]+/g, "_");
      if (tool.startsWith(`mcp_${name}_`) || tool.startsWith(`mcp_${norm}_`) || tool.startsWith(`${name}/`) || tool.startsWith(`${name}:`) || tool === name) return name;
    }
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
  function isHandshakeWireCall(c) {
    if (!c || typeof c !== "object") return true;
    return [c.rpc, c.tool, c.method, c.server].some((v) => {
      const raw = String(v == null ? "" : v).trim();
      return raw === "-" || HS_WIRE_RE.test(raw);
    });
  }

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

  function renderWireSchemaHtml(wire, bundle, scopeCtxIn) {
    const hs = (wire && wire.protocol_handshakes) || {}, scopeCtx = scopeCtxIn || resolveMcpScopeContext(bundle);
    const rawServers = [hs.mcp_servers, wire?.mcp_servers, hs.schema_servers, wire?.schema_servers].find(Array.isArray) || [];
    const scopedServers = scopeCtx.active ? collectScopedServers(rawServers, scopeCtx) : rawServers;
    const tableRows = scopeCtx.isProjectScoped ? scopedServers.filter((s) => isWorkspaceMcpRow(s)) : scopedServers;
    const rawCalls = Array.isArray(wire?.recent_calls) ? wire.recent_calls : (Array.isArray(wire?.calls) ? wire.calls : []);
    const scopedCalls = filterScopedWireCalls(rawCalls, scopeCtx, tableRows);
    const normRows = tableRows.map((s) => {
      const name = srvKeyOf(s) || "mcp", isWs = scopeCtx.isProjectScoped || isWorkspaceMcpRow(s);
      const skb = Number((s?.schema_kb != null ? Number(s.schema_kb) : Number(s?.schema_bytes || 0) / 1024).toFixed(1));
      const wsHint = Array.isArray(s?.workspace_names) && s.workspace_names.length ? ` title="${V9.escHtml(s.workspace_names.join(", "))}"` : "";
      return { name, isWs, scopeLabel: isWs ? "Workspace" : "Global", toolCount: Number(s?.tool_count || 0), schemaKb: skb, wsHint };
    });
    if (!normRows.length && !hs.global_mcp_summary && !hs.workspace_mcp_summary) return { html: "", scopedServers: [], scopedCalls };
    const totalServers = normRows.length || Number((hs.global_mcp_summary?.server_count || 0) + (hs.workspace_mcp_summary?.server_count || 0));
    const globalCount = normRows.length ? normRows.filter((r) => !r.isWs).length : Number(hs.global_mcp_summary?.server_count || 0);
    const workspaceCount = normRows.length ? normRows.filter((r) => r.isWs).length : Number(hs.workspace_mcp_summary?.server_count || 0);
    const totalTools = normRows.length ? normRows.reduce((a, r) => a + r.toolCount, 0) : Number(hs.total_mcp_tools ?? hs.total_tools ?? 0);
    const totalKb = normRows.length ? Number(normRows.reduce((a, r) => a + r.schemaKb, 0).toFixed(1)) : Number(hs.total_mcp_schema_kb ?? hs.total_schema_kb ?? 0);
    const shownRows = wireServersExpanded
      ? [...normRows].sort((a, b) => (b.schemaKb - a.schemaKb) || (b.toolCount - a.toolCount) || a.name.localeCompare(b.name))
      : [];
    const toggleBtn = normRows.length > 0
      ? `<button type="button" id="v9WireShowAllBtn" class="v9-ghost-btn v9-ghost-btn-sm" aria-expanded="${wireServersExpanded ? "true" : "false"}" aria-controls="v9WireServersWrap">${wireServersExpanded ? "Collapse" : `Show All ${V9.fmtNum(totalServers)}`}</button>`
      : "";
    const rowsHtml = shownRows.map((r) => `<tr><td${r.wsHint}>${V9.escHtml(r.name)}</td><td>${V9.escHtml(r.scopeLabel)}</td><td class="num">${V9.fmtNum(r.toolCount)}</td><td class="num">${fmtKb(r.schemaKb)}</td></tr>`).join("");
    const tableHtml = rowsHtml ? `<div id="v9WireServersWrap" class="va-table-wrap"><table class="va-data-table v9-wire-table"><thead><tr><th scope="col">Server</th><th scope="col">Scope</th><th scope="col" class="num">Tools</th><th scope="col" class="num">Schema KB</th></tr></thead><tbody>${rowsHtml}</tbody></table></div>` : "";
    const metaText = `${V9.fmtNum(totalServers)} Servers · ${V9.fmtNum(globalCount)} Global · ${V9.fmtNum(workspaceCount)} Workspace · ${V9.fmtNum(totalTools)} Tools · ${fmtKb(totalKb)}`;
    const actionsHtml = toggleBtn ? `<div class="v9-wire-loaded-actions">${toggleBtn}</div>` : "";
    return { html: `<div id="v9WireMeta" class="v9-wire-loaded-card"><div class="v9-wire-loaded-hdr"><div class="v9-wire-loaded-meta"><strong>Configured IDE MCP Servers</strong><span>${V9.escHtml(metaText)}</span></div>${actionsHtml}</div>${tableHtml}</div>`, scopedServers: tableRows, scopedCalls };
  }

  function bindWireToggleHost(clientHost) {
    if (!clientHost || boundWireHosts.has(clientHost) || typeof clientHost.addEventListener !== "function") return;
    boundWireHosts.add(clientHost);
    clientHost.addEventListener("click", (ev) => {
      if (ev?.target && (ev.target.id === "v9WireShowAllBtn" || ev.target.closest?.("#v9WireShowAllBtn"))) { wireServersExpanded = !wireServersExpanded; if (lastWireBundle) renderWireSection(lastWireBundle); }
    });
  }

  function renderWireSection(b) {
    lastWireBundle = b;
    const wire = (b && b.wire_telemetry) || {}, scopeCtx = resolveMcpScopeContext(b);
    const subEl = document.getElementById("v9WireSub"), clientHost = document.getElementById("v9WireClientHost"), callsHost = document.getElementById("v9WireCallsHost"), callsDrawer = document.getElementById("v9WireCallsDrawer");
    const rawFallback = Array.isArray(wire?.recent_calls) ? wire.recent_calls : (Array.isArray(wire?.calls) ? wire.calls : []);
    const schemaRes = renderWireSchemaHtml(wire, b, scopeCtx), calls = (Array.isArray(schemaRes.scopedCalls) ? schemaRes.scopedCalls : rawFallback).filter((c) => c && !isHandshakeWireCall(c)), totalCalls = scopeCtx.isProjectScoped ? calls.length : Number(wire.total_recorded_calls || calls.length || 0);
    if (subEl) subEl.textContent = `${totalCalls} calls · avg ${(wire.avg_kb || 0).toFixed(2)} KB · max ${(wire.max_kb || 0).toFixed(2)} KB · ${wire.budget_compliance_pct != null ? `${wire.budget_compliance_pct}%` : "100%"} <= 20 KB${calls.length === 0 ? (scopeCtx.isProjectScoped ? " · 0 repo-scoped samples" : " · Warming up — 0 samples collected") : ""}`;
    if (clientHost) {
      const entries = Object.entries(wire.by_product || {}), hs = wire.protocol_handshakes || {};
      const legItems = entries.length
        ? entries.map(([name, info], idx) => `<span class="v9-wire-client-item"><span class="v9-swatch-dot" style="background:${V9.getSeriesColor(idx)}"></span><span>${V9.escHtml(normalizeWireClientName(name))}: ${V9.fmtNum(info?.calls || 0)} (${fmtKb(info?.kb != null ? info.kb : Number(info?.bytes || 0) / 1024)})</span></span>`).join("")
        : `<span class="v9-wire-client-item"><span class="v9-swatch-dot" style="background:${V9.getSeriesColor(0)}"></span><span>Antigravity IDE: 0 (0.0 KB)</span></span><span class="v9-wire-client-item"><span class="v9-swatch-dot" style="background:${V9.getSeriesColor(1)}"></span><span>Gemini Web and Cloud: 0 (0.0 KB)</span></span>`;
      const hsTitle = `${hs.calls || 0} calls · ${V9.fmtBytes(hs.bytes || 0)} · tools/list ${Number(hs.tools_list_kb || 0).toFixed(1)} KB`;
      clientHost.innerHTML = `<div class="v9-wire-strip"><div class="v9-wire-clients">${legItems}</div><span class="v9-wire-hs-note va-meta-inline" title="${V9.escHtml(hsTitle)}">Handshakes excluded</span></div>${schemaRes.html}`;
      bindWireToggleHost(clientHost);
    }
    if (callsDrawer) {
      callsDrawer.hidden = !calls.length;
      const sumEl = callsDrawer.querySelector?.("summary");
      if (sumEl) sumEl.textContent = calls.length ? `Recent MCP Wire Calls (${Math.min(calls.length, 5)}${calls.length > 5 ? ` of ${calls.length}` : ""})` : "Recent MCP Wire Calls";
      if (!calls.length) {
        callsDrawer.open = false;
        if (callsDrawer.style) callsDrawer.style.display = "none";
        callsDrawer.classList?.add("hidden");
        callsDrawer.setAttribute?.("hidden", "");
      } else {
        if (callsDrawer.style) callsDrawer.style.display = "";
        callsDrawer.classList?.remove("hidden");
        callsDrawer.removeAttribute?.("hidden");
        if (sumEl && !callsDrawer._wireUserBound && typeof sumEl.addEventListener === "function") {
          callsDrawer._wireUserBound = true;
          sumEl.addEventListener("click", () => { if (callsDrawer.dataset) callsDrawer.dataset.userToggled = "1"; });
        }
        if (!callsDrawer.dataset?.userToggled) callsDrawer.open = true;
      }
    }
    if (callsHost) {
      const recent = calls.slice(0, 5);
      callsHost.innerHTML = recent.length ? `<table class="v9-table v9-wire-table booktabs"><thead><tr><th scope="col">Time</th><th scope="col">Tool</th><th scope="col">Client</th><th scope="col" class="num">Payload KB</th><th scope="col" class="num">Latency ms</th></tr></thead><tbody>${recent.map((c) => { const srv = c.server || c.mcp_server || ""; const toolName = c.tool || c.rpc || srv || "call"; const toolTitle = srv ? `${srv} / ${c.tool || c.rpc || "call"}` : toolName; return `<tr><td class="v9-mono-num">${V9.escHtml(String(c.ts || "").slice(11, 19) || "—")}</td><td class="v9-wrap-anywhere" title="${V9.escHtml(toolTitle)}">${V9.escHtml(toolName)}</td><td>${V9.escHtml(normalizeWireClientName(c.product || "—"))}</td><td class="num">${Number(c.kb != null ? c.kb : Number(c.bytes || 0) / 1024).toFixed(2)} KB</td><td class="num">${Math.round(Number(c.duration_ms || c.ms || 0))} ms</td></tr>`; }).join("")}</tbody></table>` : "";
    }
  }

  function renderHealthSection(b) {
    if (b && b.project_scope && V9.ProjectView && V9.ProjectView.renderProjectHealthDrawer(b)) return;
    const titleEl = document.getElementById("v9HealthDrawerTitle");
    if (titleEl) titleEl.textContent = "Workstation Code Health, Routing & 3-2-1 Backup";
    const ch = (b && b.code_health) || {}, rt = (b && b.routing_telemetry) || {}, bk = (b && b.backup_321) || {};
    const mh = ch.modular_hygiene || {};
    const sumEl = document.getElementById("v9HealthSummary"), bodyEl = document.getElementById("v9HealthBody");
    const over650 = Number(mh.violations_over_650 || 0);
    if (sumEl) sumEl.textContent = `${mh.compliant_500 || 0}/${mh.total_modules || 0} <=500L · ${over650} >650L · Slots ${rt.active_slots || 0} · Backup ${bk.short_sha || "—"}`;
    if (!bodyEl) return;
    const watch = Array.isArray(mh.watchlist_and_exceptions) ? mh.watchlist_and_exceptions.slice(0, 12) : [];
    bodyEl.innerHTML = `<div class="v9-health-strip" style="padding-block:0.5rem">`
      + `<span>Release: ${V9.escHtml((ch.version && ch.version.status_label) || (b && b.version) || "5.0.0")}</span>`
      + `<span>Praxis Symbols: ${(ch.polyglot_health && ch.polyglot_health.total_symbols) || 0}</span>`
      + `<span>Pinned Slots: ${rt.active_slots || 0} (${rt.pinned_calls || 0} pinned / ${rt.auto_resolved_calls || 0} auto)</span>`
      + `<span>3-2-1 Backup: ${V9.escHtml(bk.status_label || "—")} (${V9.escHtml(bk.age || "—")})</span></div>`
      + `<div class="va-table-wrap v9-table-scroll" tabindex="0" role="region" aria-label="Module size watchlist"><table class="v9-table booktabs">`
      + `<thead><tr><th>Module</th><th class="num">Lines</th><th class="num">Symbols</th><th class="num">&gt;100L Fns</th><th>Status</th></tr></thead>`
      + `<tbody>${watch.map((m) => `<tr><td>${V9.escHtml(m.name)}</td><td class="num">${m.lines || 0}</td><td class="num">${m.symbols || 0}</td><td class="num">${m.long_functions || 0}</td>`
      + `<td><span class="va-pill" data-variant="status" data-state="${m.lines > 650 ? "fault" : (m.lines > 500 ? "warn" : "nominal")}">${V9.escHtml(m.status || "ok")}</span></td></tr>`).join("")}</tbody></table></div>`;
  }

  function isAboveOrNearFold(el) {
    if (!el || typeof el.getBoundingClientRect !== "function") return true;
    const r = el.getBoundingClientRect();
    if (!r || (r.top === 0 && r.bottom === 0 && r.height === 0)) return true;
    const vh = Number((typeof window !== "undefined" && window.innerHeight) || 900);
    return r.top <= vh + 240;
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
  }

  function bindHydrationListeners() {
    if (hydrationState.listenersBound) return;
    hydrationState.listenersBound = true;
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("scroll", flushVisibleDeferred, { passive: true });
      window.addEventListener("resize", flushVisibleDeferred, { passive: true });
    }
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") document.addEventListener("visibilitychange", flushVisibleDeferred);
  }

  function getBelowFoldObserver() {
    const IO = typeof IntersectionObserver === "function" ? IntersectionObserver
      : (typeof window !== "undefined" && typeof window.IntersectionObserver === "function" ? window.IntersectionObserver : null);
    if (!IO) return null;
    if (hydrationState.io && hydrationState.ioCtor === IO) return hydrationState.io;
    hydrationState.ioCtor = IO;
    hydrationState.io = new IO((entries) => {
      const hit = (entries || []).filter((e) => e && (e.isIntersecting || e.intersectionRatio > 0)).map((e) => e.target);
      if (hit.length) flushHydratedTargets(hit);
    }, { rootMargin: "240px" });
    return hydrationState.io;
  }

  function resetHydration() {
    const clr = (n) => { if (!n) return; hydrationMeta.delete(n); n.removeAttribute?.("data-v9-below-fold"); if (!n.dataset) n.dataset = {}; n.dataset.v9Hydrated = "0"; };
    hydrationState.bundle = null; hydrationState.io?.disconnect?.(); hydrationState.io = null; hydrationState.ioCtor = null;
    hydrationState.nodes.forEach(clr); hydrationState.nodes.clear();
    if (typeof document !== "undefined") document.querySelectorAll?.("[data-v9-below-fold]")?.forEach(clr);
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
    if (!io || !el || alreadyHydrated || isHidden || isAboveOrNearFold(el)) { hydrateNow(); return; }
    if (!el.dataset) el.dataset = {};
    el.dataset.v9Hydrated = "0"; el.setAttribute?.("data-v9-below-fold", "1");
    hydrationMeta.set(el, { hydrate: spec.hydrate, markHydrated, hasChart: spec.hasChart });
    io.observe(el);
  }

  function hydrateBelowFoldSections(viewB) {
    hydrationState.bundle = viewB;
    bindHydrationListeners();
    const io = getBelowFoldObserver(), get = (id) => document.getElementById(id);
    const secPair = get("v9SecondaryPair"), cadCard = get("v9CadenceCard"), wireCard = get("v9WireCard"), healthCard = get("v9HealthCard") || get("v9HealthDrawer"), errCard = get("v9ErrorsCard");
    [
      {
        getEl: () => errCard, nodes: () => [errCard], hasChart: true,
        forceSync: (b) => !b || !b.error_summary,
        preShow: (el) => el?.classList?.remove?.("hidden"),
        isCleared: () => Boolean(errCard && errCard.innerHTML === ""),
        hydrate: (b) => V9.ErrorsCard?.render?.(b),
      },
      ...(secPair ? [{
        getEl: () => secPair, nodes: () => [secPair, cadCard, get("v9BillingCard")], hasChart: true,
        isCleared: () => Boolean(get("v9BillingBody")?.innerHTML === ""),
        hydrate: (b) => V9.Billing?.renderBillingCard?.(b),
      }] : [{ getEl: () => cadCard, nodes: () => [cadCard], hasChart: true, isCleared: () => Boolean(get("v9CadenceChart")?.innerHTML === ""), hydrate: () => {} }]),
      {
        getEl: () => wireCard, nodes: () => [wireCard], hasChart: true,
        isCleared: () => Boolean(get("v9WireClientHost")?.innerHTML === ""),
        hydrate: (b) => renderWireSection(b),
      },
      {
        getEl: () => healthCard, nodes: () => [healthCard], hasChart: false,
        isCleared: () => Boolean(get("v9HealthBody")?.innerHTML === ""),
        hydrate: (b) => renderHealthSection(b),
      },
    ].forEach((spec) => scheduleBelowFoldGroup(spec, viewB, io));
  }

  function parseIsoParts(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m ? { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) } : null;
  }

  function formatShortSpan(startIso, endIso) {
    const s = parseIsoParts(startIso), e = parseIsoParts(endIso);
    if (!s || !e) return "";
    const sm = SHORT_MONTHS[s.m - 1] || "", em = SHORT_MONTHS[e.m - 1] || "";
    if (s.y === e.y && s.m === e.m && s.d === e.d) return `${sm} ${s.d}`;
    return s.y === e.y && s.m === e.m ? `${sm} ${s.d}–${e.d}` : `${sm} ${s.d}–${em} ${e.d}`;
  }

  function formatPeriodLabels(p, bundle) {
    const period = p || {}, tf = period.timeframe || V9.state?.timeframe || "month";
    const hm = period.horizon_mode || V9.state?.mode || "to_date";
    const off = period.offset != null ? Number(period.offset) : Number(V9.state?.offset || 0);
    const span = formatShortSpan(period.start_date, period.end_date), lbl = String(period.label || "").trim();
    const rawTag = typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag({ period }) : "";
    const tag = rawTag && rawTag !== "Span" ? rawTag : "";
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
      longPrefix = off === 0 ? `${lbl || "Year"} YTD` : (lbl || "Year");
      shortPrefix = off === 0 ? (tag || "YTD") : (lbl || "Year");
    } else if (tag) {
      shortPrefix = tag; if (!lbl) longPrefix = tag;
    }
    const rawDays = period.active_days ?? bundle?.kpis?.active_days;
    const daysNum = rawDays != null && Number.isFinite(Number(rawDays)) ? Math.max(0, Math.round(Number(rawDays))) : null;
    const daysTxt = daysNum != null ? (typeof V9.formatActiveDaysText === "function" ? V9.formatActiveDaysText(daysNum) : `${daysNum} active ${daysNum === 1 ? "day" : "days"}`) : "";
    return {
      longText: span ? (tf === "day" && off !== 0 && lbl ? longPrefix : `${longPrefix} · ${span}`) : longPrefix,
      shortText: span ? (shortPrefix ? `${shortPrefix} · ${span}` : span) : shortPrefix,
      fullTitle: `${lbl || longPrefix}${period.start_date ? ` (${period.start_date} .. ${period.end_date || ""})` : ""}${daysTxt ? ` · ${daysTxt}` : ""}`,
    };
  }

  function renderAnalytics(b, rerenderFn, actions) {
    V9.CatalogBanner?.render?.(b, { onReload: actions && actions.reloadStats });
    renderKpiCards(b);
    V9.LiveQuota?.render?.(b);
    V9.EfficiencyCard?.render?.(b);
    V9.WorkloadTables?.renderModelSection?.(b, rerenderFn);
    V9.WorkloadTables?.renderSubagentSection?.(b, rerenderFn);
    V9.ProjectView?.renderProjectsOrSessionsCard?.(b, actions || {});
    syncCadenceTags(b);
    V9.QuotaCaret?.bindCaretToggle?.(() => V9.Charts?.renderAllCharts?.((V9.state && V9.state.bundle) || b));
    hydrateBelowFoldSections(b);
    const heatHdr = document.getElementById("v9HeatHeading");
    if (heatHdr) heatHdr.textContent = (b && b.project_scope) ? "Project Activity Heatmap" : "Activity Heatmap";
    const fmt = formatPeriodLabels((b && b.period) || {}, b);
    const trigLabel = document.getElementById("v9PeriodTriggerLabel"), trigBtn = document.getElementById("v9PeriodPickerBtn");
    if (trigLabel) {
      trigLabel.innerHTML = `<span class="v9-p-long">${V9.escHtml(fmt.longText)}</span><span class="v9-p-short" aria-hidden="true">${V9.escHtml(fmt.shortText)}</span>`;
    }
    if (trigBtn) trigBtn.title = fmt.fullTitle;
  }

  V9.Analytics = {
    renderAnalytics, renderKpiCards, renderBootSummary,
    formatResetCountdown, formatSnapshotAge,
    formatShortSpan, formatPeriodLabels, resolveCadenceTag, syncCadenceTags,
    renderWireSchemaHtml, renderWireSection, renderHealthSection, resetHydration, humanizeSnakeCase, isHandshakeWireCall,
  };
})();
