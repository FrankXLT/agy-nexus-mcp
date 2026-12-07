/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Analytics Orchestration, Cadence Sync, Wire Schemas & Atomic Hydration */
(() => {
  const V9 = window.AgyV9;
  const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const hydrationMeta = new WeakMap();
  let hydrationState = { bundle: null, io: null, ioCtor: null, nodes: new Set() };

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

  function summarizeMcpRows(rows) {
    let tools = 0, bytes = 0, kbSum = 0, hasBytes = false;
    (Array.isArray(rows) ? rows : []).forEach((r) => {
      if (!r) return;
      tools += Number(r.tool_count || 0);
      if (r.schema_bytes != null) { bytes += Number(r.schema_bytes || 0); hasBytes = true; } else kbSum += Number(r.schema_kb || 0);
    });
    return { server_count: (rows || []).length, tool_count: tools, schema_bytes: bytes, schema_kb: hasBytes ? Number((bytes / 1024).toFixed(1)) : Number(kbSum.toFixed(1)) };
  }

  function formatMcpSummaryChip(label, sum) {
    const sc = Number((sum && sum.server_count) || 0), tc = Number((sum && sum.tool_count) || 0), kb = Number((sum && sum.schema_kb) || 0);
    return `<span><strong>${V9.escHtml(label)}:</strong> ${V9.fmtNum(sc)} Server${sc === 1 ? "" : "s"} · ${V9.fmtNum(tc)} Tool${tc === 1 ? "" : "s"} · ${kb.toFixed(1)} KB</span>`;
  }

  function collectScopedServers(rawServers, scopeCtx) {
    const matched = rawServers.filter((s) => matchesActiveProjectScope(s, scopeCtx));
    if (!scopeCtx.isProjectScoped || !Array.isArray(scopeCtx.wsList) || !scopeCtx.wsList.length) return matched;
    const seen = new Set(matched.map((s) => String((s && (s.server || s.name || s.key)) || "").trim().toLowerCase()).filter(Boolean));
    scopeCtx.wsList.forEach((item) => {
      const name = typeof item === "string" ? item.trim() : String((item && (item.server || item.name || item.key)) || "").trim();
      if (!name || seen.has(name.toLowerCase())) return;
      seen.add(name.toLowerCase());
      matched.push(typeof item === "object" && item ? { ...item, server: name, scope: "workspace" } : { server: name, scope: "workspace", tool_count: 0, schema_kb: 0 });
    });
    return matched;
  }

  function renderWireUnusedStripHtml(bundle) {
    const ad = (bundle && bundle.api_digest && typeof bundle.api_digest === "object") ? bundle.api_digest : {};
    const unusedList = Array.isArray(ad.unused_mcps) ? ad.unused_mcps : [];
    const unusedCount = Math.max(0, Number(ad.unused_count != null ? ad.unused_count : unusedList.length) || 0);
    const unusedKb = Number(ad.unused_schema_kb || 0) || 0;
    const mcpTakeaway = String(ad.mcp_takeaway || ad.idle_mcp_summary || "").trim();
    if (unusedCount <= 0 && !mcpTakeaway) return "";
    const chips = unusedList.slice(0, 5).map((u) => {
      const srv = String((u && (u.server || u.name || u.key)) || "mcp").trim();
      const sc = String((u && u.scope) || "global").trim();
      const skb = Number((u && u.schema_kb) != null ? u.schema_kb : (Number((u && u.schema_bytes) || 0) / 1024)) || 0;
      return `<span class="v9-adj-pill">${V9.escHtml(`${srv} (${sc}, ${skb.toFixed(1)} KB)`)}</span>`;
    });
    if (unusedCount > 5 && unusedList.length >= 5) chips.push(`<span class="v9-hotspot-meta">+${V9.fmtNum(unusedCount - 5)} more</span>`);
    const badge = unusedCount > 0
      ? `<div class="v9-hotspot-row"><span class="v9-unused-badge">Unused in Window · ${unusedCount} ${unusedCount === 1 ? "server" : "servers"} · 0 calls · +${unusedKb.toFixed(1)} KB schema</span>${chips.join("")}</div>`
      : "";
    const note = mcpTakeaway ? `<p class="v9-insight-takeaway">${V9.escHtml(mcpTakeaway)}</p>` : "";
    return `<div class="v9-wire-unused-strip">${badge}${note}</div>`;
  }

  function renderWireSchemaHtml(wire, bundle, scopeCtxIn) {
    const hs = (wire && wire.protocol_handshakes) || {}, scopeCtx = scopeCtxIn || resolveMcpScopeContext(bundle);
    const rawServers = [hs.mcp_servers, wire?.mcp_servers, hs.schema_servers, wire?.schema_servers].find(Array.isArray) || [];
    const unusedHtml = renderWireUnusedStripHtml(bundle);
    const hasLedger = scopeCtx.isProjectScoped || rawServers.length || hs.global_mcp_summary || hs.workspace_mcp_summary || Number(hs.total_schema_kb || 0) > 0;
    if (!hasLedger && !unusedHtml) return { html: "", scopedServers: [] };
    if (!hasLedger) return { html: `<div id="v9WireMeta" class="v9-wire-schemas">${unusedHtml}</div>`, scopedServers: [] };
    const scopedServers = scopeCtx.active ? collectScopedServers(rawServers, scopeCtx) : rawServers;
    const globalRows = scopeCtx.isProjectScoped ? [] : scopedServers.filter((s) => !isWorkspaceMcpRow(s));
    const wsRows = scopeCtx.isProjectScoped ? scopedServers : scopedServers.filter((s) => isWorkspaceMcpRow(s));
    const gSum = (!scopeCtx.active && (hs.global_mcp_summary || wire?.global_mcp_summary)) || summarizeMcpRows(globalRows);
    const wSum = (!scopeCtx.active && (hs.workspace_mcp_summary || wire?.workspace_mcp_summary)) || summarizeMcpRows(wsRows);
    const tableRows = scopeCtx.isProjectScoped ? wsRows : scopedServers;
    const totSrv = scopeCtx.active ? tableRows.length : Number(hs.total_mcp_servers ?? hs.total_servers ?? (Number(gSum.server_count || 0) + Number(wSum.server_count || 0)));
    const totTools = scopeCtx.active ? (Number(gSum.tool_count || 0) + Number(wSum.tool_count || 0)) : Number(hs.total_mcp_tools ?? hs.total_tools ?? (Number(gSum.tool_count || 0) + Number(wSum.tool_count || 0)));
    const totKb = scopeCtx.active ? Number((Number(gSum.schema_kb || 0) + Number(wSum.schema_kb || 0)).toFixed(1)) : Number(hs.total_mcp_schema_kb ?? hs.total_schema_kb ?? (Number(gSum.schema_kb || 0) + Number(wSum.schema_kb || 0)));
    const scopedNote = wsRows.length > 0 ? `Repo workspace MCPs (${V9.fmtNum(wsRows.length)} configured)` : "No repo-scoped MCPs configured";
    const summaryBar = scopeCtx.isProjectScoped
      ? `<div class="v9-wire-summary-bar"><span class="va-meta-inline">${V9.escHtml(scopedNote)}</span>${wsRows.length > 0 ? formatMcpSummaryChip("Workspace MCPs", wSum) : ""}</div>`
      : `<div class="v9-wire-summary-bar">${formatMcpSummaryChip("Global MCPs", gSum)}${formatMcpSummaryChip("Workspace MCPs", wSum)}</div>`;
    const rows = tableRows.map((s) => {
      const tc = Number((s && s.tool_count) || 0), skb = s && s.schema_kb != null ? Number(s.schema_kb) : (Number((s && s.schema_bytes) || 0) / 1024);
      const avgB = s && s.avg_bytes_per_tool != null ? Number(s.avg_bytes_per_tool) : (tc > 0 ? Number((s && (s.tools_list_bytes ?? s.schema_bytes)) || 0) / tc : 0);
      const scopeLbl = (scopeCtx.isProjectScoped || isWorkspaceMcpRow(s)) ? "Workspace" : "Global";
      const wsHint = Array.isArray(s && s.workspace_names) && s.workspace_names.length ? ` title="${V9.escHtml(s.workspace_names.join(", "))}"` : "";
      return `<tr><td${wsHint}>${V9.escHtml((s && (s.server || s.name || s.key)) || "mcp")}</td><td>${V9.escHtml(scopeLbl)}</td><td class="num">${V9.fmtNum(tc)}</td><td class="num">${skb.toFixed(1)} KB</td><td class="num">${avgB > 0 ? `${V9.fmtNum(Math.round(avgB))} B` : "—"}</td></tr>`;
    });
    const other = hs.other_servers;
    if (!scopeCtx.active && !Array.isArray(hs.mcp_servers) && !Array.isArray(wire?.mcp_servers) && other && Number(other.count || 0) > 0) {
      rows.push(`<tr><td>+${V9.fmtNum(other.count)} other</td><td>Global</td><td class="num">${V9.fmtNum(other.tool_count || 0)}</td><td class="num">${Number(other.schema_kb || 0).toFixed(1)} KB</td><td class="num">—</td></tr>`);
    }
    const detailsHtml = rows.length
      ? `<details class="v9-wire-details"><summary class="v9-wire-summary-toggle">${scopeCtx.isProjectScoped ? "Repo Workspace MCPs" : "Enabled MCP Servers"} (${V9.fmtNum(totSrv)}) · ${V9.fmtNum(totTools)} Tools · ${totKb.toFixed(1)} KB</summary><div class="va-table-wrap"><table class="va-data-table v9-wire-table"><thead><tr><th scope="col">Server</th><th scope="col">Scope</th><th scope="col" class="num">Tools</th><th scope="col" class="num">Schema KB</th><th scope="col" class="num">Avg B/Tool</th></tr></thead><tbody>${rows.join("")}</tbody></table></div></details>`
      : "";
    return { html: `<div id="v9WireMeta" class="v9-wire-schemas">${summaryBar}${unusedHtml}${detailsHtml}</div>`, scopedServers: tableRows };
  }

  function filterScopedWireCalls(rawCalls, scopeCtx, scopedServers) {
    if (!scopeCtx || !scopeCtx.isProjectScoped) return rawCalls;
    const wsNames = new Set(scopeCtx.wsServerKeys || []);
    (scopedServers || []).forEach((s) => { const k = String((s && (s.server || s.name || s.key)) || "").trim().toLowerCase(); if (k) wsNames.add(k); });
    if (!wsNames.size && !scopeCtx.tokens.size) return [];
    return (rawCalls || []).filter((c) => {
      if (!c) return false;
      const pid = String(c.project_id || "").trim().toLowerCase(), ws = String(c.workspace_path || c.workspace || "").trim().replace(/\/+$/, "").toLowerCase(), wsBase = ws ? ws.split("/").pop() : "";
      if ((pid && scopeCtx.tokens.has(pid)) || (ws && scopeCtx.tokens.has(ws)) || (wsBase && scopeCtx.tokens.has(wsBase))) return true;
      if (pid || ws) return false;
      const srv = String(c.server || c.mcp_server || "").trim().toLowerCase();
      if (srv) return wsNames.has(srv);
      const tool = String(c.tool || c.rpc || "").trim().toLowerCase();
      for (const name of wsNames) {
        const norm = name.replace(/[^a-z0-9]+/g, "_");
        if (tool.startsWith(`mcp_${name}_`) || tool.startsWith(`mcp_${norm}_`) || tool.startsWith(`${name}/`) || tool.startsWith(`${name}:`) || tool === name) return true;
      }
      return false;
    });
  }

  function renderWireSection(b) {
    const wire = (b && b.wire_telemetry) || {}, scopeCtx = resolveMcpScopeContext(b);
    const subEl = document.getElementById("v9WireSub"), clientHost = document.getElementById("v9WireClientHost");
    const callsHost = document.getElementById("v9WireCallsHost"), callsDrawer = document.getElementById("v9WireCallsDrawer");
    const schemaRes = renderWireSchemaHtml(wire, b, scopeCtx);
    const rawCalls = Array.isArray(wire.recent_calls) ? wire.recent_calls : [];
    const calls = filterScopedWireCalls(rawCalls, scopeCtx, schemaRes.scopedServers);
    const totalCalls = scopeCtx.isProjectScoped ? calls.length : Number(wire.total_recorded_calls || calls.length || 0);
    if (subEl) {
      const warmup = calls.length === 0 ? (scopeCtx.isProjectScoped ? " · 0 repo-scoped samples" : " · Warming up — 0 samples collected") : "";
      subEl.textContent = `${totalCalls} calls · avg ${(wire.avg_kb || 0).toFixed(2)} KB · max ${(wire.max_kb || 0).toFixed(2)} KB · ${wire.budget_compliance_pct != null ? `${wire.budget_compliance_pct}%` : "100%"} <= 20 KB${warmup}`;
    }
    if (clientHost) {
      const entries = Object.entries(wire.by_product || {}), hs = wire.protocol_handshakes || {};
      const items = entries.map(([name, info], idx) => {
        const byteTotal = info && info.bytes != null ? Number(info.bytes) : Math.round(Number((info && info.kb) || 0) * 1024);
        return `<span class="v9-wire-client-item"><span class="v9-swatch-dot" style="background:${V9.getSeriesColor(idx)}"></span><span>${V9.escHtml(name)}: ${V9.fmtNum((info && info.calls) || 0)} (${V9.fmtBytes(byteTotal)})</span></span>`;
      }).join("");
      clientHost.innerHTML = `<div class="v9-wire-clients">${items || `<span class="va-meta-inline">No client calls recorded yet.</span>`}</div>`
        + `<div class="va-meta-inline v9-wrap-anywhere">Protocol handshakes (excluded): ${hs.calls || 0} calls · ${V9.fmtBytes(hs.bytes || 0)} · tools/list ${(hs.tools_list_kb || 0).toFixed(1)} KB</div>`
        + `${schemaRes.html}`;
    }
    if (callsDrawer) {
      callsDrawer.hidden = !calls.length;
      if (!calls.length) { callsDrawer.open = false; callsDrawer.setAttribute?.("hidden", ""); }
      else callsDrawer.removeAttribute?.("hidden");
    }
    if (callsHost) {
      const recent = calls.slice(0, 15);
      callsHost.innerHTML = recent.length
        ? `<table class="v9-table booktabs"><thead><tr><th>Call &amp; Client</th><th class="num">Size / ms</th><th>Budget</th></tr></thead><tbody>${recent.map((c) => `<tr><td><div class="v9-cell-main v9-wrap-anywhere">${V9.escHtml(c.tool || c.rpc)}</div><div class="v9-cell-sub v9-wrap-anywhere">${V9.escHtml(String(c.ts || "").slice(11, 19))} · ${V9.escHtml(c.product || "—")}</div></td><td class="num"><div>${Number(c.kb || 0).toFixed(2)} KB</div><div class="v9-cell-sub">${Math.round(Number(c.duration_ms || 0))} ms</div></td><td><span class="va-pill" data-variant="status" data-state="${c.under_20kb_budget === false ? "fault" : "nominal"}">${c.under_20kb_budget === false ? "OVER 20KB" : "OK"}</span></td></tr>`).join("")}</tbody></table>`
        : "";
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

  function getBelowFoldObserver() {
    const IO = typeof IntersectionObserver === "function" ? IntersectionObserver
      : (typeof window !== "undefined" && typeof window.IntersectionObserver === "function" ? window.IntersectionObserver : null);
    if (!IO) return null;
    if (hydrationState.io && hydrationState.ioCtor === IO) return hydrationState.io;
    hydrationState.ioCtor = IO;
    hydrationState.io = new IO((entries) => {
      const curB = hydrationState.bundle;
      if (!curB || (!(V9.isLiveAuthenticated ? V9.isLiveAuthenticated() : Boolean(V9.state && !V9.state.demoMode && (V9.state.sessionUnlocked || V9.state.passphrase))) && !V9.state?.demoMode)) return;
      let needsChartSync = false;
      (entries || []).forEach((entry) => {
        if (!entry || (!entry.isIntersecting && !(entry.intersectionRatio > 0))) return;
        const target = entry.target;
        hydrationState.io?.unobserve?.(target);
        const meta = hydrationMeta.get(target);
        if (!meta) return;
        meta.markHydrated();
        if (curB) meta.hydrate(curB);
        if (meta.hasChart) needsChartSync = true;
      });
      if (needsChartSync && curB && V9.Charts && typeof V9.Charts.renderAllCharts === "function") {
        V9.Charts.renderAllCharts(curB);
      }
    }, { rootMargin: "240px" });
    return hydrationState.io;
  }

  function resetHydration() {
    const clr = (n) => { if (!n) return; n.removeAttribute?.("data-v9-below-fold"); if (!n.dataset) n.dataset = {}; n.dataset.v9Hydrated = "0"; };
    hydrationState.bundle = null;
    hydrationState.io?.disconnect?.();
    hydrationState.io = null; hydrationState.ioCtor = null;
    hydrationState.nodes.forEach(clr); hydrationState.nodes.clear();
    if (typeof document !== "undefined") document.querySelectorAll?.("[data-v9-below-fold]")?.forEach(clr);
  }

  function scheduleBelowFoldGroup(spec, viewB, io) {
    const el = spec.getEl();
    if (el) hydrationState.nodes.add(el);
    spec.nodes().forEach((n) => { if (n) hydrationState.nodes.add(n); });
    const markHydrated = () => {
      spec.nodes().forEach((n) => {
        if (!n) return;
        if (!n.dataset) n.dataset = {};
        n.dataset.v9Hydrated = "1";
        n.removeAttribute?.("data-v9-below-fold");
      });
    };
    if (spec.forceSync && spec.forceSync(viewB)) {
      io?.unobserve?.(el);
      markHydrated();
      spec.hydrate(viewB);
      return;
    }
    if (spec.preShow) spec.preShow(el);
    const cleared = spec.isCleared ? spec.isCleared() : false;
    if (cleared && el && el.dataset) el.dataset.v9Hydrated = "0";
    const alreadyHydrated = Boolean(el && el.dataset && el.dataset.v9Hydrated === "1");
    if (!io || !el || alreadyHydrated || isAboveOrNearFold(el)) {
      io?.unobserve?.(el);
      markHydrated();
      spec.hydrate(viewB);
      return;
    }
    if (!el.dataset) el.dataset = {};
    el.dataset.v9Hydrated = "0";
    el.setAttribute?.("data-v9-below-fold", "1");
    hydrationMeta.set(el, { hydrate: spec.hydrate, markHydrated, hasChart: spec.hasChart });
    io.observe(el);
  }

  function hydrateBelowFoldSections(viewB) {
    hydrationState.bundle = viewB;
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
      }] : [{ getEl: () => cadCard, nodes: () => [cadCard], hasChart: true, isCleared: () => false, hydrate: () => {} }]),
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
    const period = p || {};
    const tf = period.timeframe || V9.state.timeframe || "month";
    const hm = period.horizon_mode || V9.state.mode || "to_date";
    const off = period.offset != null ? Number(period.offset) : Number(V9.state.offset || 0);
    const span = formatShortSpan(period.start_date, period.end_date);
    const lbl = String(period.label || "").trim();
    const spanTag = typeof V9.getActiveSpanTag === "function" ? V9.getActiveSpanTag({ period }) : "";
    let longPrefix = lbl || "Window", shortPrefix = longPrefix;
    if (hm === "rolling") {
      if (tf === "week") { longPrefix = off === 0 ? "Last 7d" : "7d"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "7d"; }
      else if (tf === "month") { longPrefix = off === 0 ? "Last 30d" : "30d"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "30d"; }
      else if (tf === "quarter") { longPrefix = off === 0 ? "Last 90d" : "90d"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "90d"; }
      else { longPrefix = off === 0 ? "Last 52w" : "52w"; shortPrefix = spanTag && spanTag !== "Span" ? spanTag : "52w"; }
    } else if (tf === "week") {
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "WTD") : (lbl.split(" ")[0] || "Wk");
    } else if (tf === "month") {
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "MTD") : (lbl.split(" ")[0] || "Mon");
    } else if (tf === "quarter") {
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "QTD") : (lbl.split(" ").pop() || "Qtr");
    } else if (tf === "year") {
      longPrefix = off === 0 ? `${lbl || "Year"} YTD` : (lbl || "Year");
      shortPrefix = off === 0 ? (spanTag && spanTag !== "Span" ? spanTag : "YTD") : (lbl || "Year");
    } else if (spanTag && spanTag !== "Span") {
      shortPrefix = spanTag;
    }
    const rawDays = period.active_days ?? bundle?.kpis?.active_days;
    const daysNum = rawDays != null && Number.isFinite(Number(rawDays)) ? Math.max(0, Math.round(Number(rawDays))) : null;
    const daysTxt = daysNum != null
      ? (typeof V9.formatActiveDaysText === "function" ? V9.formatActiveDaysText(daysNum) : `${daysNum} active ${daysNum === 1 ? "day" : "days"}`)
      : "";
    return {
      longText: span ? `${longPrefix} · ${span}` : longPrefix,
      shortText: span ? `${shortPrefix} · ${span}` : shortPrefix,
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
    renderWireSchemaHtml, renderWireSection, renderHealthSection, resetHydration,
  };
})();
