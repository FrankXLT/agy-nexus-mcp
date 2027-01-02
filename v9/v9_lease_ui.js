/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Concurrent Per-Chat Session Leases UI */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;

  const DEFAULT_META = {
    allowed_hours: [1, 2, 4, 8, 12], allowed_revisit_seconds: [900, 1800, 3600, 7200, 14400],
    allowed_approval_windows: [900, 1800, 3600], default_max_hours: 4, default_revisit_seconds: 3600, approval_window_seconds: 1800,
  };
  const LEASE_EDIT_HOURS = [2, 4, 8], LEASE_EDIT_IDLE = [[3600, "1h"], [7200, "2h"], [14400, "4h"]];
  const LEASE_EDIT_SCOPES = [["read_only", "Read-Only"], ["read_handoff", "Handoff"], ["read_write", "Write"]];
  const LEASE_APPROVAL_WINDOWS = [[900, "15m"], [1800, "30m"], [3600, "1h"]];

  let filterQuery = "", filterTier = "all", lastFilterState = null, lastRawLeases = null, lastRenderArgs = null, lastPendingItems = [];

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const getOverlayHelpers = () => root.V9?.OverlayHelpers || root.AgyV9?.OverlayHelpers || null;
  const appendAll = (parent, children) => { children.forEach((c) => { if (c) parent.appendChild(c); }); return parent; };

  function el(tag, className, text, attrs) {
    const node = document.createElement(tag);
    if (className) { node.className = className; if (String(className).split(/\s+/).includes("hidden")) node.classList?.add?.("hidden"); }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) Object.entries(attrs).forEach(([k, v]) => {
      if (v === undefined || v === null) return;
      if (k === "role" || k === "for" || k.startsWith("aria-") || k.startsWith("data-")) {
        node.setAttribute?.(k, String(v));
        if (k.startsWith("data-") && node.dataset) node.dataset[k.slice(5).replace(/-([a-z0-9])/g, (_, ch) => ch.toUpperCase())] = String(v);
      } else node[k] = v;
    });
    return node;
  }
  const mkBtn = (className, text, onClick, attrs) => { const b = el("button", className, text, Object.assign({ type: "button" }, attrs || {})); if (typeof onClick === "function") b.addEventListener?.("click", onClick); return b; };

  function formatDuration(seconds) {
    const raw = Number(seconds), s = Number.isFinite(raw) ? Math.max(0, Math.round(raw)) : 0, mins = Math.floor(s / 60);
    if (s < 60) return `${s}s`;
    if (mins < 60) return `${mins}m`;
    const hrs = Math.floor(mins / 60), rem = mins % 60;
    return rem ? `${hrs}h ${rem}m` : `${hrs}h`;
  }
  function formatApprovalCountdown(seconds) {
    const raw = Number(seconds), s = Number.isFinite(raw) ? Math.max(0, Math.round(raw)) : 0;
    if (s < 60) return `${s}s`;
    if (s < 3600) { const m = Math.floor(s / 60), rem = s % 60; return rem ? `${m}m ${rem}s` : `${m}m`; }
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return m ? `${h}h ${m}m` : `${h}h`;
  }
  function normalizeMeta(meta) {
    const src = meta && typeof meta === "object" ? meta : {};
    const hrs = Array.isArray(src.allowed_hours) ? src.allowed_hours.map(Number).filter((n) => Number.isFinite(n) && n > 0) : [];
    const revs = Array.isArray(src.allowed_revisit_seconds) ? src.allowed_revisit_seconds.map(Number).filter((n) => Number.isFinite(n) && n > 0) : [];
    const mh = Number(src.default_max_hours ?? src.max_duration_hours), rs = Number(src.default_revisit_seconds ?? src.revisit_seconds), aw = Number(src.approval_window_seconds ?? src.default_approval_window_seconds);
    return {
      allowed_hours: hrs.length ? hrs : DEFAULT_META.allowed_hours.slice(),
      allowed_revisit_seconds: revs.length ? revs : DEFAULT_META.allowed_revisit_seconds.slice(),
      default_max_hours: Number.isFinite(mh) && mh > 0 ? mh : DEFAULT_META.default_max_hours,
      default_revisit_seconds: Number.isFinite(rs) && rs > 0 ? rs : DEFAULT_META.default_revisit_seconds,
      approval_window_seconds: Number.isFinite(aw) && aw > 0 ? aw : DEFAULT_META.approval_window_seconds,
    };
  }
  const countLeaseSessions = (l) => (l?.session_count != null && Number.isFinite(Number(l.session_count)) ? Math.max(0, Math.round(Number(l.session_count))) : Array.isArray(l?.session_ids) ? l.session_ids.length : Array.isArray(l?.sessions) ? l.sessions.length : (l?.session_id ? 1 : 0));
  const scopeTierLabel = (scope, standing, isDisc) => (standing === true ? (isDisc ? "Standing Monitor" : "Standing Read-Only") : scope === "read_write" ? "Timed Write & Relay" : scope === "read_handoff" ? "Timed Handoff" : "Timed Read-Only");
  function resolveDeadlineMs(rawTs, remainingSec) {
    if (typeof rawTs === "number" && Number.isFinite(rawTs) && rawTs > 0) return rawTs > 1e12 ? rawTs : rawTs * 1000;
    if (typeof rawTs === "string" && rawTs.trim()) {
      const num = Number(rawTs); if (Number.isFinite(num) && num > 0) return num > 1e12 ? num : num * 1000;
      const parsed = Date.parse(rawTs); if (Number.isFinite(parsed)) return parsed;
    }
    const rem = Number(remainingSec); return Date.now() + (Number.isFinite(rem) ? Math.max(0, rem) : 0) * 1000;
  }
  function setCardBusy(cardEl, busy) {
    if (!cardEl) return;
    if (busy) { cardEl.setAttribute?.("data-pending", "1"); cardEl.setAttribute?.("aria-busy", "true"); }
    else { cardEl.removeAttribute?.("data-pending"); cardEl.removeAttribute?.("aria-busy"); }
    const btns = typeof cardEl.querySelectorAll === "function" ? Array.from(cardEl.querySelectorAll("button") || []) : [];
    btns.forEach((b) => {
      if (busy) { if (b.dataset) b.dataset.v9WasDisabled = b.disabled ? "1" : "0"; b.disabled = true; b.setAttribute?.("aria-disabled", "true"); }
      else if (b.dataset?.v9WasDisabled !== "1") { b.disabled = false; b.removeAttribute?.("aria-disabled"); }
    });
  }

  function buildLeaseSubEl(lease, isStanding, sessCount, lid, fmt, isDisc) {
    const mc = String(lease.match_code || "").trim(), handoffTxt = lease.handoff_id ? `Handoff ${lease.handoff_id}` : "";
    const tail = [mc ? `Match ${mc}` : "", `${sessCount} session(s)`, lid].filter(Boolean).join(" \u00b7 ");
    if (isStanding) return el("div", "v9-pk-sub", [isDisc ? "Standing Monitor \u00b7 Active until revoked" : "Until revoked", handoffTxt, tail].filter(Boolean).join(" \u00b7 "));
    const nowMs = Date.now(), maxDeadlineMs = Math.round(resolveDeadlineMs(lease.expires_at, lease.remaining_max_s));
    const idleDeadlineMs = Math.round(resolveDeadlineMs(lease.revisit_expires_at, lease.remaining_revisit_s));
    const remMax = Math.max(0, Math.round((maxDeadlineMs - nowMs) / 1000)), remIdle = Math.max(0, Math.round((idleDeadlineMs - nowMs) / 1000));
    const sub = el("div", "v9-pk-sub", null, { "data-lease-expires-ms": String(maxDeadlineMs), "data-lease-idle-ms": String(idleDeadlineMs) });
    return appendAll(sub, [
      el("span", null, "Max "), el("span", "v9-lease-countdown", fmt(remMax), { "data-lease-countdown": "max", "data-lease-expires-ms": String(maxDeadlineMs) }),
      el("span", null, " \u00b7 Idle "), el("span", "v9-lease-countdown", fmt(remIdle), { "data-lease-countdown": "idle", "data-lease-idle-ms": String(idleDeadlineMs) }),
      handoffTxt ? el("span", null, ` \u00b7 ${handoffTxt}`) : null, tail ? el("span", null, ` \u00b7 ${tail}`) : null,
    ]);
  }

  function mkPillBtn(text, pressed, disabled, onClick, extraAttrs) {
    const attrs = Object.assign({ "aria-pressed": pressed ? "true" : "false", disabled: Boolean(disabled) }, extraAttrs || {});
    if (disabled) attrs["aria-disabled"] = "true";
    const cls = `v9-approval-pill v9-lease-pill${pressed ? " is-active" : ""}`;
    return mkBtn(cls, text, () => { if (!disabled && !pressed) onClick?.(); }, attrs);
  }

  function buildLeaseControls(lease, lid, isStanding, isDisc, fmt, depsObj, triggerUpdate, onRevoke) {
    if (isDisc && isStanding) {
      return appendAll(el("div", "v9-pk-actions v9-lease-controls v9-lease-monitor-actions"), [appendAll(el("div", "v9-lease-ctrl-row v9-lease-ctrl-actions"), [
        el("span", "v9-lease-monitor-note", "All projects \u00b7 Read-only until revoked"), mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => onRevoke?.(lid), { "data-v9-revoke-lease": lid }),
      ])]);
    }
    const curScope = String(lease.scope || "read_only").trim() || "read_only", curDur = Number(lease.duration_hours || 0);
    const defaultMaxH = Number(depsObj.default_max_hours || DEFAULT_META.default_max_hours || 4);
    const defaultIdleS = Number(depsObj.default_revisit_seconds || DEFAULT_META.default_revisit_seconds || 3600);
    const rawIdle = Number(lease.revisit_seconds ?? lease.revisit_window_s), curIdle = Number.isFinite(rawIdle) && rawIdle > 0 ? rawIdle : 0;
    const curIdleOrDefault = curIdle > 0 ? curIdle : defaultIdleS, hasUpdate = typeof (depsObj.onUpdate || depsObj.updateLease) === "function";

    const maxGrp = el("div", "v9-lease-pill-group", null, { role: "group", "aria-label": "Lease max duration" });
    if (!isStanding && curDur > 0 && !LEASE_EDIT_HOURS.includes(curDur)) maxGrp.appendChild(el("span", "v9-pk-badge v9-lease-custom-dur", `${curDur}h`));
    LEASE_EDIT_HOURS.forEach((h) => {
      const pressed = !isStanding && curDur === h;
      const patch = isStanding ? { duration_hours: h, revisit_seconds: Math.min(h * 3600, curIdleOrDefault), standing: false, scope: "read_only" } : { duration_hours: h };
      maxGrp.appendChild(mkPillBtn(`${h}h`, pressed, !hasUpdate, () => triggerUpdate(patch), { "data-v9-lease-edit-hours": String(h) }));
    });
    const canStand = isStanding || curScope === "read_only";
    const standTitle = canStand ? (isStanding ? "Standing Read-Only active" : "Convert to Standing Read-Only") : "Switch scope to Read-Only before converting to Standing";
    maxGrp.appendChild(mkPillBtn("Standing", isStanding, !hasUpdate || !canStand, () => triggerUpdate({ standing: true, scope: "read_only" }), { "data-v9-lease-edit-standing": "true", title: standTitle }));

    const idleGrp = el("div", "v9-lease-pill-group", null, { role: "group", "aria-label": "Lease idle timer" });
    if (!isStanding && curIdle > 0 && !LEASE_EDIT_IDLE.some(([s]) => s === curIdle)) idleGrp.appendChild(el("span", "v9-pk-badge v9-lease-custom-idle", fmt(curIdle)));
    LEASE_EDIT_IDLE.forEach(([sec, lbl]) => {
      const pressed = !isStanding && curIdle === sec, exceedsMax = !isStanding && curDur > 0 && sec > curDur * 3600;
      idleGrp.appendChild(mkPillBtn(lbl, pressed, !hasUpdate || isStanding || exceedsMax, () => triggerUpdate({ revisit_seconds: sec }), {
        "data-v9-lease-edit-idle": String(sec),
        title: exceedsMax ? "Idle timer cannot exceed max duration" : (isStanding ? "Not used in Standing mode" : undefined),
      }));
    });

    const scopeGrp = el("div", "v9-lease-pill-group", null, { role: "group", "aria-label": "Lease scope" });
    LEASE_EDIT_SCOPES.forEach(([sc, lbl]) => {
      const pressed = curScope === sc, disDisc = isDisc && sc !== "read_only";
      const patch = isStanding ? { scope: sc, standing: false, duration_hours: Number(lease.duration_hours || defaultMaxH || 4), revisit_seconds: Number(lease.revisit_seconds || lease.revisit_window_s || 3600) } : { scope: sc };
      scopeGrp.appendChild(mkPillBtn(lbl, pressed, !hasUpdate || disDisc, () => triggerUpdate(patch), disDisc ? { "data-v9-lease-edit-scope": sc, title: "Mount a target project first before enabling write/handoff scope" } : { "data-v9-lease-edit-scope": sc }));
    });

    const row1 = appendAll(el("div", "v9-lease-ctrl-row"), [el("span", "v9-lease-ctrl-lbl", "Max"), maxGrp]);
    const row2 = appendAll(el("div", "v9-lease-ctrl-row"), [el("span", "v9-lease-ctrl-lbl", "Idle"), idleGrp]);
    const row3 = appendAll(el("div", "v9-lease-ctrl-row v9-lease-ctrl-actions"), [el("span", "v9-lease-ctrl-lbl", "Scope"), scopeGrp, mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => onRevoke?.(lid), { "data-v9-revoke-lease": lid })]);
    return appendAll(el("div", "v9-pk-actions v9-lease-controls"), [row1, row2, row3]);
  }

  function createLeaseCard(item, _esc, fmtSecs, deps) {
    const lease = item && typeof item === "object" ? item : {}, lid = String(lease.lease_id || ""), isStanding = lease.standing === true, tier = isStanding ? "standing" : "timed";
    const fmt = typeof fmtSecs === "function" ? fmtSecs : formatDuration, depsObj = typeof deps === "function" ? { onRevoke: deps } : (deps && typeof deps === "object" ? deps : {});
    const onRevoke = depsObj.onRevoke || depsObj.revokeLease, onUpdate = depsObj.onUpdate || depsObj.updateLease;
    const hasProjId = Boolean(String(lease.project_id || "").trim());
    const isDisc = Boolean((lease.discovery || lease.lease_mode === "discovery") && lease.mounted !== true && !hasProjId), isMonitor = Boolean(isDisc && isStanding);
    const projLabel = isDisc ? (isStanding ? "All Projects" : "Discovery (Unpinned)") : (lease.project_name || lease.project_id), titleTxt = lease.chat_label || projLabel || "Project";
    const matchCode = String(lease.match_code || "").trim(), sessCount = countLeaseSessions(lease), badges = el("div", "v9-pk-badges");
    badges.appendChild(el("span", "v9-pk-badge v9-lease-tier-badge", scopeTierLabel(lease.scope, isStanding, isDisc), isMonitor ? { "data-tier": tier, "data-lease-mode": "monitor" } : { "data-tier": tier }));
    if (projLabel) badges.appendChild(el("span", isDisc ? "v9-pk-badge v9-lease-scope-badge" : "v9-pk-badge", projLabel, isDisc ? { "data-lease-scope": isMonitor ? "all-projects" : "discovery" } : null));
    if (isStanding) badges.appendChild(el("span", "v9-pk-badge v9-lease-no-expiry", "No Expiry", { "data-lease-expiry": "none" }));
    const lo = lease.last_origin && typeof lease.last_origin === "object" ? lease.last_origin : null, cr = root.V9?.CidrRadar, loMask = typeof cr?.isMasked === "function" ? Boolean(cr.isMasked()) : cr?.isMasked !== false, loCidr = lo ? String((loMask ? lo.masked_cidr : lo.cidr) || lo.masked_cidr || lo.cidr || "").trim() : "", loCtry = lo ? String(lo.country || lo.country_code || "").trim() : "", loTxt = loCidr ? (loCtry ? `${loCtry} · ${loCidr}` : loCidr) : "";
    if (matchCode) badges.appendChild(el("span", "v9-pk-badge v9-lease-match-code", matchCode)); if (loTxt) badges.appendChild(el("span", "v9-pk-badge v9-lease-origin-badge", loTxt, { title: `Last origin: ${loTxt}`, "aria-label": `Last origin: ${loTxt}` }));
    const meta = appendAll(el("div", "v9-pk-meta"), [el("div", "v9-pk-title", titleTxt), buildLeaseSubEl(lease, isStanding, sessCount, lid, fmt, isDisc), badges]);
    const card = el("div", "v9-lease-item", null, { "data-lease-id": lid, "data-tier": tier, "data-lease-mode": isMonitor ? "monitor" : (isDisc ? "discovery" : "pinned") });
    const triggerUpdate = (patch) => {
      if (typeof onUpdate !== "function" || card.getAttribute?.("data-pending") === "1") return;
      setCardBusy(card, true);
      Promise.resolve(onUpdate(lid, patch, card)).catch(() => {}).finally(() => setCardBusy(card, false));
    };
    return appendAll(card, [meta, buildLeaseControls(lease, lid, isStanding, isDisc, fmt, depsObj, triggerUpdate, onRevoke)]);
  }

  function tickLeaseCountdowns(containerEl, fmtSecs) {
    const host = containerEl || getEl("v9LeasesList"); if (!host) return 0;
    const fmt = typeof fmtSecs === "function" ? fmtSecs : formatDuration, nowMs = Date.now();
    let nodes = [];
    try { if (typeof host.querySelectorAll === "function") { nodes = Array.from(host.querySelectorAll("[data-lease-countdown]") || []); if (!nodes.length) nodes = Array.from(host.querySelectorAll(".v9-lease-countdown") || []); } } catch (_e) {}
    if (!nodes.length) {
      const walk = (n) => Array.from(n?.children || []).forEach((c) => { if (c?.getAttribute?.("data-lease-countdown") != null || String(c?.className || "").includes("v9-lease-countdown")) nodes.push(c); walk(c); });
      walk(host);
    }
    let updated = 0;
    nodes.forEach((node) => {
      const kind = node.getAttribute?.("data-lease-countdown") || node.dataset?.leaseCountdown;
      const rawMs = kind === "idle" ? (node.getAttribute?.("data-lease-idle-ms") || node.dataset?.leaseIdleMs) : (node.getAttribute?.("data-lease-expires-ms") || node.dataset?.leaseExpiresMs);
      const targetMs = Number(rawMs); if (!Number.isFinite(targetMs) || targetMs <= 0) return;
      node.textContent = fmt(Math.max(0, Math.round((targetMs - nowMs) / 1000))); updated += 1;
    });
    return updated;
  }
  function normalizeProjects(projects) {
    const out = [], seen = new Set();
    (Array.isArray(projects) ? projects : []).forEach((p) => {
      if (!p || typeof p !== "object" || p.is_rollup) return;
      const pid = String(p.project_id || p.id || "").trim(), pname = String(p.project_name || p.name || pid).trim(), key = (pid || pname).toLowerCase();
      if (key && key !== "__other_projects__" && !seen.has(key)) { seen.add(key); out.push({ project_id: pid || pname, project_name: pname || pid }); }
    });
    return out;
  }
  function syncStandingProjectSelect(projects) {
    const sel = getEl("v9StandingLeaseProjectSelect"); if (!sel) return;
    const list = normalizeProjects(projects), prev = String(sel.value || ""); sel.textContent = "";
    if (!list.length) { sel.appendChild(el("option", null, "No workspace projects", { value: "" })); sel.disabled = true; sel.value = ""; return; }
    sel.disabled = false;
    list.forEach((p) => { const opt = el("option", null, p.project_name, { value: p.project_id }); if (p.project_id === prev) opt.selected = true; sel.appendChild(opt); });
    sel.value = list.some((p) => p.project_id === prev) ? prev : list[0].project_id;
  }
  function findNode(node, pred) {
    if (!node) return null;
    if (pred(node)) return node;
    for (const ch of Array.from(node.children || [])) { const hit = findNode(ch, pred); if (hit) return hit; }
    return null;
  }
  const findChildById = (node, id) => (node?.id === id ? node : node?.querySelector?.(`#${id}`) || findNode(node, (n) => n.id === id));
  const findFilterBar = (sub) => sub?.querySelector?.('[data-lease-filter-bar="1"]') || findNode(sub, (n) => n.getAttribute?.("data-lease-filter-bar") === "1");

  function extractActivePending(summary, approvalWindowSec, nowMs) {
    const sum = summary?.request_summary && typeof summary.request_summary === "object" ? summary.request_summary : (summary && typeof summary === "object" ? summary : {});
    const now = Number.isFinite(Number(nowMs)) ? Number(nowMs) : Date.now(), anchorMs = Number(sum.fetched_at_ms) > 0 ? Number(sum.fetched_at_ms) : now;
    const rawAw = Number(approvalWindowSec || sum.approval_window_seconds || 1800), awSec = Number.isFinite(rawAw) && rawAw > 0 ? Math.round(rawAw) : 1800;
    const rawPending = Array.isArray(sum.pending) ? sum.pending.filter(Boolean) : [], activeItems = [], staleExpired = [];
    rawPending.forEach((p) => {
      const hasExp = p.expires_at != null && ((typeof p.expires_at === "number" && Number.isFinite(p.expires_at) && p.expires_at > 0) || (typeof p.expires_at === "string" && p.expires_at.trim() !== "" && (Number(p.expires_at) > 0 || Number.isFinite(Date.parse(p.expires_at)))));
      const hasRem = p.remaining_s != null && Number.isFinite(Number(p.remaining_s));
      const expMs = hasExp ? Math.round(resolveDeadlineMs(p.expires_at, p.remaining_s)) : (hasRem && Number(p.remaining_s) > 0 ? Math.round(anchorMs + Number(p.remaining_s) * 1000) : 0);
      const rem = expMs > 0 ? Math.max(0, Math.round((expMs - now) / 1000)) : (hasRem ? Math.max(0, Math.round(Number(p.remaining_s))) : awSec);
      if ((hasExp || hasRem) && rem <= 0) staleExpired.push(p); else activeItems.push({ item: p, rem, expMs });
    });
    return { sum, awSec, rawPending, activeItems, staleExpired };
  }

  function resolvePendingItems(leasePayload, depsObj, optsObj) {
    const reqSum = optsObj.requestSummary || depsObj.requestSummary || leasePayload?.request_summary || null;
    if (Array.isArray(optsObj.pendingItems)) return optsObj.pendingItems.filter(Boolean);
    if (Array.isArray(depsObj.pendingItems)) return depsObj.pendingItems.filter(Boolean);
    if (reqSum) {
      const active = extractActivePending(reqSum, reqSum.approval_window_seconds).activeItems.map((e) => e.item);
      lastPendingItems = active;
      return active;
    }
    return Array.isArray(leasePayload?.pending) ? leasePayload.pending.filter(Boolean) : lastPendingItems;
  }

  function rerenderLeasesFromFilter(nextState) {
    lastFilterState = nextState || null;
    filterQuery = String(nextState?.query ?? "");
    filterTier = String(nextState?.tier ?? nextState?.filter ?? "all").toLowerCase() || "all";
    if (lastRenderArgs) renderLeaseSection(lastRawLeases, lastRenderArgs.esc, lastRenderArgs.fmtSecs, lastRenderArgs.deps, lastRenderArgs.opts);
  }

  function renderLeaseSection(leases, esc, fmtSecs, deps, opts) {
    lastRawLeases = leases;
    lastRenderArgs = { esc, fmtSecs, deps, opts };
    const leasePayload = leases && !Array.isArray(leases) && typeof leases === "object" ? leases : null;
    const rawList = Array.isArray(leases) ? leases : (leasePayload?.leases || leasePayload?.items || []);
    const depsObj = typeof deps === "function" ? { onRevoke: deps } : (deps && typeof deps === "object" ? deps : {}), optsObj = opts && typeof opts === "object" ? opts : {};
    const sub = getEl("v9LeaseSubsection");
    if (sub?._v9Handlers && typeof depsObj.onGrantStanding === "function") sub._v9Handlers.onGrantStanding = depsObj.onGrantStanding;
    if (depsObj.projects || optsObj.projects) syncStandingProjectSelect(depsObj.projects || optsObj.projects);
    const list = rawList.filter((l) => l && !l.revoked), standing = list.filter((l) => l.standing === true), timed = list.filter((l) => l.standing !== true);
    const rawStCnt = optsObj.standingCount ?? optsObj.standing_count ?? depsObj.standingCount ?? depsObj.standing_count ?? leasePayload?.standing_count;
    const rawTmCnt = optsObj.timedCount ?? optsObj.timed_count ?? depsObj.timedCount ?? depsObj.timed_count ?? leasePayload?.timed_count;
    const standingCount = rawStCnt != null && Number.isFinite(Number(rawStCnt)) ? Math.max(0, Math.round(Number(rawStCnt))) : standing.length;
    const timedCount = rawTmCnt != null && Number.isFinite(Number(rawTmCnt)) ? Math.max(0, Math.round(Number(rawTmCnt))) : timed.length;
    const summaryEl = optsObj.summaryEl || getEl("v9LeaseTierSummary");
    if (summaryEl) summaryEl.textContent = `${standingCount} standing \u00b7 ${timedCount} timed`;
    const host = optsObj.host || getEl("v9LeasesList");
    if (!host) return;
    host.textContent = "";
    const oh = getOverlayHelpers(), hasFilter = Boolean(sub && findFilterBar(sub) && typeof oh?.filterLeases === "function");
    const pendingItems = resolvePendingItems(leasePayload, depsObj, optsObj);
    let shownStanding = standing, shownTimed = timed, filteredPending = null;
    if (hasFilter) {
      const filterCtrl = typeof oh.ensureLeaseFilterBar === "function" ? oh.ensureLeaseFilterBar(sub, rerenderLeasesFromFilter) : null;
      const st = filterCtrl?.getState?.() || lastFilterState || { query: filterQuery, tier: filterTier };
      filterQuery = String(st.query ?? filterQuery ?? "");
      filterTier = String(st.tier ?? st.filter ?? filterTier ?? "all").toLowerCase() || "all";
      filterCtrl?.setCounts?.({ all: list.length, standing: standing.length, timed: timed.length, pending: pendingItems.length });
      const filtered = oh.filterLeases(list, filterQuery, filterTier, pendingItems);
      if (filterTier === "pending") { filteredPending = filtered; shownStanding = []; shownTimed = []; }
      else { shownStanding = filtered.filter((l) => l.standing === true); shownTimed = filtered.filter((l) => l.standing !== true); }
    }
    const reqStatusEl = getEl("v9LeaseRequestStatus");
    if (reqStatusEl) {
      if (hasFilter && filterTier === "pending" && pendingItems.length > 0) { reqStatusEl.classList?.remove?.("hidden"); reqStatusEl.classList?.add?.("is-highlighted"); }
      else reqStatusEl.classList?.remove?.("is-highlighted");
    }
    if (hasFilter && filterTier === "pending") {
      if (filteredPending?.length) {
        const grp = el("div", "v9-pk-list v9-lease-tier-group", null, { "data-tier": "pending" });
        grp.appendChild(el("div", "v9-pk-sub v9-lease-tier-hdr", "Pending Match Code Approvals"));
        filteredPending.forEach((p) => {
          const lbl = String(p.project_name || p.caller_project || p.chat_label || p.request_id || "Pending Request").trim(), mc = String(p.match_code || "").trim();
          const subTxt = [mc ? `Match ${mc}` : "", p.remaining_s != null ? `Expires in ${formatApprovalCountdown(p.remaining_s)}` : "", "Approve via Match Code above"].filter(Boolean).join(" \u00b7 ");
          grp.appendChild(appendAll(el("div", "v9-lease-item", null, { "data-tier": "pending" }), [appendAll(el("div", "v9-pk-meta"), [el("div", "v9-pk-title", lbl), el("div", "v9-pk-sub", subTxt)]), el("span", "v9-pk-badge", mc || "Pending")]));
        });
        host.appendChild(grp);
      } else host.appendChild(el("p", "v9-pk-empty", (list.length > 0 || pendingItems.length > 0) ? "No leases match the current search or filter." : "No pending approval requests."));
      return;
    }
    if (!shownStanding.length && !shownTimed.length) {
      host.appendChild(el("p", "v9-pk-empty", list.length > 0 ? "No leases match the current search or filter." : "No active scoped leases. Grant a standing read-only or time-bounded scoped session token when issuing a cloud or mobile handoff."));
      return;
    }
    const appendTierGroup = (tier, heading, items) => {
      if (!items.length) return;
      const grp = el("div", "v9-pk-list v9-lease-tier-group", null, { "data-tier": tier });
      grp.appendChild(el("div", "v9-pk-sub v9-lease-tier-hdr", heading));
      items.forEach((item) => grp.appendChild(createLeaseCard(item, esc, fmtSecs, depsObj)));
      host.appendChild(grp);
    };
    appendTierGroup("standing", "Standing Read-Only", shownStanding);
    appendTierGroup("timed", "Timed Write & Handoff", shownTimed);
  }

  const renderLeaseList = (leases, handlers) => renderLeaseSection(leases, null, formatDuration, handlers);

  function syncDefaultPills(rowEl, attr, val) {
    if (!rowEl) return;
    const strVal = String(val);
    (function walk(node) {
      Array.from(node?.children || []).forEach((ch) => {
        const av = ch.getAttribute?.(attr);
        if (av !== null && av !== undefined) {
          const on = String(av) === strVal;
          ch.setAttribute?.("aria-pressed", on ? "true" : "false"); ch.classList?.toggle?.("is-active", on);
        }
        walk(ch);
      });
    })(rowEl);
  }

  function buildDefaultPillRow(title, sub, attr, optsList, selEl, curVal, onPick) {
    const grp = el("div", "v9-approval-pills", null, { role: "group", "aria-label": title });
    optsList.forEach(([val, lbl]) => {
      const sv = String(val), on = sv === String(curVal);
      grp.appendChild(mkBtn(`v9-approval-pill${on ? " is-active" : ""}`, lbl, () => {
        if (selEl?.disabled) return;
        if (selEl) selEl.value = sv;
        syncDefaultPills(grp, attr, sv); onPick?.();
      }, { [attr]: sv, "aria-pressed": on ? "true" : "false" }));
    });
    return appendAll(el("div", "v9-lease-default-pill-row"), [appendAll(el("div", "v9-toggle-meta"), [el("span", "v9-toggle-title", title), el("span", "v9-toggle-sub", sub)]), grp]);
  }
  const SELECT_PILL_ATTRS = { v9LeaseDefaultMaxSelect: "data-v9-default-max", v9LeaseDefaultRevisitSelect: "data-v9-default-revisit", v9LeaseApprovalWindowSelect: "data-v9-approval-window" };
  function populateSelect(idOrEl, values, fmt, currentVal) {
    const sel = typeof idOrEl === "string" ? getEl(idOrEl) : idOrEl; if (!sel) return;
    sel.textContent = "";
    const list = Array.isArray(values) ? values : [], strVal = String(currentVal);
    list.forEach((val) => { const o = el("option", null, typeof fmt === "function" ? fmt(val) : String(val), { value: String(val) }); if (String(val) === strVal) o.selected = true; sel.appendChild(o); });
    const resolved = list.some((val) => String(val) === strVal) ? strVal : String(list[0] ?? ""); sel.value = resolved;
    const attr = SELECT_PILL_ATTRS[sel.id]; if (attr) syncDefaultPills(getEl("v9LeaseDefaultsRow") || sel.parentNode, attr, resolved);
  }
  function syncDefaultControls(meta, scopeEl) {
    const m = normalizeMeta(meta), pick = (id) => getEl(id) || (scopeEl ? findChildById(scopeEl, id) : null);
    populateSelect(pick("v9LeaseDefaultMaxSelect"), m.allowed_hours, (h) => `${h}h`, m.default_max_hours);
    populateSelect(pick("v9LeaseDefaultRevisitSelect"), m.allowed_revisit_seconds, formatDuration, m.default_revisit_seconds);
    populateSelect(pick("v9LeaseApprovalWindowSelect"), LEASE_APPROVAL_WINDOWS.map(([v]) => v), formatApprovalCountdown, m.approval_window_seconds);
  }
  function renderDefaultsRow(meta, handlers, refs) {
    const isOpts = meta && typeof meta === "object" && (meta.row || meta.meta || meta.defaults || meta.saveDefaults || meta.saveApprovalWindow);
    const exRow = isOpts ? (meta.row || getEl("v9LeaseDefaultsRow")) : null;
    if (exRow && (exRow.querySelector?.("[data-v9-approval-window]") || findNode(exRow, (n) => n.getAttribute?.("data-v9-approval-window") != null))) return exRow;
    const m = normalizeMeta(isOpts ? (meta.meta || meta.defaults || meta) : meta);
    const h = handlers || (isOpts ? { saveDefaults: meta.saveDefaults, saveApprovalWindow: meta.saveApprovalWindow } : {}), r = refs || (isOpts ? meta.refs : null) || {};
    const mkHid = (id, lbl, onChg) => { const s = el("select", "v9-select hidden", null, { id, "aria-label": lbl, "aria-hidden": "true", tabIndex: -1 }); s.addEventListener?.("change", () => onChg?.(s.value)); return s; };
    const maxSel = r.maxSel || getEl("v9LeaseDefaultMaxSelect") || mkHid("v9LeaseDefaultMaxSelect", "Default Max Lease", () => h.saveDefaults?.());
    const revSel = r.revSel || getEl("v9LeaseDefaultRevisitSelect") || mkHid("v9LeaseDefaultRevisitSelect", "Default Idle Revisit", () => h.saveDefaults?.());
    const awSel = r.awSel || getEl("v9LeaseApprovalWindowSelect") || mkHid("v9LeaseApprovalWindowSelect", "Pending Approval Window", (v) => h.saveApprovalWindow?.(v));
    if (exRow) exRow.textContent = "";
    const row = appendAll(exRow || el("div", "v9-lease-defaults-row", null, { id: "v9LeaseDefaultsRow" }), [
      buildDefaultPillRow("Default Max Lease", "Cap for timed approval requests", "data-v9-default-max", LEASE_EDIT_HOURS.map((x) => [x, `${x}h`]), maxSel, m.default_max_hours, () => h.saveDefaults?.()),
      buildDefaultPillRow("Default Idle Revisit", "Idle timeout before re-prompting", "data-v9-default-revisit", LEASE_EDIT_IDLE, revSel, m.default_revisit_seconds, () => h.saveDefaults?.()),
      buildDefaultPillRow("Pending Approval Window", "Remote Match Code expiry", "data-v9-approval-window", LEASE_APPROVAL_WINDOWS, awSel, m.approval_window_seconds || 1800, () => h.saveApprovalWindow?.(awSel?.value)),
      maxSel, revSel, awSel, el("span", "v9-inline-saved hidden", "", { id: "v9LeaseDefaultsStatus", role: "status", "aria-live": "polite" }),
    ]);
    if (!maxSel.children?.length) populateSelect(maxSel, m.allowed_hours, (x) => `${x}h`, m.default_max_hours);
    if (!revSel.children?.length) populateSelect(revSel, m.allowed_revisit_seconds, formatDuration, m.default_revisit_seconds);
    if (!awSel.children?.length) populateSelect(awSel, LEASE_APPROVAL_WINDOWS.map(([v]) => v), formatApprovalCountdown, m.approval_window_seconds || 1800);
    return row;
  }

  function renderRequestStatusSummary(containerEl, summary, approvalWindowSec, nowMs) {
    let statusEl = containerEl ? findChildById(containerEl, "v9LeaseRequestStatus") : getEl("v9LeaseRequestStatus");
    if (!statusEl && containerEl) { statusEl = el("div", "v9-lease-req-status", "", { id: "v9LeaseRequestStatus", role: "status", "aria-live": "polite" }); containerEl.appendChild(statusEl); }
    if (!statusEl) return null;
    const { sum, awSec, rawPending, activeItems, staleExpired } = extractActivePending(summary, approvalWindowSec, nowMs);
    lastPendingItems = activeItems.map((e) => e.item);
    const rawExpired = Array.isArray(sum.expired) ? sum.expired.filter(Boolean) : [];
    const activeCount = activeItems.length || (!rawPending.length && Number(sum.active_count) > 0 ? Math.round(Number(sum.active_count)) : 0);
    const latestExpired = sum.latest_expired || rawExpired[0] || staleExpired[0] || null;
    const reqTag = (p) => [String(p.match_code || "").trim(), String(p.project_name || p.caller_project || p.chat_label || p.project_id || "").trim()].filter(Boolean).join(" \u00b7 ");
    let state = "empty", msg = `No active or recently expired approval requests. New codes expire in ${formatApprovalCountdown(awSec)}.`;
    statusEl.className = "v9-lease-req-status"; statusEl.setAttribute?.("role", "status"); statusEl.setAttribute?.("aria-live", "polite");
    statusEl.textContent = "";
    if (activeCount > 0) {
      state = "active";
      if (activeCount === 1) {
        const cur = activeItems[0] || { item: {}, rem: awSec, expMs: 0 }, tag = reqTag(cur.item), cdTxt = formatApprovalCountdown(cur.rem), pre = `1 active pending request${tag ? ` (${tag})` : ""} \u2014 expires in `;
        msg = `${pre}${cdTxt}.`;
        appendAll(statusEl, [el("span", null, pre), el("span", "v9-lease-countdown", cdTxt, cur.expMs > 0 ? { "data-req-expires-ms": String(cur.expMs) } : null), el("span", null, ".")]);
      } else {
        const minEntry = activeItems.reduce((b, x) => (!b || x.rem < b.rem ? x : b), null), cdTxt = formatApprovalCountdown(minEntry ? minEntry.rem : awSec), pre = `${activeCount} active pending requests \u2014 next expires in `;
        msg = `${pre}${cdTxt}.`;
        appendAll(statusEl, [el("span", null, pre), el("span", "v9-lease-countdown", cdTxt, minEntry?.expMs > 0 ? { "data-req-expires-ms": String(minEntry.expMs) } : null), el("span", null, ".")]);
        activeItems.forEach(({ item: p, rem, expMs }) => {
          const lbl = String(p.project_name || p.caller_project || p.chat_label || p.request_id || "Request").trim(), mc = String(p.match_code || "").trim();
          statusEl.appendChild(appendAll(el("div", "v9-lease-req-item"), [el("span", "v9-pk-sub", `${mc ? `${lbl} (${mc})` : lbl} `), el("span", "v9-lease-countdown", formatApprovalCountdown(rem), expMs > 0 ? { "data-req-expires-ms": String(expMs) } : null)]));
        });
      }
      if (!statusEl.nodeType) statusEl.textContent = msg;
    } else if (latestExpired || Number(sum.expired_count || 0) > 0) {
      state = "expired";
      const code = String(latestExpired?.match_code || "").trim(), expAw = Number(latestExpired?.approval_window_seconds || awSec), expDur = formatApprovalCountdown(Number.isFinite(expAw) && expAw > 0 ? expAw : awSec);
      statusEl.textContent = code ? `Last request (${code}) expired after ${expDur} \u2014 ask the chat to request a fresh code.` : `Last request expired after ${expDur} \u2014 ask the chat to request a fresh code.`;
    } else statusEl.textContent = msg;
    statusEl.setAttribute?.("data-request-state", state); if (statusEl.dataset) statusEl.dataset.requestState = state;
    const sub = getEl("v9LeaseSubsection"), oh = getOverlayHelpers();
    if (lastRenderArgs && sub && findFilterBar(sub) && typeof oh?.ensureLeaseFilterBar === "function") {
      const fc = oh.ensureLeaseFilterBar(sub, rerenderLeasesFromFilter);
      const rawArr = Array.isArray(lastRawLeases) ? lastRawLeases : (lastRawLeases?.leases || lastRawLeases?.items || []);
      const nonRev = rawArr.filter((l) => l && !l.revoked), stCnt = nonRev.filter((l) => l.standing === true).length;
      fc?.setCounts?.({ all: nonRev.length, standing: stCnt, timed: nonRev.length - stCnt, pending: lastPendingItems.length });
      if (filterTier === "pending") {
        const baseDeps = typeof lastRenderArgs.deps === "function" ? { onRevoke: lastRenderArgs.deps } : (lastRenderArgs.deps || {});
        const nextDeps = Object.assign({}, baseDeps, { requestSummary: sum, pendingItems: lastPendingItems.slice() });
        const nextOpts = Object.assign({}, lastRenderArgs.opts || {}, { requestSummary: sum, pendingItems: lastPendingItems.slice() });
        renderLeaseSection(lastRawLeases, lastRenderArgs.esc, lastRenderArgs.fmtSecs, nextDeps, nextOpts);
      }
    }
    return statusEl;
  }

  function mountFilterBarAbove(leaseSub, filterCtrl, anchorEl) {
    const bar = filterCtrl?.bar;
    if (!leaseSub || !bar || !anchorEl) return;
    if (bar.parentNode === leaseSub && bar.nextSibling === anchorEl) return;
    if (bar.parentNode === leaseSub && typeof leaseSub.removeChild === "function") { try { leaseSub.removeChild(bar); } catch (_e) {} }
    if (typeof leaseSub.insertBefore === "function") leaseSub.insertBefore(bar, anchorEl);
    else if (bar.parentNode !== leaseSub) leaseSub.appendChild?.(bar);
  }

  function ensureLeaseSubsection(opts) {
    const { saveDefaults, saveApprovalWindow, lockAllLeases, onGrantStanding, projects, mount, leasesMount, timeoutsMount, meta, requestSummary } = opts || {};
    const targetLeasesMount = leasesMount || mount, oh = getOverlayHelpers(), existing = getEl("v9LeaseSubsection");
    if (existing) {
      if (existing._v9Handlers) Object.assign(existing._v9Handlers, { saveDefaults, saveApprovalWindow, lockAllLeases, onGrantStanding });
      if (targetLeasesMount && existing.parentNode !== targetLeasesMount) targetLeasesMount.appendChild(existing);
      const defRow = getEl("v9LeaseDefaultsRow");
      if (timeoutsMount && defRow && defRow.parentNode !== timeoutsMount) timeoutsMount.appendChild(defRow);
      if (typeof oh?.ensureLeaseFilterBar === "function") mountFilterBarAbove(existing, oh.ensureLeaseFilterBar(existing, rerenderLeasesFromFilter), findChildById(existing, "v9LeasesStatus") || findChildById(existing, "v9LeasesList"));
      if (meta) syncDefaultControls(meta, timeoutsMount || existing);
      if (requestSummary) renderRequestStatusSummary(existing, requestSummary, normalizeMeta(meta).approval_window_seconds);
      if (projects) syncStandingProjectSelect(projects);
      return existing;
    }
    const handlers = { saveDefaults, saveApprovalWindow, lockAllLeases, onGrantStanding };
    const leaseSub = el("div", "v9-pk-subsection", null, { id: "v9LeaseSubsection" });
    leaseSub._v9Handlers = handlers;
    const leaseHdr = appendAll(el("div", "v9-pk-lease-hdr"), [el("h3", "v9-settings-label", "Session Leases"), mkBtn("v9-nav-btn v9-btn-danger-outline", "Lock All Leases", () => handlers.lockAllLeases?.(), { id: "v9LockAllLeasesBtn" })]);
    const m = normalizeMeta(meta), defaultsRow = renderDefaultsRow(m, handlers);
    const reqStatus = el("div", "v9-lease-req-status", "", { id: "v9LeaseRequestStatus", role: "status", "aria-live": "polite" });
    renderRequestStatusSummary(reqStatus, requestSummary || null, m.approval_window_seconds || 1800);
    const activeHdr = appendAll(el("div", "v9-pk-lease-hdr", null, { id: "v9ActiveLeasesHdr" }), [el("h3", "v9-settings-label", "Active Leases"), el("span", "v9-pk-badge v9-lease-tier-summary", "0 standing \u00b7 0 timed", { id: "v9LeaseTierSummary" })]);
    const projSel = el("select", "v9-select", null, { id: "v9StandingLeaseProjectSelect", "aria-label": "Project for standing read-only lease" });
    const chatInp = el("input", "v9-input", null, { type: "text", id: "v9StandingLeaseChatInput", maxLength: 80, placeholder: "Optional chat label", "aria-label": "Optional chat label" });
    const grantBtn = mkBtn("v9-nav-btn v9-btn-primary", "+ Standing Read-Only", () => {
      const selOpt = projSel.options && projSel.selectedIndex >= 0 ? projSel.options[projSel.selectedIndex] : null;
      handlers.onGrantStanding?.({ standing: true, scope: "read_only", project_id: String(projSel.value || "").trim(), project_name: String(selOpt?.textContent || projSel.value || "").trim(), chat_label: String(chatInp.value || "").trim() });
    }, { id: "v9GrantStandingLeaseBtn" });
    const quickGrantRow = appendAll(el("div", "v9-pk-register-row v9-lease-quick-grant", null, { id: "v9LeaseQuickGrantRow" }), [projSel, chatInp, grantBtn]);
    const leaseStatus = el("div", "v9-pk-status hidden", "", { id: "v9LeasesStatus", role: "status", "aria-live": "polite" });
    const leasesList = el("div", "v9-pk-list", "", { id: "v9LeasesList" });
    appendAll(leaseSub, [leaseHdr, timeoutsMount ? null : defaultsRow, reqStatus, activeHdr, quickGrantRow, leaseStatus, leasesList]);
    if (timeoutsMount) timeoutsMount.appendChild(defaultsRow);
    mountFilterBarAbove(leaseSub, oh?.ensureLeaseFilterBar?.(leaseSub, rerenderLeasesFromFilter), leaseStatus);
    syncDefaultControls(m, timeoutsMount || leaseSub);
    syncStandingProjectSelect(projects);
    if (targetLeasesMount) targetLeasesMount.appendChild(leaseSub);
    return leaseSub;
  }

  function resetState() {
    filterQuery = ""; filterTier = "all"; lastFilterState = null; lastRawLeases = null; lastRenderArgs = null; lastPendingItems = [];
    const sub = getEl("v9LeaseSubsection"), oh = getOverlayHelpers();
    if (sub && findFilterBar(sub) && typeof oh?.ensureLeaseFilterBar === "function") oh.ensureLeaseFilterBar(sub, rerenderLeasesFromFilter)?.reset?.();
    getEl("v9LeaseRequestStatus")?.classList?.remove?.("is-highlighted");
    const summaryEl = getEl("v9LeaseTierSummary");
    if (summaryEl) summaryEl.textContent = "0 standing \u00b7 0 timed";
  }

  const api = {
    DEFAULT_META, LEASE_APPROVAL_WINDOWS, formatDuration, formatApprovalCountdown, createLeaseCard,
    tickLeaseCountdowns, renderLeaseSection, renderLeaseList, renderDefaultsRow, renderRequestStatusSummary,
    populateSelect, syncDefaultControls, syncStandingProjectSelect, ensureLeaseSubsection, resetState,
  };
  (root.AgyV9 = root.AgyV9 || root.V9 || {}).LeaseUI = root.AgyV9.LeaseUi = api;
  (root.V9 = root.V9 || root.AgyV9).LeaseUI = root.V9.LeaseUi = api;
})();
