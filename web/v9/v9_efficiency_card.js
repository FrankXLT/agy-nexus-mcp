/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Efficiency & Rework Card, Friction Hotspots Strip & Session Inspector Navigation */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const RO_ROLES = new Set(["flash-scout", "flash-auditor", "argon-sentinel", "carbon-sentinel", "claude-sentinel", "argon-architect", "pool-failover"]);
  const boundHosts = new WeakSet();
  const pulseTimers = new WeakMap();
  let lastBundle = null, digestBusy = false, digestEvtBound = false, renderedHotspots = [];

  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
  const finiteOrNull = (v) => (v != null && Number.isFinite(Number(v)) ? Number(v) : null);
  const clampPct = (v) => Math.max(0, Math.min(100, v));
  const fmtN = (v) => (V9.fmtNum ? V9.fmtNum(v) : String(Math.round(num(v))));

  const SNAKE_GLOSSARY = {
    unused_mcps: "unused MCPs", low_cache_sessions: "low-cache sessions", module_label: "module",
    session_short_id: "session ID", session_id: "session ID", failed_tool_steps: "failed tool steps",
    failed_steps: "failed steps", rework_loops: "rework loops", edit_ops: "edits",
    unique_files_edited: "edited files", first_pass_clean_pct: "first-pass clean rate",
    tool_success_pct: "tool success rate", cache_hit_pct: "cache hit rate",
    read_kb_per_edit: "KB read per edit", edits_per_file_per_session: "edits per file",
  };
  const UPPER_TOKENS = new Set(["id", "ids", "mcp", "kb", "mb", "api", "url", "ui", "kpi", "kpis"]);

  function humanizeSnakeToken(tok) {
    const low = tok.toLowerCase();
    if (SNAKE_GLOSSARY[low]) return SNAKE_GLOSSARY[low];
    return low.split("_").map((p) => (p === "mcps" ? "MCPs" : (UPPER_TOKENS.has(p) ? p.toUpperCase() : p))).join(" ");
  }

  function humanizeSnakeCase(txt) {
    const raw = String(txt == null ? "" : txt).trim();
    if (!raw) return "";
    return raw.replace(/`?([a-zA-Z0-9_/-]+(?:\.[a-zA-Z0-9]{1,8})?)`?/g, (full, tok) => {
      if (!tok.includes("_")) return full;
      if (tok.includes("/") || /\.[a-zA-Z0-9]{1,8}$/.test(tok)) return full;
      if (!/^[a-zA-Z0-9]+(?:_[a-zA-Z0-9]+)+$/.test(tok)) return full;
      return humanizeSnakeToken(tok);
    }).replace(/\s{2,}/g, " ").trim();
  }

  function resolveSpanTag(bundle) {
    if (typeof V9.getActiveSpanTag === "function") {
      const tag = V9.getActiveSpanTag(bundle);
      if (tag) return tag;
    }
    const p = (bundle && bundle.period) || {};
    return String(p.short_label || p.label || "Window").trim() || "Window";
  }

  function fmtDigestClock(iso) {
    const raw = String(iso || "").trim();
    if (!raw) return "";
    if (typeof V9.fmtClock === "function") {
      try { const out = String(V9.fmtClock(raw) || "").trim(); if (out) return out; } catch (_err) {}
    }
    const m = /T(\d{2}:\d{2})/.exec(raw);
    return m ? m[1] : raw.slice(0, 16);
  }

  function formatInsightAgeOrClock(iso) {
    const raw = String(iso || "").trim();
    if (!raw) return "";
    const ms = Date.parse(raw);
    if (Number.isFinite(ms)) {
      const sec = (Date.now() - ms) / 1000;
      if (sec >= 0 && sec < 90) return "just now";
      if (sec >= 0 && sec < 3600) return `${Math.max(1, Math.round(sec / 60))}m ago`;
      if (sec >= 0 && sec < 86400) return `${Math.round(sec / 3600)}h ago`;
      if (sec >= 86400 && sec < 2592000) return `${Math.round(sec / 86400)}d ago`;
    }
    return fmtDigestClock(raw);
  }

  function resolveCurrentProjectId(bundle) {
    const st = V9.state || {};
    return String((bundle && bundle.project_scope && bundle.project_scope.project_id) || st.soloProject || "").trim();
  }

  function resolveCurrentPeriodKey(bundle) {
    const st = V9.state || {}, p = (bundle && bundle.period) || {};
    const tf = String(p.timeframe || st.timeframe || "").trim().toLowerCase();
    const hm = String(p.horizon_mode || st.mode || st.horizonMode || "").trim().toLowerCase();
    const off = p.offset != null ? Number(p.offset) : Number(st.offset || 0);
    if (tf === "month" && hm === "to_date" && off === -1) return "last_month";
    if (tf === "month" && hm === "to_date") return "mtd";
    if (tf === "quarter" && hm === "to_date") return "quarter";
    if (tf === "year" && hm === "to_date") return "ytd";
    if (tf === "year" && hm === "rolling") return "52w";
    if (tf === "quarter" && hm === "rolling") return "last_90d";
    if (p.key) return String(p.key).trim();
    return (bundle && bundle.api_digest && bundle.api_digest.period) ? String(bundle.api_digest.period).trim() : "mtd";
  }

  function computeReworkMetrics(src, extra) {
    const rw = src && typeof src === "object" ? src : {}, ex = extra && typeof extra === "object" ? extra : {};
    const editOps = Math.max(0, num(rw.edit_ops)), uniqFiles = Math.max(0, num(rw.unique_files_edited));
    const loops = Math.max(0, num(rw.rework_loops)), readBytes = Math.max(0, num(rw.read_bytes));
    const failedSteps = Math.max(0, num(rw.failed_tool_steps)), sessEdits = Math.max(0, num(rw.sessions_with_edits));
    const steps = Math.max(0, num(rw.total_steps != null ? rw.total_steps : (rw.steps != null ? rw.steps : ex.steps)));
    const tools = Math.max(0, num(rw.tool_calls != null ? rw.tool_calls : ex.tools));
    const firstPassCleanPct = finiteOrNull(rw.first_pass_clean_pct) ?? (editOps > 0 ? clampPct(100 - (loops / editOps) * 100) : null);
    const editsPerFile = finiteOrNull(rw.edits_per_file_per_session) ?? finiteOrNull(rw.edits_per_file) ?? (uniqFiles > 0 ? editOps / uniqFiles : null);
    const readKbPerEdit = finiteOrNull(rw.read_kb_per_edit) ?? (editOps > 0 ? (readBytes / 1024) / editOps : null);
    const readKbPerStep = finiteOrNull(rw.read_kb_per_step) ?? (steps > 0 ? (readBytes / 1024) / steps : null);
    const toolSuccessPct = finiteOrNull(rw.tool_success_pct) ?? (tools > 0 ? clampPct(((tools - failedSteps) / tools) * 100) : null);
    return { editOps, uniqFiles, loops, readBytes, readKb: readBytes / 1024, failedSteps, sessEdits, steps, tools, firstPassCleanPct, editsPerFile, readKbPerEdit, readKbPerStep, toolSuccessPct };
  }

  function renderTile({ label, value, sub, title }) {
    return `<div class="v9-eff-tile" title="${esc(title)}"><div class="v9-eff-tile-head"><span class="v9-eff-lbl">${esc(label)}</span></div><div class="v9-eff-val">${esc(value)}</div><div class="v9-eff-sub">${esc(sub)}</div></div>`;
  }

  function renderInsightsHeaderBtn(bundle, busy) {
    const ad = (bundle && bundle.api_digest && typeof bundle.api_digest === "object") ? bundle.api_digest : {};
    const evalIso = ad.last_evaluated_at || ad.evaluated_at || "";
    const hasEval = Boolean(evalIso) && String(ad.last_status || "") !== "never";
    const when = hasEval ? formatInsightAgeOrClock(evalIso) : "";
    const metaText = busy ? "Syncing Insights..." : (hasEval ? (when ? `Insights synced ${when} · Refresh` : "Insights synced · Refresh") : "Sync Insights");
    const modelLbl = String(ad.model_label || "Hydrogen 4").trim(), note = String(ad.idle_note || "").trim();
    const baseTip = hasEval ? `Refresh ${modelLbl} insights for current window` : `Sync ${modelLbl} insights for current window`;
    return `<button type="button" id="v9EfficiencyInsightsBtn" class="v9-eff-sync-pill" data-busy="${busy ? "true" : "false"}" data-synced="${hasEval ? "true" : "false"}" aria-busy="${busy ? "true" : "false"}" title="${esc(note ? `${baseTip} · ${note}` : baseTip)}"${busy ? " disabled" : ""}>`
      + `<span class="v9-spin-dot" aria-hidden="true"></span><span id="v9EfficiencyInsightsMeta">${esc(metaText)}</span></button>`;
  }

  function setInsightsBtnBusy(busy) {
    if (typeof document === "undefined" || !document.getElementById) return;
    const btn = document.getElementById("v9EfficiencyInsightsBtn"), meta = document.getElementById("v9EfficiencyInsightsMeta");
    if (btn) {
      btn.disabled = Boolean(busy);
      btn.setAttribute?.("data-busy", busy ? "true" : "false");
      btn.setAttribute?.("aria-busy", busy ? "true" : "false");
      if (btn.dataset) btn.dataset.busy = busy ? "true" : "false";
    }
    if (meta && busy) meta.textContent = "Syncing Insights...";
  }

  function groupHotspotsBySession(hotspots, lowCache, fallbackPid) {
    const byKey = new Map();
    const getGroup = (item) => {
      const pid = String(item.project_id || fallbackPid || "").trim(), sid = String(item.session_id || item.session_short_id || "").trim();
      const shortId = String(item.session_short_id || sid.slice(0, 8) || "session").trim(), key = sid || (pid ? `${pid}::${shortId}` : shortId);
      let g = byKey.get(key);
      if (!g) {
        const projectLabel = String(item.project_name || humanizeSnakeCase(pid) || "Workspace").trim();
        g = { key, pid, sid: sid || shortId, shortId, projectLabel, sessionTitle: String(item.session_title || "").trim(), modules: [], modMap: new Map(), totalEdits: 0, sessFailed: 0, cacheHitPct: null, isLowCache: false, hotspotObj: null };
        byKey.set(key, g);
      }
      return g;
    };
    const absorbMeta = (g, item) => {
      g.sessFailed = Math.max(g.sessFailed, Math.max(0, num(item.failed_steps != null ? item.failed_steps : item.failed_tool_steps)));
      const pct = finiteOrNull(item.cache_hit_pct);
      if (pct != null) g.cacheHitPct = g.cacheHitPct == null ? pct : Math.min(g.cacheHitPct, pct);
      if (item.low_cache === true || (pct != null && pct < 80)) g.isLowCache = true;
      if (!g.hotspotObj) g.hotspotObj = item;
    };
    hotspots.forEach((h) => {
      const g = getGroup(h), edits = Math.max(0, num(h.edit_count != null ? h.edit_count : h.edit_ops)), modLabel = String(h.module_label || h.module || "").trim();
      absorbMeta(g, h); g.totalEdits += edits;
      if (!modLabel) return;
      const existing = g.modMap.get(modLabel);
      if (existing) existing.edits += edits;
      else { const entry = { label: modLabel, edits, hotspot: h }; g.modMap.set(modLabel, entry); g.modules.push(entry); }
    });
    lowCache.forEach((c) => {
      const g = getGroup(c);
      absorbMeta(g, c); g.isLowCache = true;
      if (!g.modules.length && g.totalEdits === 0) g.totalEdits = Math.max(0, num(c.edit_count != null ? c.edit_count : c.edit_ops));
    });
    return Array.from(byKey.values()).slice(0, 4).map((g) => {
      g.modules.sort((a, b) => b.edits - a.edits);
      g.topModule = g.modules[0] ? g.modules[0].label : "";
      g.reason = g.modules.length ? "rework_hotspot" : (g.isLowCache ? "low_cache" : "rework_hotspot");
      return g;
    });
  }

  function renderHotspotRowHtml(row, idx) {
    const shownMods = row.modules.slice(0, 3), extraCount = row.modules.length - shownMods.length;
    const modBtns = shownMods.map((m, mIdx) => `<button type="button" class="v9-eff-mod-btn" data-eff-row="${idx}" data-eff-mod="${mIdx}" data-hotspot-project="${esc(row.pid)}" data-hotspot-session="${esc(row.sid)}" title="${esc(`Inspect ${m.label} in session ${row.shortId}`)}">${esc(m.label)} <span class="v9-eff-mod-cnt">(${esc(fmtN(m.edits))})</span></button>`);
    const modHtml = modBtns.length ? modBtns.join(`<span class="v9-eff-sep" aria-hidden="true"> · </span>`) + (extraCount > 0 ? `<span class="v9-eff-muted"> +${esc(fmtN(extraCount))}</span>` : "") : `<span class="v9-eff-muted">—</span>`;
    const errHtml = row.sessFailed > 0 ? `<span class="v9-hotspot-err">${esc(fmtN(row.sessFailed))} err</span>` : "";
    const pctTxt = row.cacheHitPct != null ? `${Number.isInteger(row.cacheHitPct) ? row.cacheHitPct : row.cacheHitPct.toFixed(1)}%` : "<80%";
    const cacheHtml = row.isLowCache ? `<span class="v9-eff-cache-tag" title="${esc(`Prompt cache hit ${pctTxt}`)}">Low cache</span>` : "";
    const totalsHtml = [`<span class="v9-eff-edits-cnt">${esc(`${fmtN(row.totalEdits)} edits`)}</span>`, errHtml, cacheHtml].filter(Boolean).join("");
    return `<tr class="v9-eff-row"><td class="v9-eff-col-session" data-label="Project &amp; Session"><div class="v9-eff-session-cell"><span class="v9-eff-proj" title="${esc(row.sessionTitle || row.projectLabel)}">${esc(row.projectLabel)}</span><code class="v9-bill-id-chip">${esc(row.shortId)}</code></div></td><td class="v9-eff-col-modules" data-label="Churned Modules"><div class="v9-eff-mods-wrap">${modHtml}</div></td><td class="v9-eff-col-totals" data-label="Session Totals"><div class="v9-eff-totals-wrap">${totalsHtml}</div></td><td class="v9-eff-col-action"><button type="button" class="v9-nav-btn v9-eff-inspect-btn" data-eff-row="${idx}" data-hotspot-project="${esc(row.pid)}" data-hotspot-session="${esc(row.sid)}" aria-label="${esc(`Inspect ${row.projectLabel} session ${row.shortId}`)}">Inspect</button></td></tr>`;
  }

  function isRedundantOrContradictoryClause(clause, m, lowCacheCount) {
    const low = clause.toLowerCase();
    if (!low) return true;
    if ((/\b(?:0|no|zero)\s+(?:rework(?:\s+loops?)?|loops?)\b/.test(low) && m.loops > 0) || (/\b(?:0|no|zero)\s+(?:failed|errors?|err)\b/.test(low) && m.failedSteps > 0)) return true;
    if (/\blow[- ]cache\b/.test(low) && lowCacheCount === 0 && !/\bno\s+low[- ]cache\b/.test(low)) return true;
    const tileNums = [m.editOps, m.loops, m.failedSteps, m.tools, m.uniqFiles, m.sessEdits, lowCacheCount].filter((n) => n > 0);
    let hits = 0;
    tileNums.forEach((n) => { if (new RegExp(`\\b${n}\\b`).test(low)) hits += 1; });
    if (m.firstPassCleanPct != null && low.includes(m.firstPassCleanPct.toFixed(1))) hits += 1;
    if (m.toolSuccessPct != null && low.includes(m.toolSuccessPct.toFixed(1))) hits += 1;
    const hasMetricWords = /\b(?:edits?|rework loops?|loops?|failed(?: tool)? steps?|tool calls?|files?|sessions?|low[- ]cache|first-pass|tool success)\b/.test(low);
    if (hits >= 2 && hasMetricWords) return true;
    const hasFileOrCause = /\.[a-z0-9]{1,6}\b/i.test(low) || /\b(?:because|due to|driven by|concentrated in|retry|churn|recover)\b/.test(low);
    return hits === 1 && hasMetricWords && !hasFileOrCause && /\b(?:total|across|recorded|detected|observed|low[- ]cache)\b/.test(low);
  }

  function buildQuietDiagnosticNote(rawTxt, m, lowCacheCount) {
    const clean = humanizeSnakeCase(rawTxt);
    if (!clean) return "";
    const kept = clean.split(/(?<=[.!?])\s+|\s*;\s*/).map((s) => s.trim()).filter((p) => p && !isRedundantOrContradictoryClause(p, m, lowCacheCount));
    if (!kept.length) return "";
    let out = kept.join(" ").replace(/\s{2,}/g, " ").trim();
    if (out.length > 140) { out = out.slice(0, 139).replace(/\s+\S*$/, "").replace(/[,;:\s]+$/, "") + "…"; if (out.length > 140) out = out.slice(0, 139) + "…"; }
    return out;
  }

  function renderHotspotsStripHtml(bundle, m) {
    const rw = (bundle && bundle.rework_summary) || {}, ad = (bundle && bundle.api_digest && typeof bundle.api_digest === "object") ? bundle.api_digest : {};
    const hotspots = Array.isArray(ad.hotspots) ? ad.hotspots.filter((h) => h && typeof h === "object") : [];
    const lowCache = Array.isArray(ad.low_cache_sessions) ? ad.low_cache_sessions.filter((c) => c && typeof c === "object") : [];
    const fallbackPid = String((bundle && bundle.project_scope && bundle.project_scope.project_id) || ad.project_id || "").trim();
    const sessionRows = groupHotspotsBySession(hotspots, lowCache, fallbackPid);
    renderedHotspots = sessionRows;
    const noteTxt = buildQuietDiagnosticNote(ad.rework_takeaway || ad.rework_verdict || "", m || computeReworkMetrics(rw), lowCache.length);
    if (sessionRows.length === 0 && (Math.max(0, num(rw.rework_loops)) === 0 || !noteTxt)) return "";
    const tableHtml = sessionRows.length ? `<div class="v9-eff-table-wrap"><table class="v9-eff-table" aria-label="Rework hotspot sessions"><thead><tr><th scope="col">Project &amp; Session</th><th scope="col">Churned Modules</th><th scope="col">Session Totals</th><th scope="col" class="v9-eff-col-action"><span class="v9-eff-sr-only">Action</span></th></tr></thead><tbody>${sessionRows.map(renderHotspotRowHtml).join("")}</tbody></table></div>` : "";
    const noteHtml = noteTxt ? `<p id="v9ReworkInsight" class="v9-eff-note">${esc(noteTxt)}</p>` : "";
    return `<div id="v9EfficiencyHotspotsStrip" class="v9-eff-hotspots-strip">${tableHtml}${noteHtml}</div>`;
  }

  function prefersReducedMotion() {
    try { return Boolean(typeof root.matchMedia === "function" && root.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch (_err) { return false; }
  }

  function scrollToEl(el) {
    if (!el || typeof el.scrollIntoView !== "function") return;
    try { el.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "nearest" }); } catch (_err) { try { el.scrollIntoView(); } catch (_err2) {} }
  }

  function focusPulse(target, opts) {
    const doc = typeof document !== "undefined" ? document : null;
    const el = typeof target === "string" ? (doc && doc.getElementById ? doc.getElementById(target.replace(/^#/, "")) : null) : target;
    if (!el || !el.classList) return false;
    if (opts && opts.scroll) scrollToEl(el);
    const prevTimer = pulseTimers.get(el);
    if (prevTimer) clearTimeout(prevTimer);
    if (el.classList.contains("v9-kpi-pulse")) {
      el.classList.remove("v9-kpi-pulse");
      if (typeof root.requestAnimationFrame === "function") root.requestAnimationFrame(() => el.classList?.add?.("v9-kpi-pulse"));
      else el.classList.add("v9-kpi-pulse");
    } else el.classList.add("v9-kpi-pulse");
    pulseTimers.set(el, setTimeout(() => { el.classList?.remove?.("v9-kpi-pulse"); pulseTimers.delete(el); }, 1800));
    return true;
  }

  function applyInspectorSelection(pidOrSid, maybeSid, _reason, _hotspotObj) {
    const hasPid = arguments.length >= 2, pid = hasPid ? String(pidOrSid || "").trim() : "", sid = hasPid ? String(maybeSid || "").trim() : String(pidOrSid || "").trim();
    const doc = typeof document !== "undefined" ? document : null;
    if (!doc || !doc.getElementById) return false;
    const sel = doc.getElementById("v9AnalyticsSessionSelect"), projWrap = doc.getElementById("v9ProjTableWrap"), projCard = doc.getElementById("v9ProjCard");
    if (sel) { sel.value = sid; if (typeof sel.dispatchEvent === "function") sel.dispatchEvent(typeof Event === "function" ? new Event("change", { bubbles: true }) : { type: "change", target: sel }); }
    if (projWrap && projWrap.querySelectorAll && pid) {
      const match = Array.from(projWrap.querySelectorAll("[data-project-id],[data-project]")).find((el) => (el.getAttribute("data-project-id") || el.getAttribute("data-project")) === pid);
      focusPulse(match || projWrap);
    } else if (projWrap) focusPulse(projWrap);
    if (projCard) { if (!doc.getElementById("v9SessionInspectorPanel")) scrollToEl(projCard); focusPulse(projCard); }
    return Boolean(sel || projWrap || projCard);
  }

  function notifySessionInspector(pid, sid, opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const payload = { projectId: pid, module: String(o.module || "").trim(), edits: num(o.edits), failed: num(o.failed), reason: String(o.reason || "rework_hotspot").trim() };
    if (typeof root.__v9OpenSessionInspector === "function") { try { root.__v9OpenSessionInspector(sid, payload); } catch (_err) {} }
    if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") {
      try { root.dispatchEvent(new CustomEvent("v9:inspect-session", { detail: Object.assign({ sessionId: sid }, payload) })); } catch (_err2) {}
    }
  }

  function flushPendingInspectorFocus(bundle) {
    const st = V9.state, pending = st && st._pendingInspectorFocus;
    if (!pending || !pending.sid || !bundle || !bundle.project_scope) return;
    const bPid = String(bundle.project_scope.project_id || "").trim(), curPid = String(st.soloProject || "").trim();
    if (pending.pid && bPid !== pending.pid && curPid !== pending.pid) return;
    st.selectedSession = pending.sid;
    const sel = typeof document !== "undefined" && document.getElementById ? document.getElementById("v9AnalyticsSessionSelect") : null;
    const hasOpt = Boolean(sel && sel.options && Array.from(sel.options).some((o) => o && o.value === pending.sid));
    const runApply = () => {
      if (!st._pendingInspectorFocus || st._pendingInspectorFocus.sid !== pending.sid) return;
      const meta = st._pendingInspectorFocus.opts || {};
      st._pendingInspectorFocus = null;
      applyInspectorSelection(pending.pid, pending.sid, meta.reason, meta.hotspotObj);
      notifySessionInspector(pending.pid, pending.sid, meta);
    };
    if (hasOpt || !V9.ProjectView) runApply(); else Promise.resolve().then(runApply);
  }

  function openSessionInspector(projectId, sessionId, opts) {
    const st = (V9.state = V9.state || {}), pid = String(projectId || "").trim(), sid = String(sessionId || "").trim();
    if (!sid) return false;
    const meta = opts && typeof opts === "object" ? opts : {};
    st.selectedSession = sid;
    const curPid = String(st.soloProject || "").trim(), curView = String(st.cockpitView || "analytics").trim();
    const ok = applyInspectorSelection(pid, sid, meta.reason, meta.hotspotObj);
    notifySessionInspector(pid, sid, meta);
    if ((pid && pid !== curPid) || curView !== "analytics") {
      const targetPid = pid || curPid;
      st._pendingInspectorFocus = { pid: targetPid, sid, opts: meta };
      if (typeof V9.openProjectAnalytics === "function") V9.openProjectAnalytics(targetPid);
      else if (typeof V9.openProjectScope === "function") V9.openProjectScope(targetPid, "analytics");
      return true;
    }
    st._pendingInspectorFocus = null;
    return ok;
  }

  function isWorkspaceUnlocked(st) {
    if (!st || st.locked === true) return false;
    if (typeof V9.isLiveAuthenticated === "function") return Boolean(V9.isLiveAuthenticated());
    if ("sessionUnlocked" in st || "passphrase" in st) return Boolean(st.sessionUnlocked || st.passphrase);
    return true;
  }

  async function postDigestRunNow(projectId, period) {
    const payload = JSON.stringify({ action: "run_now", project_id: projectId, period });
    if (typeof V9.apiFetch === "function") {
      return V9.apiFetch("/web/api/digest", { method: "POST", headers: { "Content-Type": "application/json" }, body: payload });
    }
    const base = typeof V9.getBasePath === "function" ? V9.getBasePath() : "";
    const headers = typeof V9.authHeaders === "function" ? V9.authHeaders({ "Content-Type": "application/json" }) : { "Content-Type": "application/json" };
    const res = await fetch(`${base}/web/api/digest`, { method: "POST", credentials: "same-origin", headers, body: payload });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 || res.status === 403 || data?.locked) return { ok: false, locked: true };
    if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`);
    return data;
  }

  async function handleRunNowClick() {
    if (digestBusy) return;
    const st = V9.state || {}, activeB = st.bundle || lastBundle;
    if (st.demoMode) { V9.showToast?.("Demo snapshot — live server required"); return; }
    if (!isWorkspaceUnlocked(st)) { V9.showToast?.("Unlock workspace to refresh insights"); return; }
    const curPid = resolveCurrentProjectId(activeB), curPeriod = resolveCurrentPeriodKey(activeB);
    digestBusy = true;
    setInsightsBtnBusy(true);
    let shouldReload = false;
    try {
      const res = await postDigestRunNow(curPid, curPeriod);
      if (res && res.locked) V9.showToast?.("Unlock workspace to refresh insights");
      else if (!res || res.ok === false || res.error) V9.showToast?.(String((res && res.error) || "Insights refresh failed"));
      else {
        if (lastBundle && typeof lastBundle === "object") lastBundle.api_digest = res;
        if (st.bundle && typeof st.bundle === "object") st.bundle.api_digest = res;
        V9.showToast?.(res.skipped_idle || res.skipped ? (res.idle_note || "Insights checked") : "Insights refreshed");
        shouldReload = true;
      }
    } catch (err) {
      const isLocked = Boolean(err && (err.status === 401 || err.status === 403));
      V9.showToast?.(isLocked ? "Unlock workspace to refresh insights" : String((err && err.message) || "Insights refresh failed"));
    } finally {
      digestBusy = false;
      const nextB = (V9.state && V9.state.bundle) || lastBundle;
      if (nextB) render(nextB); else setInsightsBtnBusy(false);
      if (shouldReload) {
        const reloadFn = typeof V9.reloadStats === "function" ? V9.reloadStats : (typeof V9.loadStats === "function" ? V9.loadStats : null);
        if (reloadFn) Promise.resolve(reloadFn({ refresh: true })).catch(() => {});
      }
    }
  }

  function findTargetEl(target, host, matchFn) {
    for (let cur = target; cur && cur !== host.parentNode; cur = cur.parentNode) {
      if (matchFn(cur)) return cur;
      if (cur === host) break;
    }
    return null;
  }

  function bindHostEvents(host) {
    if (host && !boundHosts.has(host) && typeof host.addEventListener === "function") {
      boundHosts.add(host);
      host.addEventListener("click", (ev) => {
        const tgt = ev && ev.target;
        const btn = tgt && tgt.closest ? tgt.closest("#v9EfficiencyInsightsBtn") : findTargetEl(tgt, host, (el) => el.id === "v9EfficiencyInsightsBtn");
        if (btn && host.contains(btn)) { handleRunNowClick(); return; }
        const act = tgt && tgt.closest ? tgt.closest("[data-hotspot-session]") : findTargetEl(tgt, host, (el) => Boolean(el.getAttribute && el.getAttribute("data-hotspot-session")));
        if (act && host.contains(act)) {
          const pid = act.getAttribute("data-hotspot-project") || "", sid = act.getAttribute("data-hotspot-session") || "";
          const rIdx = act.getAttribute("data-eff-row"), mIdx = act.getAttribute("data-eff-mod");
          const row = rIdx != null ? renderedHotspots[Number(rIdx)] : null;
          const mod = row ? (mIdx != null ? row.modules[Number(mIdx)] : row.modules[0]) : null;
          const opts = row ? { module: (mod && mod.label) || row.topModule || "", edits: row.totalEdits, failed: row.sessFailed, reason: row.reason, hotspotObj: (mod && mod.hotspot) || row.hotspotObj || null } : {};
          if (sid) openSessionInspector(pid, sid, opts);
        }
      });
    }
    if (!digestEvtBound && typeof root.addEventListener === "function") {
      digestEvtBound = true;
      root.addEventListener("v9-digest-changed", (ev) => {
        const det = ev && ev.detail, nextD = det && (det.api_digest || det.digest || (det.cadence_hours != null ? det : null));
        const curB = (V9.state && V9.state.bundle) || lastBundle;
        if (curB && nextD && typeof nextD === "object") curB.api_digest = Object.assign({}, curB.api_digest || {}, nextD);
        if (lastBundle && lastBundle !== curB && nextD && typeof nextD === "object") lastBundle.api_digest = Object.assign({}, lastBundle.api_digest || {}, nextD);
        if (curB) render(curB);
      });
    }
  }

  function render(bundle) {
    const host = typeof document !== "undefined" ? document.getElementById("v9EfficiencyCard") : null;
    if (!host) return;
    if (!bundle || typeof bundle !== "object") { lastBundle = null; renderedHotspots = []; host.classList.add("hidden"); host.innerHTML = ""; return; }
    lastBundle = bundle;
    host.classList.remove("hidden");
    const rw = bundle.rework_summary || {}, kpis = bundle.kpis || {};
    const m = computeReworkMetrics(rw, { steps: kpis.window_steps, tools: kpis.window_tool_calls != null ? kpis.window_tool_calls : kpis.window_tools });
    const spanTag = resolveSpanTag(bundle), isIdle = m.editOps <= 0;
    const subLine = !isIdle ? `${fmtN(m.sessEdits)} sessions with edits · ${fmtN(m.tools)} tool calls` : (m.tools > 0 ? `${fmtN(m.tools)} tool calls · 0 file edits` : "No file edits in selected period");
    const head = `<div class="v9-card-head"><div class="v9-eff-head-left"><h2 id="v9EfficiencyTitle" class="v9-card-title">Efficiency &amp; Rework</h2><span class="v9-eff-span-tag">${esc(spanTag)}</span><span class="v9-card-sub">${esc(subLine)}</span></div><div class="v9-eff-head-right">${renderInsightsHeaderBtn(bundle, digestBusy)}</div></div>`;
    const readMb = m.readBytes / (1024 * 1024), readMbTxt = m.readBytes > 0 && readMb < 0.1 ? readMb.toFixed(2) : readMb.toFixed(1);
    const tiles = [
      renderTile({ label: "First-Pass Clean %", value: !isIdle && m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—", sub: isIdle ? "0 edits · 0 loops" : `${fmtN(m.editOps)} edits · ${fmtN(m.loops)} loops`, title: isIdle ? "No file edits in selected period" : `Formula: 100% - (rework_loops / edit_ops) = 100% - (${m.loops} / ${m.editOps})` }),
      renderTile({ label: "Edits per File per Session", value: !isIdle && m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "—", sub: isIdle ? "0 files · 0 sessions" : `${fmtN(m.uniqFiles)} files · ${fmtN(m.sessEdits)} sessions`, title: isIdle ? "No file edits in selected period" : `Mean edits per unique file per session (${m.uniqFiles} files across ${m.sessEdits} sessions)` }),
      renderTile({ label: "KB Read per Edit", value: !isIdle && m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB` : "—", sub: `${readMbTxt} MB read`, title: isIdle ? "No file edits in selected period" : `Formula: (read_bytes / 1024) / edit_ops = ${m.readKb.toFixed(1)} KB / ${m.editOps}` }),
      renderTile({ label: "Tool Success %", value: m.toolSuccessPct != null ? `${m.toolSuccessPct.toFixed(1)}%` : "—", sub: `${fmtN(m.tools)} calls · ${fmtN(m.failedSteps)} failed ${m.failedSteps === 1 ? "step" : "steps"}`, title: m.tools > 0 ? `Tool call success rate: ${fmtN(m.tools)} calls · ${fmtN(m.failedSteps)} failed steps` : "No tool calls recorded in selected period" }),
    ].join("");
    const emptyNotice = isIdle && m.tools <= 0 ? `<div class="v9-eff-empty" role="status">No file edits in selected period</div>` : "";
    host.innerHTML = `${head}<div class="v9-eff-grid v9-eff-kpis">${tiles}</div>${emptyNotice}${renderHotspotsStripHtml(bundle, m)}`;
    bindHostEvents(host);
    flushPendingInspectorFocus(bundle);
  }

  function isReadOnlySubagentRole(item) {
    if (!item || typeof item !== "object") return false;
    if (item.is_read_only === true || String(item.role_mode || "").toUpperCase() === "RO") return true;
    return RO_ROLES.has(String(item.role || "").toLowerCase());
  }

  function getSubagentSortMetrics(item) {
    const isRO = isReadOnlySubagentRole(item), m = computeReworkMetrics(item);
    if (isRO) { const eff = m.readKbPerStep != null ? m.readKbPerStep : -1; return { isRO: true, cleanSortVal: -2, effSortVal: eff, clean: -2, efficiency: eff }; }
    const cl = m.firstPassCleanPct != null ? m.firstPassCleanPct : -1, eff = m.editsPerFile != null ? m.editsPerFile : -1;
    return { isRO: false, cleanSortVal: cl, effSortVal: eff, clean: cl, efficiency: eff };
  }

  function renderSubagentEfficiencyCells(item) {
    const isRO = isReadOnlySubagentRole(item), m = computeReworkMetrics(item);
    if (isRO) {
      const kbStr = m.readKbPerStep != null ? m.readKbPerStep.toFixed(2) : null;
      const roTip = `Read-only role · ${m.readKb.toFixed(1)} KB read across ${fmtN(m.steps)} steps${kbStr ? ` (${kbStr} KB/step)` : ""}`;
      const effInner = kbStr != null ? `<span class="v9-eff-cell-val">${esc(kbStr)}</span> <span class="v9-cell-sub">KB/step</span>` : `<span class="v9-eff-cell-val" data-tone="muted">—</span>`;
      return `<td data-col="clean" class="num v9-col-secondary v9-mono-num v9-cell-nowrap"><span class="v9-mini-pill" data-tone="ro" title="Read-only role (no file edits expected)">RO</span> <span class="v9-eff-cell-val" data-tone="muted">—</span></td><td data-col="efficiency" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(roTip)}">${effInner}</td>`;
    }
    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—", readEditTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "—";
    const rwTip = m.editOps > 0 ? `edit_ops: ${fmtN(m.editOps)} · unique_files_edited: ${fmtN(m.uniqFiles)} · read_kb_per_edit: ${readEditTxt} · rework_loops: ${fmtN(m.loops)}` : "No file edits recorded in window";
    const effInner = m.editsPerFile != null ? `<span class="v9-eff-cell-val">${esc(m.editsPerFile.toFixed(2))}</span> <span class="v9-cell-sub">/file</span>` : `<span class="v9-eff-cell-val" data-tone="muted">—</span>`;
    return `<td data-col="clean" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(rwTip)}"><span class="v9-mini-pill" data-tone="rw">RW</span> <span class="v9-eff-cell-val"${m.firstPassCleanPct == null ? ' data-tone="muted"' : ""}>${esc(cleanStr)}</span></td><td data-col="efficiency" class="num v9-col-secondary v9-mono-num v9-cell-nowrap" title="${esc(rwTip)}">${effInner}</td>`;
  }

  function normalizeUnregAgg(unregAgg) {
    const rawList = Array.isArray(unregAgg) ? unregAgg : (unregAgg && Array.isArray(unregAgg.items || unregAgg.entries) ? (unregAgg.items || unregAgg.entries) : null);
    if (!rawList) return unregAgg || {};
    let editOps = 0, uniqFiles = 0, loops = 0, readBytes = 0, steps = 0, roSteps = 0, rwCount = 0, roCount = 0;
    rawList.forEach((entry) => {
      const it = entry && entry.item ? entry.item : (entry || {}), st = Math.max(0, num(it.steps));
      steps += st; readBytes += Math.max(0, num(it.read_bytes));
      if (isReadOnlySubagentRole(it)) { roCount += 1; roSteps += st; }
      else { rwCount += 1; editOps += Math.max(0, num(it.edit_ops)); uniqFiles += Math.max(0, num(it.unique_files_edited)); loops += Math.max(0, num(it.rework_loops)); }
    });
    const allRO = roCount > 0 && rwCount === 0;
    return { edit_ops: editOps, unique_files_edited: uniqFiles, rework_loops: loops, read_bytes: readBytes, steps: allRO ? roSteps : steps, is_read_only: allRO, role_mode: allRO ? "RO" : "RW" };
  }

  const renderUnregEfficiencyCells = (unregAgg) => renderSubagentEfficiencyCells(normalizeUnregAgg(unregAgg));

  function renderProjectEfficiencyCells(p) {
    const proj = p && typeof p === "object" ? p : {}, src = proj.rework_summary || proj.rework_counters || proj;
    const m = computeReworkMetrics({
      ...src,
      first_pass_clean_pct: proj.first_pass_clean_pct != null ? proj.first_pass_clean_pct : src.first_pass_clean_pct,
      edits_per_file_per_session: proj.edits_per_file_per_session != null ? proj.edits_per_file_per_session : src.edits_per_file_per_session,
      edits_per_file: proj.edits_per_file != null ? proj.edits_per_file : src.edits_per_file,
      read_kb_per_edit: proj.read_kb_per_edit != null ? proj.read_kb_per_edit : src.read_kb_per_edit,
      tool_success_pct: proj.tool_success_pct != null ? proj.tool_success_pct : src.tool_success_pct,
    }, { steps: proj.window_steps });
    const cleanStr = m.firstPassCleanPct != null ? `${m.firstPassCleanPct.toFixed(1)}%` : "—", editsStr = m.editsPerFile != null ? m.editsPerFile.toFixed(2) : "—";
    const readTxt = m.readKbPerEdit != null ? `${m.readKbPerEdit.toFixed(1)} KB/edit` : "—";
    const tip = m.editOps > 0 ? `edit_ops: ${fmtN(m.editOps)} · rework_loops: ${fmtN(m.loops)} · read_kb_per_edit: ${readTxt}` : "No file edits in selected period";
    return `<td data-col="clean" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val"${m.firstPassCleanPct == null ? ' data-tone="muted"' : ""}>${esc(cleanStr)}</span></td><td data-col="edits_file" class="v9-col-secondary num v9-mono-num v9-cell-nowrap" title="${esc(tip)}"><span class="v9-eff-cell-val"${m.editsPerFile == null ? ' data-tone="muted"' : ""}>${esc(editsStr)}</span></td>`;
  }

  V9.openSessionInspector = openSessionInspector;
  if (root.V9 && root.V9 !== V9) root.V9.openSessionInspector = openSessionInspector;
  V9.EfficiencyCard = { render, focusPulse, openSessionInspector, isReadOnlySubagentRole, getSubagentSortMetrics, renderSubagentEfficiencyCells, renderUnregEfficiencyCells, renderProjectEfficiencyCells };
})();
