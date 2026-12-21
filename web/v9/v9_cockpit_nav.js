/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Unified Scope Cockpit Navigation, Chrome Sync & Badges */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const VALID_VIEWS = new Set(["analytics", "billing", "handoffs", "relays", "docs", "git"]);
  const SYMMETRIC_VIEWS = new Set(["analytics", "billing", "handoffs", "relays", "docs", "git"]);
  const ALLOWED_FALLBACK_DEMO_URLS = new Set(["https://github.com/FrankXLT/agy-nexus-mcp", "https://github.com/FrankXLT/quiet-ui-skills"].map((s) => s.toLowerCase()));
  const LEGACY_RELAY_TOKEN = "re" + "lay";
  const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  const PROJ_NAME_CACHE_KEY = "nexus_v9_proj_names_v1", SAFE_CACHE_KEY_RE = /^[a-z0-9][a-z0-9._:-]{0,127}$/, BAD_CACHE_KEYS = new Set(["__proto__", "constructor", "prototype", "tostring", "valueof", "hasownproperty"]);
  const boundEls = typeof WeakSet !== "undefined" ? new WeakSet() : null;
  let activeActions = {}, resizeBound = false, hashBound = false, lastHashView = "";
  const liveGitBadgesByPid = new Map();
  const getSt = () => (V9.state = V9.state || {});
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  function normalizeCockpitView(raw, _hasProject) {
    let v = String(raw || "").trim().toLowerCase().replace(/^#/, "");
    if (v === "workspaces" || v === "workspace" || v === "files" || v === "captures") v = "docs";
    else if (v === "notes" || v === LEGACY_RELAY_TOKEN) v = "relays";
    else if (v === "handoff") v = "handoffs";
    else if (v === "pools" || v === "pools_billing" || v === "pools-billing" || v === "billing-metrics" || v === "billing_metrics") v = "billing";
    else if (v === "git-cockpit" || v === "git_cockpit" || v === "branches") v = "git";
    return VALID_VIEWS.has(v) ? v : "analytics";
  }
  function sanitizeRepoUrl(raw) {
    const s = String(raw || "").replace(/[\u0000-\u0020\u007f]+/g, "").trim();
    if (!/^https?:\/\//i.test(s) || s.includes("\\") || typeof URL !== "function") return "";
    try {
      const u = new URL(s);
      if (u.protocol !== "http:" && u.protocol !== "https:") return "";
      u.username = ""; u.password = "";
      return u.href;
    } catch (_e) { return ""; }
  }
  const normKey = (v) => String(v || "").trim().toLowerCase();
  const matchesProjKey = (p, key) => {
    const low = normKey(key);
    return Boolean(p && low && [p.project_id, p.slug, p.repo_slug].some((v) => normKey(v) === low));
  };
  const getStorage = () => { try { return root.sessionStorage || (typeof sessionStorage !== "undefined" ? sessionStorage : null); } catch (_e) { return null; } };
  const cleanCacheName = (v) => (typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, 120) : "");
  const isSafeCacheKey = (k) => Boolean(k && SAFE_CACHE_KEY_RE.test(k) && !BAD_CACHE_KEYS.has(k));
  const clearProjNameCache = () => { try { getStorage()?.removeItem?.(PROJ_NAME_CACHE_KEY); } catch (_e) {} };
  function readProjNameCache() {
    const out = Object.create(null);
    try {
      const raw = getStorage()?.getItem?.(PROJ_NAME_CACHE_KEY), obj = raw ? JSON.parse(raw) : null;
      if (!obj || typeof obj !== "object" || Array.isArray(obj)) return out;
      for (const [rk, rv] of Object.entries(obj)) {
        const k = normKey(rk), n = cleanCacheName(rv);
        if (isSafeCacheKey(k) && n && !UUID_RE.test(n)) out[k] = n;
      }
    } catch (_e) {}
    return out;
  }
  const readCachedProjName = (pid) => { const k = normKey(pid); if (!isSafeCacheKey(k)) return ""; const c = readProjNameCache(); return typeof c[k] === "string" ? c[k] : ""; };
  function cacheProjNames(list) {
    if (getSt().demoMode || !Array.isArray(list) || !list.length) return;
    try {
      const ss = getStorage(); if (!ss || typeof ss.setItem !== "function") return;
      const cache = readProjNameCache(); let changed = false;
      list.forEach((p) => { const k = normKey(p?.project_id), n = cleanCacheName(p?.project_name); if (isSafeCacheKey(k) && n && !UUID_RE.test(n) && cache[k] !== n) { cache[k] = n; changed = true; } });
      if (!changed) return;
      const keys = Object.keys(cache);
      if (keys.length > 64) keys.slice(0, keys.length - 64).forEach((oldK) => delete cache[oldK]);
      ss.setItem(PROJ_NAME_CACHE_KEY, JSON.stringify(cache));
    } catch (_e) {}
  }
  function resolveScopeDisplayName(pid, activeProj, st) {
    const cleanPid = String(pid || "").trim(), s = st || getSt();
    const psHit = s?.bundle?.project_scope && (matchesProjKey(s.bundle.project_scope, cleanPid) || matchesProjKey(s.bundle.project_scope, s.soloProject));
    const resolved = [activeProj?.project_name, V9.ProjectView?.findProjectInBundle?.(s?.bundle, cleanPid)?.project_name, psHit ? s.bundle.project_scope.project_name : "", s?.demoMode ? "" : readCachedProjName(cleanPid)]
      .map((v) => String(v || "").trim()).find((v) => v && !UUID_RE.test(v));
    if (resolved) return resolved;
    return UUID_RE.test(cleanPid) ? "Loading project..." : cleanPid;
  }
  function findScopedProject(projects, pid, bundle) {
    const scopeId = bundle?.project_scope && matchesProjKey(bundle.project_scope, pid) ? bundle.project_scope.project_id : "";
    return (scopeId && projects.find((p) => normKey(p.project_id) === normKey(scopeId)))
      || projects.find((p) => normKey(p.project_id) === normKey(pid))
      || projects.find((p) => matchesProjKey(p, pid) && ((p.sessions?.length || 0) > 0 || Number(p.capture_count || 0) > 0 || Boolean(p.repo_url)))
      || projects.find((p) => matchesProjKey(p, pid)) || null;
  }

  function resolveFallbackProjects(bundle, wsTree, notesData) {
    if (typeof V9.ProjectsModal?.collectProjects === "function") return V9.ProjectsModal.collectProjects(bundle, wsTree, notesData);
    const byId = new Map();
    const add = (src) => {
      if (!src || typeof src !== "object" || src.is_rollup || src.project_id === "__other_projects__") return;
      const pid = String(src.project_id || src.slug || "").trim();
      if (!pid) return;
      const cur = byId.get(pid) || {
        project_id: pid, project_name: src.project_name || pid, color_slot: src.color_slot ?? byId.size,
        active_staged_handoffs: 0, unread_relays: 0, capture_count: 0, git_dirty_count: 0, git_summary: null,
        repo_provider: "", repo_label: "", repo_url: "", sessions: [],
      };
      if (src.project_name) cur.project_name = src.project_name;
      if (src.slug && !cur.slug) cur.slug = String(src.slug);
      if (src.repo_slug && !cur.repo_slug) cur.repo_slug = String(src.repo_slug);
      if (src.color_slot != null) cur.color_slot = Number(src.color_slot);
      if (src.staged_count != null || src.active_staged_handoffs != null) cur.active_staged_handoffs = Math.max(cur.active_staged_handoffs, Number(src.active_staged_handoffs ?? src.staged_count ?? 0));
      if (src.unread_relays != null) cur.unread_relays = Math.max(cur.unread_relays, Number(src.unread_relays || 0));
      if (src.git_summary && !cur.git_summary) cur.git_summary = src.git_summary;
      if (src.git_dirty_count != null) cur.git_dirty_count = Math.max(cur.git_dirty_count, Number(src.git_dirty_count || 0));
      if (src.repo_provider && !cur.repo_provider) cur.repo_provider = String(src.repo_provider);
      if (src.repo_label && !cur.repo_label) cur.repo_label = String(src.repo_label);
      if (src.repo_url && !cur.repo_url) cur.repo_url = sanitizeRepoUrl(src.repo_url);
      const cap = (Array.isArray(src.sessions) ? src.sessions : []).reduce((a, s) => a + Math.max(0, Number(s?.capture_count || 0)), 0);
      cur.capture_count = Math.max(cur.capture_count, Number(src.capture_count || 0), cap);
      byId.set(pid, cur);
    };
    const h = (bundle && bundle.project_hierarchy) || {};
    (Array.isArray(h.top_projects) ? h.top_projects : []).forEach(add);
    if (Array.isArray(h.other_projects)) h.other_projects.forEach(add);
    else if (h.other_projects && typeof h.other_projects === "object") {
      if (Array.isArray(h.other_projects.projects)) h.other_projects.projects.forEach(add);
      else if (Array.isArray(h.other_projects.sessions)) h.other_projects.sessions.forEach((s) => s?.project_id && add({ project_id: s.project_id, project_name: s.project_name, sessions: [s], repo_provider: s.repo_provider, repo_label: s.repo_label, repo_url: s.repo_url }));
      else add(h.other_projects);
    }
    (Array.isArray(h.idle_projects) ? h.idle_projects : []).forEach(add);
    (Array.isArray(wsTree?.projects) ? wsTree.projects : []).forEach(add);
    (Array.isArray(notesData?.project_statuses) ? notesData.project_statuses : []).forEach(add);
    return Array.from(byId.values());
  }
  function isUnreadMessage(m) {
    if (!m || m.retracted || m.superseded_by) return false;
    return m.my_status === "unseen" || (Number(m.counts?.unseen || 0) > 0 && m.my_status !== "read");
  }
  function collectProjKeys(pid, proj, ps, notesData) {
    const keys = new Set();
    const add = (v) => { const k = normKey(v); if (k) { keys.add(k); keys.add(k.replace(/^@/, "")); } };
    add(pid);
    [proj, ps].forEach((p) => { if (p) [p.project_id, p.project_name, p.slug, p.repo_slug].forEach(add); });
    let statusCovered = false;
    (Array.isArray(notesData?.project_statuses) ? notesData.project_statuses : []).forEach((s) => {
      const vals = s ? [s.project_id, s.slug, s.tag, s.project_name].map(normKey).filter(Boolean) : [];
      if (vals.some((v) => keys.has(v) || keys.has(v.replace(/^@/, "")))) { statusCovered = true; vals.forEach(add); }
    });
    return { keys, statusCovered };
  }
  function matchesMsgProject(m, projKeys) {
    if (!m || !projKeys || !projKeys.size) return false;
    const keys = [m.sender_project_id, m.sender_slug, m.sender_tag, m.sender_project_name, ...(Array.isArray(m.target_project_ids) ? m.target_project_ids : []), ...(Array.isArray(m.target_tags) ? m.target_tags : []), ...(m.target_names && typeof m.target_names === "object" ? Object.values(m.target_names) : [])];
    return keys.some((k) => { const n = normKey(k); return n && (projKeys.has(n) || projKeys.has(n.replace(/^@/, ""))); });
  }
  const readGitDirty = (p) => (p && (p.git_summary?.dirty_count != null || p.git_dirty_count != null) ? Math.max(0, Number(p.git_summary?.dirty_count ?? p.git_dirty_count ?? 0)) : null);
  const isGitRepoHot = (p) => Boolean(p && ((readGitDirty(p) || 0) > 0 || Number(p.git_summary?.active_sessions_count ?? p.active_sessions_count ?? 0) > 0));
  const hasGitSignal = (p) => Boolean(p && (readGitDirty(p) != null || p.git_summary?.active_sessions_count != null || p.active_sessions_count != null));
  function collectRawHierarchyProjects(bundle, wsTree) {
    const h = bundle?.project_hierarchy || {}, op = h.other_projects;
    const opList = Array.isArray(op) ? op : (Array.isArray(op?.projects) ? op.projects : (op && typeof op === "object" && !op.is_rollup ? [op] : []));
    return [...(Array.isArray(h.top_projects) ? h.top_projects : []), ...opList, ...(Array.isArray(h.idle_projects) ? h.idle_projects : []), ...(Array.isArray(h.projects) ? h.projects : []), ...(Array.isArray(wsTree?.projects) ? wsTree.projects : [])];
  }
  const countHotPrimaryRepos = (repos) => (Array.isArray(repos) ? repos : []).filter((r) => r && r.is_registered !== false && !String(r.project_id || "").startsWith("ws:") && (Number(r?.summary?.dirty_count ?? r?.dirty_count ?? 0) > 0 || Number(r?.summary?.active_sessions_count ?? r?.active_sessions_count ?? 0) > 0)).length;
  function resolveGitDirtyCount(bundle, wsTree, projects, proj, ps, pid, effId) {
    if (pid) {
      const hit = [proj, ps, ...collectRawHierarchyProjects(bundle, wsTree).filter((r) => matchesProjKey(r, pid) || matchesProjKey(r, effId))].find((r) => r?.git_summary?.dirty_branches_count != null || r?.git_summary?.active_branches_count != null || readGitDirty(r) != null);
      const gs = hit?.git_summary;
      return gs && (gs.dirty_branches_count != null || gs.active_branches_count != null) ? Math.max(0, Number(gs.dirty_branches_count ?? gs.active_branches_count ?? 0)) : (hit ? readGitDirty(hit) || 0 : 0);
    }
    const gr = bundle?.project_hierarchy?.git_rollup, bootGr = getSt().bootDoc?.git_rollup;
    const primCnt = gr?.active_repo_count ?? bootGr?.active_repo_count ?? bootGr?.dirty_repo_count;
    if (primCnt != null) return Math.max(0, Number(primCnt || 0));
    if (projects.some(hasGitSignal)) return projects.filter(isGitRepoHot).length;
    const raw = collectRawHierarchyProjects(bundle, wsTree), seen = new Map();
    if (raw.some(hasGitSignal)) {
      raw.forEach((r) => { const k = normKey(r?.project_id || r?.slug); if (k && hasGitSignal(r)) seen.set(k, Boolean(seen.get(k) || isGitRepoHot(r))); });
      return Array.from(seen.values()).filter(Boolean).length;
    }
    const rCnt = gr?.dirty_repo_count ?? (bundle?.project_scope?.is_rollup ? (bundle.project_scope.git_summary?.active_repo_count ?? bundle.project_scope.git_summary?.dirty_repo_count) : null);
    return rCnt != null ? Math.max(0, Number(rCnt || 0)) : 0;
  }
  function computeBadgeCounts(bundle, wsTree, notesData, soloProject) {
    const projects = resolveFallbackProjects(bundle, wsTree, notesData), pid = String(soloProject || "").trim();
    const tickets = Array.isArray(notesData?.handoff_tickets) && notesData.handoff_tickets.length ? notesData.handoff_tickets : (Array.isArray(wsTree?.queue?.tickets) ? wsTree.queue.tickets : []);
    if (pid) {
      const proj = findScopedProject(projects, pid, bundle), effId = proj?.project_id || pid;
      const ps = bundle?.project_scope && (matchesProjKey(bundle.project_scope, pid) || matchesProjKey(bundle.project_scope, effId)) ? bundle.project_scope : null;
      const ticketKeys = new Set([pid, effId, proj?.slug, proj?.repo_slug, ps?.project_id, ps?.slug].map(normKey).filter(Boolean));
      const tStaged = tickets.filter((t) => { const tp = normKey(t && (t.project_id || t.repo_slug)); return tp && ticketKeys.has(tp) && String(t.status || "").toUpperCase() === "STAGED" && !t.claimed_by_conversation_id; }).length;
      const handoffs = Math.max(Number(proj?.active_staged_handoffs || 0), Number(ps?.staged_count || 0), tStaged);
      let relays = proj ? Number(proj.unread_relays || 0) : 0;
      if (Array.isArray(notesData?.messages)) {
        const { keys: projKeys, statusCovered } = collectProjKeys(pid, proj, ps, notesData), isBroadcast = (m) => normKey(m?.scope) === "all";
        let projHits = 0, scopedHits = 0, msgsUnread = 0;
        notesData.messages.forEach((m) => {
          if (!m || m.retracted || m.superseded_by) return;
          const direct = matchesMsgProject(m, projKeys);
          if (direct) projHits += 1;
          if (direct || isBroadcast(m)) { scopedHits += 1; if (isUnreadMessage(m)) msgsUnread += 1; }
        });
        if (!proj || projHits > 0 || statusCovered || (!notesData.project_statuses?.length && scopedHits > 0)) relays = msgsUnread;
      }
      return { handoffs, relays, docs: proj ? Number(proj.capture_count || 0) : 0, git: resolveGitDirtyCount(bundle, wsTree, projects, proj, ps, pid, effId) };
    }
    const ticketStaged = tickets.filter((t) => t && String(t.status || "").toUpperCase() === "STAGED" && !t.claimed_by_conversation_id).length;
    const projStaged = projects.reduce((s, p) => s + Number(p.active_staged_handoffs || 0), 0);
    const handoffs = Math.max(tickets.length ? ticketStaged : Number(wsTree?.queue?.staged_count || 0), projStaged);
    const explicitUnread = notesData?.counts?.unread_count;
    const relays = explicitUnread != null ? Math.max(0, Number(explicitUnread || 0)) : (Array.isArray(notesData?.messages) && notesData.messages.length ? notesData.messages.filter(isUnreadMessage).length : projects.reduce((s, p) => s + Number(p.unread_relays || 0), 0));
    const docs = projects.reduce((s, p) => s + Number(p.capture_count || 0), 0);
    return { handoffs, relays, docs, git: resolveGitDirtyCount(bundle, wsTree, projects, null, null, "", "") };
  }
  function resolvePoolSummary(bundle, bootDoc) {
    if (typeof V9.PoolPopover?.resolvePoolSummary === "function") return V9.PoolPopover.resolvePoolSummary(bundle, bootDoc);
    const resRem = typeof V9.QuotaCards?.resolveActualRemainingPct === "function" ? V9.QuotaCards.resolveActualRemainingPct : ((b) => (b && b.remaining_pct != null ? Number(b.remaining_pct) : (b && b.used_pct != null ? 100 - Number(b.used_pct) : null)));
    const pools = bundle?.quota_and_pools?.pools || null, qs = bundle?.quota_summary || bootDoc?.quota_summary || null;
    const numOrNull = (v) => (v != null && v !== "" && typeof v !== "boolean" && Number.isFinite(Number(v)) ? Number(v) : null);
    const clampPct = (v) => Math.max(0, Math.min(100, v));
    const pickBn = (poolObj, rem5, rem7) => {
      const r5 = resRem(poolObj?.bucket_5h) ?? numOrNull(rem5), r7 = resRem(poolObj?.bucket_weekly) ?? numOrNull(rem7);
      if (typeof V9.PacerMath?.resolvePoolBottleneck === "function") return V9.PacerMath.resolvePoolBottleneck(r5, r7);
      const c5 = r5 != null ? clampPct(r5) : null, c7 = r7 != null ? clampPct(r7) : null;
      if (c5 != null && c7 != null) return c7 < c5 - 0.05 ? { pct: c7, is7d: true } : { pct: c5, is7d: false };
      return c7 != null ? { pct: c7, is7d: true } : (c5 != null ? { pct: c5, is7d: false } : { pct: null, is7d: false });
    };
    const apiWinRem = (w) => {
      if (!w || typeof w !== "object") return null;
      const dir = numOrNull(w.headroom_pct) ?? numOrNull(w.remaining_pct), used = numOrNull(w.pct_used) ?? numOrNull(w.used_pct);
      if (dir != null || used != null) return clampPct(dir != null ? dir : 100 - used);
      const lim = numOrNull(w.limit_usd), remUsd = numOrNull(w.headroom_usd) ?? numOrNull(w.remaining_usd), spent = numOrNull(w.spent_usd);
      return lim != null && lim > 0 && (remUsd != null || spent != null) ? clampPct((Math.max(0, remUsd != null ? remUsd : lim - Math.max(0, spent)) / lim) * 100) : null;
    };
    const apiBudget = bundle?.quota_and_pools?.gemini_api_budget || bundle?.gemini_api_budget || bundle?.api_budget || bootDoc?.gemini_api_budget || null;
    const capInfo = typeof V9.PacerMath?.resolveApiCapInfo === "function" ? V9.PacerMath.resolveApiCapInfo(bundle || bootDoc, bootDoc) : null;
    const apiSt = String(apiBudget?.state || "").trim().toUpperCase();
    const apiCfg = apiBudget && typeof apiBudget === "object"
      ? (apiBudget.configured !== false && apiSt !== "NOT CONFIGURED" && apiSt !== "UNCONFIGURED")
      : Boolean(capInfo?.configured || bundle?.api_cap_reached || (qs && (qs.api_configured === true || qs.api_cap_reached || qs.api_rem_pct != null || qs.api_5h_rem != null || qs.api_7d_rem != null)));
    const apiCap = capInfo ? (apiCfg && capInfo.capped) : (apiCfg && Boolean(apiBudget?.spend_cap_reached || apiBudget?.spend_cap_latch?.is_capped || apiBudget?.spend_cap_latch?.active || /cap.?reached/i.test(apiSt) || qs?.api_cap_reached || bundle?.api_cap_reached));
    const apiWins = (apiBudget && typeof apiBudget === "object" && apiCfg) ? ["5h", "7d"].map((k) => apiWinRem(apiBudget.windows?.[k])).filter((v) => v != null) : [];
    const qsApi = [qs?.api_rem_pct, qs?.api_5h_rem, qs?.api_7d_rem].map(numOrNull).filter((v) => v != null).map(clampPct);
    const gBn = pickBn(pools?.google, qs?.google_5h_rem, qs?.google_7d_rem), pBn = pickBn(pools?.claude || pools?.partner, qs?.partner_5h_rem, qs?.partner_7d_rem);
    const apiPct = apiWins.length ? Math.min(...apiWins) : (qsApi.length ? Math.min(...qsApi) : null);
    const fmt = (bn) => (bn.pct != null && Number.isFinite(Number(bn.pct)) ? `${Math.round(Number(bn.pct))}%${bn.is7d ? " (7d)" : ""}` : "--");
    const fmtA = (v) => (v != null && Number.isFinite(Number(v)) ? `${Math.round(Number(v))}%` : "--");
    const nums = [gBn.pct, pBn.pct, apiCap ? 0 : apiPct].filter((v) => v != null && Number.isFinite(Number(v))).map(Number);
    const minPct = nums.length ? Math.min(...nums) : 100;
    const tone = apiCap || minPct < 20 ? "fault" : (minPct < 25 ? "warn" : "");
    return { text: `G ${fmt(gBn)} \u00b7 P ${fmt(pBn)} \u00b7 API ${apiCap ? "0% Cap Reached" : fmtA(apiPct)}`, tone };
  }
  const clearElChildren = (el) => { if (!el) return; if (typeof el.replaceChildren === "function") el.replaceChildren(); else while (el.firstChild) el.removeChild(el.firstChild); };
  function setRepoSvgContent(targetEl, provider, size) {
    if (!targetEl || typeof document === "undefined") return;
    clearElChildren(targetEl);
    if (typeof document.createElementNS !== "function") return;
    const ns = "http://www.w3.org/2000/svg", prov = String(provider || "").trim().toLowerCase(), px = String(Number(size) || 16);
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", px); svg.setAttribute("height", px);
    svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("aria-hidden", "true"); svg.setAttribute("focusable", "false");
    const path = document.createElementNS(ns, "path");
    if (prov === "github") {
      svg.setAttribute("fill", "currentColor");
      path.setAttribute("d", "M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8");
    } else if (prov === "gitlab") {
      svg.setAttribute("fill", "currentColor");
      path.setAttribute("d", "M15.42 9.18L13.15 2.18a.39.39 0 0 0-.74 0L10.78 7.2H5.22L3.59 2.18a.39.39 0 0 0-.74 0L.58 9.18a.78.78 0 0 0 .28.87L8 15.25l7.14-5.2a.78.78 0 0 0 .28-.87Z");
    } else {
      svg.setAttribute("fill", "none");
      path.setAttribute("d", "M4.5 2.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 1 0 0-3M4.5 5.5v5m0 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 1 0 0-3m7-7.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 1 0 0-3m0 3c0 2.8-2.2 4-7 4");
      path.setAttribute("stroke", "currentColor"); path.setAttribute("stroke-width", "1.5"); path.setAttribute("stroke-linecap", "round"); path.setAttribute("stroke-linejoin", "round");
    }
    svg.appendChild(path); targetEl.appendChild(svg);
  }
  function resolveScopedRepo(proj, pid) {
    const hidden = { show: false, url: "", provider: "", label: "" };
    if (!pid || !proj) return hidden;
    let provider = String(proj.repo_provider || "").trim().toLowerCase();
    let label = String(proj.repo_label || "").trim(), url = sanitizeRepoUrl(proj.repo_url);
    if (getSt().demoMode) {
      const redactor = V9.DemoAdapter?.redactDemoRepo;
      if (typeof redactor === "function") {
        const r = redactor({ project_id: pid, project_name: proj.project_name, slug: proj.slug, repo_provider: provider, repo_label: label, repo_url: url });
        if (r == null || r === true || (typeof r === "object" && (r.redacted === true || r.public === false || r.is_public === false))) return hidden;
        if (r && typeof r === "object") { provider = String(r.repo_provider || "").trim().toLowerCase(); label = String(r.repo_label || "").trim(); url = sanitizeRepoUrl(r.repo_url); }
      } else {
        if (!url || typeof URL !== "function") return hidden;
        try {
          const u = new URL(url), cleanDemoUrl = "https://" + u.host.toLowerCase() + u.pathname.toLowerCase().replace(/\/+$/, "").replace(/\.git$/, "");
          if ((u.protocol !== "https:" && u.protocol !== "http:") || u.host.toLowerCase() !== "github.com" || !ALLOWED_FALLBACK_DEMO_URLS.has(cleanDemoUrl)) return hidden;
        } catch (_e) { return hidden; }
      }
    }
    if (!url) return hidden;
    const lowUrl = url.toLowerCase();
    if (!provider) provider = lowUrl.includes("gitlab") ? "gitlab" : (lowUrl.includes("github") ? "github" : "");
    else if (provider.includes("gitlab")) provider = "gitlab";
    else if (provider.includes("github")) provider = "github";
    if (!label) label = provider === "gitlab" ? "GitLab" : (provider === "github" ? "GitHub" : "Repo");
    return { show: true, url, provider, label };
  }
  function syncPickerRepoBadge(pickerBtn, pickerTxt, scoped, repo) {
    if (!pickerBtn || typeof document === "undefined") return;
    let badge = getEl("v9ProjectPickerRepoBadge") || pickerBtn.querySelector?.(".v9-proj-picker-repo") || null;
    if (!scoped || !repo?.show) {
      if (badge) { badge.classList?.add?.("hidden"); badge.removeAttribute?.("data-provider"); clearElChildren(badge); }
      pickerBtn.removeAttribute?.("data-provider");
      return;
    }
    if (!badge && typeof document.createElement === "function") {
      badge = document.createElement("span");
      badge.id = "v9ProjectPickerRepoBadge"; badge.className = "v9-proj-picker-repo"; badge.setAttribute("aria-hidden", "true");
      if (typeof pickerBtn.insertBefore === "function" && pickerTxt && pickerTxt.parentElement === pickerBtn) pickerBtn.insertBefore(badge, pickerBtn.querySelector?.(".v9-caret-down") || null);
      else if (typeof pickerBtn.appendChild === "function") pickerBtn.appendChild(badge);
    }
    if (!badge) return;
    const prov = repo.provider === "gitlab" ? "gitlab" : (repo.provider === "github" ? "github" : "repo");
    badge.classList?.remove?.("hidden"); badge.setAttribute?.("data-provider", prov);
    pickerBtn.setAttribute?.("data-provider", prov);
    setRepoSvgContent(badge, repo.provider, 12);
  }
  function syncRow1(projects, activeProj, pid, scoped, st, repo) {
    const pickerBtn = getEl("v9ProjectPickerBtn"), pickerDot = getEl("v9ProjectPickerDot");
    const pickerTxt = getEl("v9ProjectPickerText"), clearBtn = getEl("v9ClearProjectBtn");
    if (!st?.demoMode) cacheProjNames(st?.bundle?.project_scope ? [...(Array.isArray(projects) ? projects : []), st.bundle.project_scope] : projects);
    const projName = scoped ? resolveScopeDisplayName(pid, activeProj, st) : "";
    if (pickerBtn) { pickerBtn.setAttribute("aria-pressed", String(scoped)); pickerBtn.setAttribute("data-scoped", String(scoped)); pickerBtn.setAttribute("data-projects-count", String(projects.length)); }
    if (pickerDot) { pickerDot.classList?.toggle?.("hidden", !scoped); if (scoped) pickerDot.style.background = typeof V9.getProjectPoolColor === "function" ? V9.getProjectPoolColor(activeProj || { project_id: pid }) : "var(--v9-pool-gemini, #2563EB)"; }
    if (pickerTxt) pickerTxt.textContent = scoped ? (projName || "Project") : `All Projects (${projects.length})`;
    syncPickerRepoBadge(pickerBtn, pickerTxt, scoped, repo);
    clearBtn?.classList?.toggle?.("hidden", !scoped);
    const unlocked = Boolean(st.passphrase || st.sessionUnlocked || st.demoMode || st.bundle || st.bootDoc);
    if (typeof V9.PoolPopover?.syncPill === "function") V9.PoolPopover.syncPill(st.bundle, st.bootDoc, { unlocked });
    else {
      const poolMeta = resolvePoolSummary(st.bundle, st.bootDoc), poolBtn = getEl("v9PoolJumpBtn");
      if (poolBtn) {
        poolBtn.classList?.toggle?.("hidden", !unlocked); poolBtn.setAttribute?.("title", "Jump to 5h & 7d Quota Pacers");
        if (poolMeta) { poolBtn.textContent = poolMeta.text; if (poolMeta.tone) poolBtn.setAttribute("data-tone", poolMeta.tone); else poolBtn.removeAttribute?.("data-tone"); }
      }
    }
  }
  const keepQuietSansEl = (el) => { if (!el) return; el.classList?.remove?.("mono", "v9-mono", "v9-mono-num"); if (el.style) el.style.fontVariantNumeric = "tabular-nums"; };
  const setBadgeEl = (id, val) => { const el = getEl(id); if (!el) return; const n = Math.max(0, Number(val || 0)); el.textContent = String(n); el.setAttribute("data-count", String(n)); el.classList?.toggle?.("hidden", n <= 0); keepQuietSansEl(el); };
  function updateGitBadgeCount(n, pidOpt) {
    const pid = pidOpt !== undefined ? String(pidOpt || "").trim() : String(getSt().soloProject || "").trim();
    if (n == null) {
      if (pidOpt === undefined) liveGitBadgesByPid.clear(); else liveGitBadgesByPid.delete(pid);
      if (pidOpt === undefined || String(getSt().soloProject || "").trim() === pid) ["v9BadgeGit", "v9BnavBadgeGit"].forEach((id) => setBadgeEl(id, 0));
      return 0;
    }
    const count = Math.max(0, Number(n || 0)); liveGitBadgesByPid.set(pid, count);
    if (pidOpt === undefined || String(getSt().soloProject || "").trim() === pid) ["v9BadgeGit", "v9BnavBadgeGit"].forEach((id) => setBadgeEl(id, count));
    return count;
  }
  function syncRow2AndMobileTabs(view, _scoped, counts) {
    const allTabs = typeof document !== "undefined" && typeof document.querySelectorAll === "function" ? Array.from(document.querySelectorAll("[data-cockpit-tab]")) : [];
    allTabs.forEach((tab) => {
      const rawTab = String(tab.getAttribute("data-cockpit-tab") || "").trim().toLowerCase(), active = rawTab === view;
      tab.classList?.remove?.("hidden"); tab.removeAttribute?.("aria-hidden");
      if ("disabled" in tab) tab.disabled = false;
      tab.setAttribute("aria-selected", String(active)); tab.setAttribute("tabindex", active ? "0" : "-1"); tab.classList?.toggle?.("is-active", active);
    });
    ["v9TabAnalytics", "v9TabBilling", "v9TabGit"].forEach((tabId) => { const tab = getEl(tabId); keepQuietSansEl(tab); keepQuietSansEl(tab?.querySelector?.(".v9-tab-badge")); });
    [["v9BadgeHandoffs", counts.handoffs], ["v9BnavBadgeHandoffs", counts.handoffs], ["v9BadgeRelays", counts.relays], ["v9BnavBadgeRelays", counts.relays], ["v9BadgeDocs", counts.docs], ["v9BnavBadgeDocs", counts.docs], ["v9BadgeGit", counts.git], ["v9BnavBadgeGit", counts.git]].forEach(([id, v]) => setBadgeEl(id, v));
  }
  const formatContextPillLabel = (scoped, activeProj, pid) => (!scoped ? "All Projects \u00b7 30d Active" : `${resolveScopeDisplayName(pid, activeProj, getSt()) || "Project"} \u00b7 30d Active`);
  function syncRow2RightSlot(view, scoped, activeProj, pid, repo) {
    const showPeriod = view === "analytics" || view === "billing", showMetric = view === "analytics", showCtx = !scoped && view === "docs";
    getEl("v9Row2Right")?.setAttribute?.("data-view", view);
    getEl("v9PeriodControlGroup")?.classList?.toggle?.("hidden", !showPeriod);
    const metricGrp = getEl("v9MetricGroup");
    if (metricGrp) { metricGrp.classList?.toggle?.("hidden", !showMetric); metricGrp.setAttribute?.("aria-hidden", String(!showMetric)); }
    ["v9PeriodPickerBtn", "v9PeriodTriggerLabel"].forEach((id) => keepQuietSansEl(getEl(id)));
    const ctxEl = getEl("v9Row2ContextPill");
    if (ctxEl) { ctxEl.classList?.toggle?.("hidden", !showCtx); if (showCtx) { const label = formatContextPillLabel(scoped, activeProj, pid); ctxEl.textContent = label; ctxEl.setAttribute?.("title", label); } }
    getEl("v9OpenUploadBtn")?.classList?.toggle?.("hidden", !scoped);
    const repoLink = getEl("v9Row2RepoLink");
    if (repoLink) {
      repoLink.classList?.toggle?.("hidden", !repo?.show);
      if (repo?.show) {
        const prov = repo.provider === "gitlab" ? "gitlab" : (repo.provider === "github" ? "github" : "");
        const repoTitle = prov === "gitlab" ? "Open GitLab repository" : (prov === "github" ? "Open GitHub repository" : "Open repository");
        repoLink.setAttribute("href", repo.url); repoLink.setAttribute("target", "_blank"); repoLink.setAttribute("rel", "noopener noreferrer");
        if (prov) repoLink.setAttribute("data-provider", prov); else repoLink.removeAttribute?.("data-provider");
        repoLink.setAttribute("aria-label", repoTitle); repoLink.setAttribute("title", repoTitle);
        setRepoSvgContent(repoLink, prov, 16);
      } else { clearElChildren(repoLink); ["href", "data-provider", "title", "aria-label"].forEach((a) => repoLink.removeAttribute?.(a)); }
    }
  }
  const isAnalyticBillingPair = (a, b) => (a === "analytics" || a === "billing") && (b === "analytics" || b === "billing");
  const isTopViewHash = (h, allowEmpty) => { const k = String(h || "").trim().toLowerCase().replace(/^#/, ""); return k ? VALID_VIEWS.has(k) : Boolean(allowEmpty); };
  const resetTopScroll = (defer) => {
    if (typeof root.scrollTo === "function" && Number(root.scrollY || 0) > 0) root.scrollTo(0, 0);
    if (defer && typeof root.requestAnimationFrame === "function") root.requestAnimationFrame(() => { if (isTopViewHash(root.location?.hash, false) && Number(root.scrollY || 0) > 0) root.scrollTo?.(0, 0); });
  };
  function syncChrome(opts) {
    const st = getSt(), prevView = st.cockpitView, pid = String(st.soloProject || "").trim(), scoped = Boolean(pid);
    const rawView = opts?.view ?? st.cockpitView ?? (st.surfaceView === "workspace" ? (st.wsSubView === "notes" ? "relays" : "docs") : st.surfaceView);
    const view = normalizeCockpitView(rawView, scoped);
    st.cockpitView = view;
    const isMobile = typeof root.innerWidth === "number" ? root.innerWidth <= 679 : false;
    if (typeof document !== "undefined" && document.documentElement?.setAttribute) document.documentElement.setAttribute("data-effective-nav", isMobile ? "n4" : "r2");
    const collapseRow2 = isMobile && (view === "handoffs" || view === "relays" || view === "git");
    const row2Bar = getEl("v9Row2Bar");
    if (row2Bar) {
      row2Bar.classList?.toggle?.("is-mobile-hidden", collapseRow2);
      if (collapseRow2) { row2Bar.setAttribute?.("hidden", ""); row2Bar.setAttribute?.("aria-hidden", "true"); }
      else { row2Bar.removeAttribute?.("hidden"); row2Bar.removeAttribute?.("aria-hidden"); }
      if ("hidden" in row2Bar && Object.getOwnPropertyDescriptor(row2Bar, "hidden")?.writable) row2Bar.hidden = collapseRow2;
    }
    const projects = resolveFallbackProjects(st.bundle, st.wsTree, st.notesData);
    const activeProj = scoped ? findScopedProject(projects, pid, st.bundle) : null;
    const effPid = activeProj?.project_id || pid;
    const ps = st.bundle?.project_scope;
    const repoProj = (activeProj && (activeProj.repo_url || activeProj.repo_provider)) ? activeProj : (ps && matchesProjKey(ps, effPid) ? ps : activeProj);
    const repo = scoped ? resolveScopedRepo(repoProj, effPid) : { show: false, url: "", provider: "", label: "" };
    const counts = computeBadgeCounts(st.bundle, st.wsTree, st.notesData, effPid);
    const liveVal = liveGitBadgesByPid.has(pid) ? liveGitBadgesByPid.get(pid) : (effPid ? liveGitBadgesByPid.get(effPid) : undefined);
    if (liveVal !== undefined) counts.git = liveVal;
    syncRow1(projects, activeProj, effPid, scoped, st, repo);
    syncRow2AndMobileTabs(view, scoped, counts);
    syncRow2RightSlot(view, scoped, activeProj, effPid, repo);
    if (getEl("v9ProjectsDialog")?.open && !opts?.skipModalRefresh) V9.ProjectsModal?.renderProjectRows?.();
    const keepPairScroll = Boolean(prevView) && isAnalyticBillingPair(prevView, view);
    if (prevView !== view && !opts?.preserveScroll && !keepPairScroll && isTopViewHash(root.location?.hash, true)) resetTopScroll(false);
    return { view, scoped, counts, project_id: effPid };
  }
  const surfaceForView = (v) => (v === "billing" ? "billing" : ((v === "docs" || v === "relays") ? "workspace" : "analytics"));
  const setScopeFields = (st, pid) => { st.soloProject = pid; st.selectedProjectId = pid; st.soloModel = ""; st.soloSubagent = ""; };
  function selectView(view, opts) {
    const st = getSt(), prevView = st.cockpitView, next = normalizeCockpitView(view, Boolean(String(st.soloProject || "").trim()));
    const preserve = opts?.preserveScroll ?? isAnalyticBillingPair(prevView, next);
    st.cockpitView = next; st.surfaceView = surfaceForView(next);
    if (next === "docs" || next === "relays") st.wsSubView = next === "relays" ? "notes" : "docs";
    syncChrome({ view: next, preserveScroll: preserve });
    if (!opts?.skipUrlSync) V9.syncUrlState?.(); lastHashView = next;
    if (typeof activeActions.onSelectView === "function") activeActions.onSelectView(next, opts);
    else if (typeof activeActions.switchView === "function") activeActions.switchView(next, opts);
    else if (typeof activeActions.switchSurface === "function") activeActions.switchSurface(next, opts);
    if (!preserve && isTopViewHash(root.location?.hash, true)) resetTopScroll(false);
    return next;
  }
  function selectProjectScope(pid, opts) {
    const st = getSt(), prevPid = String(st.soloProject || "").trim(), nextPid = String(pid || "").trim();
    setScopeFields(st, nextPid);
    if (nextPid !== prevPid) V9.Workspace?.clearHomeInspect?.();
    const curView = normalizeCockpitView(opts?.view ?? st.cockpitView ?? st.surfaceView, Boolean(nextPid));
    st.cockpitView = curView; st.surfaceView = surfaceForView(curView);
    syncChrome({ view: curView });
    if (!opts?.skipUrlSync) V9.syncUrlState?.();
    if (typeof activeActions.onSelectProject === "function") activeActions.onSelectProject(nextPid, curView, opts);
    else if (typeof activeActions.onProjectScopeChange === "function") activeActions.onProjectScopeChange(nextPid, curView, opts);
    else if (curView === "analytics" && typeof activeActions.openProjectAnalytics === "function") activeActions.openProjectAnalytics(nextPid);
    else if (typeof activeActions.reloadStats === "function") activeActions.reloadStats();
    else if (curView === "analytics" && typeof V9.openProjectAnalytics === "function") V9.openProjectAnalytics(nextPid);
    return nextPid;
  }
  function jumpToQuotaPacers() {
    const st = getSt(), next = selectView("analytics", { preserveScroll: true });
    V9.LiveQuota?.expandScopedPacer?.();
    const lqCard = getEl("v9LiveQuotaCard");
    if (lqCard) lqCard.classList?.remove?.("hidden");
    getEl("v9ScopedPacerToggleBtn")?.setAttribute?.("aria-expanded", "true");
    if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") root.dispatchEvent(new CustomEvent("v9-expand-quota-pacers", { detail: { projectId: st.soloProject || "" } }));
    const targetEl = (lqCard && !lqCard.classList?.contains?.("hidden") ? lqCard : null) || getEl("v9ScopedPacerBar") || lqCard;
    targetEl?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    if (typeof activeActions.onJumpToQuotaPacers === "function") activeActions.onJumpToQuotaPacers();
    return next;
  }
  function openLaunchCard() {
    if (typeof V9.QuotaCards?.openLaunchCardPopover === "function") { V9.QuotaCards.openLaunchCardPopover(); return; }
    const dlg = getEl("v9LaunchCardDialog");
    if (dlg) { if (typeof dlg.showModal === "function" && !dlg.open) dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } return; }
    V9.QuotaCards?.setIdePopoverOpen?.(true, false);
  }
  const bindOnce = (el, fn) => { if (!el || typeof el.addEventListener !== "function" || (boundEls && boundEls.has(el))) return; boundEls?.add(el); el.addEventListener("click", fn); };
  function bindEvents(actions) {
    if (actions && typeof actions === "object") activeActions = actions;
    bindOnce(getEl("v9BrandLink"), (ev) => { if (V9.state?.soloProject) { ev?.preventDefault?.(); selectProjectScope(""); } });
    bindOnce(getEl("v9ProjectPickerBtn"), () => V9.ProjectsModal?.open?.());
    bindOnce(getEl("v9ClearProjectBtn"), () => selectProjectScope(""));
    bindOnce(getEl("v9PoolJumpBtn"), (ev) => (typeof V9.PoolPopover?.togglePopover === "function" ? V9.PoolPopover.togglePopover(ev) : jumpToQuotaPacers()));
    V9.PoolPopover?.bindEvents?.();
    bindOnce(getEl("v9LaunchCardBtn"), () => openLaunchCard());
    bindOnce(getEl("v9OpenUploadBtn"), () => { if (!getEl("v9UploadDialog")?.open) V9.Workspace?.openUploadWithFiles?.([]); });
    [getEl("v9CockpitTabs"), getEl("v9MobileBottomNav")].filter(Boolean).forEach((host) => {
      V9.initTabsA11y?.(host, (tab) => selectView(tab?.getAttribute?.("data-cockpit-tab")));
      host.querySelectorAll?.("[data-cockpit-tab]")?.forEach((tab) => bindOnce(tab, () => selectView(tab.getAttribute("data-cockpit-tab"))));
    });
    if (!resizeBound && typeof root.addEventListener === "function") { resizeBound = true; root.addEventListener("resize", () => syncChrome({ reason: "resize" })); }
    if (!hashBound && typeof root.addEventListener === "function") {
      hashBound = true; lastHashView = normalizeCockpitView(root.location?.hash, Boolean(String(getSt().soloProject || "").trim()));
      root.addEventListener("hashchange", () => { const hv = normalizeCockpitView(root.location?.hash, Boolean(String(getSt().soloProject || "").trim())), keep = isAnalyticBillingPair(lastHashView, hv); lastHashView = hv; if (!keep && isTopViewHash(root.location?.hash, false)) resetTopScroll(true); });
    }
    if (isTopViewHash(root.location?.hash, false)) resetTopScroll(true);
  }
  V9.setGitDirtyCount = updateGitBadgeCount;
  V9.CockpitNav = {
    VALID_VIEWS, SYMMETRIC_VIEWS, syncChrome, selectProjectScope, selectView, jumpToQuotaPacers, jumpToHomePools: jumpToQuotaPacers,
    normalizeCockpitView, computeBadgeCounts, updateGitBadgeCount, setGitDirtyCount: updateGitBadgeCount, countHotPrimaryRepos, formatContextPillLabel, resolveScopeDisplayName, clearProjNameCache, bindEvents,
  };
})(typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {}));
