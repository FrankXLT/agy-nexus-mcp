/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Concurrent Per-Chat Session Leases UI */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;

  const DEFAULT_META = {
    allowed_hours: [1, 2, 4, 8, 12],
    allowed_revisit_seconds: [900, 1800, 3600, 7200, 14400],
    default_max_hours: 4,
    default_revisit_seconds: 3600,
  };

  const LEASE_EDIT_HOURS = [2, 4, 8];
  const LEASE_EDIT_IDLE = [
    [3600, "1h"],
    [7200, "2h"],
    [14400, "4h"],
  ];
  const LEASE_EDIT_SCOPES = [
    ["read_only", "Read-Only"],
    ["read_handoff", "Handoff"],
    ["read_write", "Write"],
  ];

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);

  function appendAll(parent, children) {
    children.forEach((child) => {
      if (child) parent.appendChild(child);
    });
    return parent;
  }

  function el(tag, className, text, attrs) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
      if (String(className).split(/\s+/).includes("hidden")) node.classList?.add?.("hidden");
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) {
      Object.entries(attrs).forEach(([k, v]) => {
        if (v === undefined || v === null) return;
        if (k === "role" || k === "for" || k.startsWith("aria-") || k.startsWith("data-")) {
          node.setAttribute?.(k, String(v));
          if (k.startsWith("data-") && node.dataset) {
            const dk = k.slice(5).replace(/-([a-z0-9])/g, (_, ch) => ch.toUpperCase());
            node.dataset[dk] = String(v);
          }
        } else {
          node[k] = v;
        }
      });
    }
    return node;
  }

  function mkBtn(className, text, onClick, attrs) {
    const btn = el("button", className, text, Object.assign({ type: "button" }, attrs || {}));
    if (typeof onClick === "function") btn.addEventListener?.("click", onClick);
    return btn;
  }

  function formatDuration(seconds) {
    const raw = Number(seconds);
    const s = Number.isFinite(raw) ? Math.max(0, Math.round(raw)) : 0;
    if (s < 60) return `${s}s`;
    const mins = Math.floor(s / 60);
    if (mins < 60) return `${mins}m`;
    const hrs = Math.floor(mins / 60);
    const rem = mins % 60;
    return rem ? `${hrs}h ${rem}m` : `${hrs}h`;
  }

  function normalizeMeta(meta) {
    const src = meta && typeof meta === "object" ? meta : {};
    const hrs = Array.isArray(src.allowed_hours) ? src.allowed_hours.map(Number).filter((n) => Number.isFinite(n) && n > 0) : [];
    const revs = Array.isArray(src.allowed_revisit_seconds) ? src.allowed_revisit_seconds.map(Number).filter((n) => Number.isFinite(n) && n > 0) : [];
    const mh = Number(src.default_max_hours ?? src.max_duration_hours);
    const rs = Number(src.default_revisit_seconds ?? src.revisit_seconds);
    return {
      allowed_hours: hrs.length ? hrs : DEFAULT_META.allowed_hours.slice(),
      allowed_revisit_seconds: revs.length ? revs : DEFAULT_META.allowed_revisit_seconds.slice(),
      default_max_hours: Number.isFinite(mh) && mh > 0 ? mh : DEFAULT_META.default_max_hours,
      default_revisit_seconds: Number.isFinite(rs) && rs > 0 ? rs : DEFAULT_META.default_revisit_seconds,
    };
  }

  function countLeaseSessions(lease) {
    if (lease?.session_count != null && Number.isFinite(Number(lease.session_count))) {
      return Math.max(0, Math.round(Number(lease.session_count)));
    }
    if (Array.isArray(lease?.session_ids)) return lease.session_ids.length;
    if (Array.isArray(lease?.sessions)) return lease.sessions.length;
    return lease?.session_id ? 1 : 0;
  }

  function scopeTierLabel(scope, standing) {
    if (standing === true) return "Standing Read-Only";
    if (scope === "read_write") return "Timed Write & Relay";
    if (scope === "read_handoff") return "Timed Handoff";
    return "Timed Read-Only";
  }

  function resolveDeadlineMs(rawTs, remainingSec) {
    if (typeof rawTs === "number" && Number.isFinite(rawTs) && rawTs > 0) {
      return rawTs > 1e12 ? rawTs : rawTs * 1000;
    }
    if (typeof rawTs === "string" && rawTs.trim()) {
      const num = Number(rawTs);
      if (Number.isFinite(num) && num > 0) return num > 1e12 ? num : num * 1000;
      const parsed = Date.parse(rawTs);
      if (Number.isFinite(parsed)) return parsed;
    }
    const rem = Number(remainingSec);
    return Date.now() + (Number.isFinite(rem) ? Math.max(0, rem) : 0) * 1000;
  }

  function setCardBusy(cardEl, busy) {
    if (!cardEl) return;
    if (busy) {
      cardEl.setAttribute?.("data-pending", "1");
      cardEl.setAttribute?.("aria-busy", "true");
    } else {
      cardEl.removeAttribute?.("data-pending");
      cardEl.removeAttribute?.("aria-busy");
    }
    const btns = typeof cardEl.querySelectorAll === "function" ? Array.from(cardEl.querySelectorAll("button") || []) : [];
    btns.forEach((b) => {
      if (busy) {
        if (b.dataset) b.dataset.v9WasDisabled = b.disabled ? "1" : "0";
        b.disabled = true;
        b.setAttribute?.("aria-disabled", "true");
      } else if (b.dataset?.v9WasDisabled !== "1") {
        b.disabled = false;
        b.removeAttribute?.("aria-disabled");
      }
    });
  }

  function buildLeaseSubEl(lease, isStanding, sessCount, lid, fmt) {
    const mc = String(lease.match_code || "").trim();
    const handoffTxt = lease.handoff_id ? `Handoff ${lease.handoff_id}` : "";
    const tail = [mc ? `Match ${mc}` : "", `${sessCount} session(s)`, lid].filter(Boolean).join(" \u00b7 ");
    if (isStanding) {
      const parts = ["Active until revoked", handoffTxt, tail];
      return el("div", "v9-pk-sub", parts.filter(Boolean).join(" \u00b7 "));
    }
    const nowMs = Date.now();
    const maxDeadlineMs = Math.round(resolveDeadlineMs(lease.expires_at, lease.remaining_max_s));
    const idleDeadlineMs = Math.round(resolveDeadlineMs(lease.revisit_expires_at, lease.remaining_revisit_s));
    const remMax = Math.max(0, Math.round((maxDeadlineMs - nowMs) / 1000));
    const remIdle = Math.max(0, Math.round((idleDeadlineMs - nowMs) / 1000));
    const sub = el("div", "v9-pk-sub", null, {
      "data-lease-expires-ms": String(maxDeadlineMs),
      "data-lease-idle-ms": String(idleDeadlineMs),
    });
    return appendAll(sub, [
      el("span", null, "Max "),
      el("span", "v9-lease-countdown", fmt(remMax), { "data-lease-countdown": "max", "data-lease-expires-ms": String(maxDeadlineMs) }),
      el("span", null, " \u00b7 Idle "),
      el("span", "v9-lease-countdown", fmt(remIdle), { "data-lease-countdown": "idle", "data-lease-idle-ms": String(idleDeadlineMs) }),
      handoffTxt ? el("span", null, ` \u00b7 ${handoffTxt}`) : null,
      tail ? el("span", null, ` \u00b7 ${tail}`) : null,
    ]);
  }

  function mkPillBtn(text, pressed, disabled, onClick, extraAttrs) {
    const attrs = Object.assign({ "aria-pressed": pressed ? "true" : "false", disabled: Boolean(disabled) }, extraAttrs || {});
    if (disabled) attrs["aria-disabled"] = "true";
    const cls = `v9-approval-pill v9-lease-pill${pressed ? " is-active" : ""}`;
    return mkBtn(cls, text, () => { if (!disabled && !pressed) onClick?.(); }, attrs);
  }

  function buildLeaseControls(lease, lid, isStanding, isDisc, fmt, depsObj, triggerUpdate, onRevoke) {
    const curScope = String(lease.scope || "read_only").trim() || "read_only";
    const curDur = Number(lease.duration_hours || 0);
    const defaultMaxH = Number(depsObj.default_max_hours || DEFAULT_META.default_max_hours || 4);
    const defaultIdleS = Number(depsObj.default_revisit_seconds || DEFAULT_META.default_revisit_seconds || 3600);
    const rawIdle = Number(lease.revisit_seconds ?? lease.revisit_window_s);
    const curIdle = Number.isFinite(rawIdle) && rawIdle > 0 ? rawIdle : 0;
    const curIdleOrDefault = curIdle > 0 ? curIdle : defaultIdleS;
    const hasUpdate = typeof (depsObj.onUpdate || depsObj.updateLease) === "function";

    const maxGrp = el("div", "v9-lease-pill-group", null, { role: "group", "aria-label": "Lease max duration" });
    if (!isStanding && curDur > 0 && !LEASE_EDIT_HOURS.includes(curDur)) {
      maxGrp.appendChild(el("span", "v9-pk-badge v9-lease-custom-dur", `${curDur}h`));
    }
    LEASE_EDIT_HOURS.forEach((h) => {
      const pressed = !isStanding && curDur === h;
      const patch = isStanding
        ? { duration_hours: h, revisit_seconds: Math.min(h * 3600, curIdleOrDefault), standing: false, scope: "read_only" }
        : { duration_hours: h };
      maxGrp.appendChild(mkPillBtn(`${h}h`, pressed, !hasUpdate, () => triggerUpdate(patch), { "data-v9-lease-edit-hours": String(h) }));
    });
    const canStand = isStanding || curScope === "read_only";
    const standTitle = canStand ? (isStanding ? "Standing Read-Only active" : "Convert to Standing Read-Only") : "Switch scope to Read-Only before converting to Standing";
    maxGrp.appendChild(mkPillBtn("Standing", isStanding, !hasUpdate || !canStand, () => triggerUpdate({ standing: true, scope: "read_only" }), {
      "data-v9-lease-edit-standing": "true",
      title: standTitle,
    }));

    const idleGrp = el("div", "v9-lease-pill-group", null, { role: "group", "aria-label": "Lease idle timer" });
    if (!isStanding && curIdle > 0 && !LEASE_EDIT_IDLE.some(([s]) => s === curIdle)) {
      idleGrp.appendChild(el("span", "v9-pk-badge v9-lease-custom-idle", fmt(curIdle)));
    }
    LEASE_EDIT_IDLE.forEach(([sec, lbl]) => {
      const pressed = !isStanding && curIdle === sec;
      const exceedsMax = !isStanding && curDur > 0 && sec > curDur * 3600;
      idleGrp.appendChild(mkPillBtn(lbl, pressed, !hasUpdate || isStanding || exceedsMax, () => triggerUpdate({ revisit_seconds: sec }), {
        "data-v9-lease-edit-idle": String(sec),
        title: exceedsMax ? "Idle timer cannot exceed max duration" : (isStanding ? "Not used in Standing mode" : undefined),
      }));
    });

    const scopeGrp = el("div", "v9-lease-pill-group", null, { role: "group", "aria-label": "Lease scope" });
    LEASE_EDIT_SCOPES.forEach(([sc, lbl]) => {
      const pressed = curScope === sc, disDisc = isDisc && sc !== "read_only";
      const patch = isStanding
        ? { scope: sc, standing: false, duration_hours: Number(lease.duration_hours || defaultMaxH || 4), revisit_seconds: Number(lease.revisit_seconds || lease.revisit_window_s || 3600) }
        : { scope: sc };
      scopeGrp.appendChild(mkPillBtn(lbl, pressed, !hasUpdate || disDisc, () => triggerUpdate(patch), disDisc ? { "data-v9-lease-edit-scope": sc, title: "Mount a target project first before enabling write/handoff scope" } : { "data-v9-lease-edit-scope": sc }));
    });

    const row1 = appendAll(el("div", "v9-lease-ctrl-row"), [el("span", "v9-lease-ctrl-lbl", "Max"), maxGrp]);
    const row2 = appendAll(el("div", "v9-lease-ctrl-row"), [el("span", "v9-lease-ctrl-lbl", "Idle"), idleGrp]);
    const row3 = appendAll(el("div", "v9-lease-ctrl-row v9-lease-ctrl-actions"), [
      el("span", "v9-lease-ctrl-lbl", "Scope"),
      scopeGrp,
      mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => onRevoke?.(lid), { "data-v9-revoke-lease": lid }),
    ]);
    return appendAll(el("div", "v9-pk-actions v9-lease-controls"), [row1, row2, row3]);
  }

  function createLeaseCard(item, _esc, fmtSecs, deps) {
    const lease = item && typeof item === "object" ? item : {};
    const lid = String(lease.lease_id || "");
    const isStanding = lease.standing === true;
    const tier = isStanding ? "standing" : "timed";
    const fmt = typeof fmtSecs === "function" ? fmtSecs : formatDuration;
    const depsObj = typeof deps === "function" ? { onRevoke: deps } : (deps && typeof deps === "object" ? deps : {});
    const onRevoke = depsObj.onRevoke || depsObj.revokeLease;
    const onUpdate = depsObj.onUpdate || depsObj.updateLease;
    const isDisc = Boolean(lease.discovery && (lease.mounted === false || lease.lease_mode === "discovery") && !String(lease.project_id || "").trim());
    const projLabel = isDisc ? "Discovery (Unpinned)" : (lease.project_name || lease.project_id);
    const titleTxt = lease.chat_label || projLabel || "Project";
    const matchCode = String(lease.match_code || "").trim();
    const sessCount = countLeaseSessions(lease);

    const badges = el("div", "v9-pk-badges");
    badges.appendChild(el("span", "v9-pk-badge v9-lease-tier-badge", scopeTierLabel(lease.scope, isStanding), { "data-tier": tier }));
    if (projLabel) badges.appendChild(el("span", "v9-pk-badge", projLabel));
    if (matchCode) badges.appendChild(el("span", "v9-pk-badge v9-lease-match-code", matchCode));
    const meta = appendAll(el("div", "v9-pk-meta"), [
      el("div", "v9-pk-title", titleTxt),
      buildLeaseSubEl(lease, isStanding, sessCount, lid, fmt),
      badges,
    ]);
    const card = el("div", "v9-lease-item", null, { "data-lease-id": lid, "data-tier": tier });
    const triggerUpdate = (patch) => {
      if (typeof onUpdate !== "function" || card.getAttribute?.("data-pending") === "1") return;
      setCardBusy(card, true);
      Promise.resolve(onUpdate(lid, patch, card)).catch(() => {}).finally(() => setCardBusy(card, false));
    };
    const controls = buildLeaseControls(lease, lid, isStanding, isDisc, fmt, depsObj, triggerUpdate, onRevoke);
    return appendAll(card, [meta, controls]);
  }

  function tickLeaseCountdowns(containerEl, fmtSecs) {
    const host = containerEl || getEl("v9LeasesList");
    if (!host) return 0;
    const fmt = typeof fmtSecs === "function" ? fmtSecs : formatDuration;
    const nowMs = Date.now();
    let nodes = [];
    try {
      if (typeof host.querySelectorAll === "function") {
        nodes = Array.from(host.querySelectorAll("[data-lease-countdown]") || []);
        if (!nodes.length) nodes = Array.from(host.querySelectorAll(".v9-lease-countdown") || []);
      }
    } catch (_e) {}
    if (!nodes.length) {
      const walk = (n) => (n?.children || []).forEach((c) => {
        if (c?.getAttribute?.("data-lease-countdown") != null || String(c?.className || "").includes("v9-lease-countdown")) nodes.push(c);
        walk(c);
      });
      walk(host);
    }
    let updated = 0;
    nodes.forEach((node) => {
      const kind = node.getAttribute?.("data-lease-countdown") || node.dataset?.leaseCountdown;
      const rawMs = kind === "idle"
        ? (node.getAttribute?.("data-lease-idle-ms") || node.dataset?.leaseIdleMs)
        : (node.getAttribute?.("data-lease-expires-ms") || node.dataset?.leaseExpiresMs);
      const targetMs = Number(rawMs);
      if (!Number.isFinite(targetMs) || targetMs <= 0) return;
      node.textContent = fmt(Math.max(0, Math.round((targetMs - nowMs) / 1000)));
      updated += 1;
    });
    return updated;
  }

  function normalizeProjects(projects) {
    const out = [], seen = new Set();
    (Array.isArray(projects) ? projects : []).forEach((p) => {
      if (!p || typeof p !== "object" || p.is_rollup) return;
      const pid = String(p.project_id || p.id || "").trim();
      const pname = String(p.project_name || p.name || pid).trim();
      const key = (pid || pname).toLowerCase();
      if (!key || key === "__other_projects__" || seen.has(key)) return;
      seen.add(key);
      out.push({ project_id: pid || pname, project_name: pname || pid });
    });
    return out;
  }

  function syncStandingProjectSelect(projects) {
    const sel = getEl("v9StandingLeaseProjectSelect");
    if (!sel) return;
    const list = normalizeProjects(projects);
    const prev = String(sel.value || "");
    sel.textContent = "";
    if (!list.length) {
      sel.appendChild(el("option", null, "No workspace projects", { value: "" }));
      sel.disabled = true;
      sel.value = "";
      return;
    }
    sel.disabled = false;
    list.forEach((p) => {
      const opt = el("option", null, p.project_name, { value: p.project_id });
      if (p.project_id === prev) opt.selected = true;
      sel.appendChild(opt);
    });
    sel.value = list.some((p) => p.project_id === prev) ? prev : list[0].project_id;
  }

  function renderLeaseSection(leases, esc, fmtSecs, deps, opts) {
    const leasePayload = leases && !Array.isArray(leases) && typeof leases === "object" ? leases : null;
    const rawList = Array.isArray(leases) ? leases : (leasePayload?.leases || leasePayload?.items || []);
    const depsObj = typeof deps === "function" ? { onRevoke: deps } : (deps && typeof deps === "object" ? deps : {});
    const optsObj = opts && typeof opts === "object" ? opts : {};
    const sub = getEl("v9LeaseSubsection");
    if (sub?._v9Handlers && typeof depsObj.onGrantStanding === "function") {
      sub._v9Handlers.onGrantStanding = depsObj.onGrantStanding;
    }
    if (depsObj.projects || optsObj.projects) syncStandingProjectSelect(depsObj.projects || optsObj.projects);
    const list = rawList.filter((l) => l && !l.revoked);
    const standing = list.filter((l) => l.standing === true);
    const timed = list.filter((l) => l.standing !== true);
    const rawStCnt = optsObj.standingCount ?? optsObj.standing_count ?? depsObj.standingCount ?? depsObj.standing_count ?? leasePayload?.standing_count;
    const rawTmCnt = optsObj.timedCount ?? optsObj.timed_count ?? depsObj.timedCount ?? depsObj.timed_count ?? leasePayload?.timed_count;
    const standingCount = rawStCnt != null && Number.isFinite(Number(rawStCnt)) ? Math.max(0, Math.round(Number(rawStCnt))) : standing.length;
    const timedCount = rawTmCnt != null && Number.isFinite(Number(rawTmCnt)) ? Math.max(0, Math.round(Number(rawTmCnt))) : timed.length;
    const summaryEl = optsObj.summaryEl || getEl("v9LeaseTierSummary");
    if (summaryEl) summaryEl.textContent = `${standingCount} standing \u00b7 ${timedCount} timed`;
    const host = optsObj.host || getEl("v9LeasesList");
    if (!host) return;
    host.textContent = "";
    if (!list.length) {
      host.appendChild(el("p", "v9-pk-empty", "No active scoped leases. Grant a standing read-only or time-bounded scoped session token when issuing a cloud or mobile handoff."));
      return;
    }
    const appendTierGroup = (tier, heading, items) => {
      if (!items.length) return;
      const grp = el("div", "v9-pk-list v9-lease-tier-group", null, { "data-tier": tier });
      grp.appendChild(el("div", "v9-pk-sub v9-lease-tier-hdr", heading));
      items.forEach((item) => grp.appendChild(createLeaseCard(item, esc, fmtSecs, depsObj)));
      host.appendChild(grp);
    };
    appendTierGroup("standing", "Standing Read-Only", standing);
    appendTierGroup("timed", "Timed Write & Handoff", timed);
  }

  function renderLeaseList(leases, handlers) {
    return renderLeaseSection(leases, null, formatDuration, handlers);
  }

  function syncDefaultPills(rowEl, attr, val) {
    if (!rowEl) return;
    const strVal = String(val);
    (function walk(node) {
      Array.from(node?.children || []).forEach((ch) => {
        const av = ch.getAttribute?.(attr);
        if (av !== null && av !== undefined) {
          const on = String(av) === strVal;
          ch.setAttribute?.("aria-pressed", on ? "true" : "false");
          ch.classList?.toggle?.("is-active", on);
        }
        walk(ch);
      });
    })(rowEl);
  }

  function buildDefaultPillRow(title, sub, attr, optsList, selEl, curVal, onPick) {
    const meta = appendAll(el("div", "v9-toggle-meta"), [el("span", "v9-toggle-title", title), el("span", "v9-toggle-sub", sub)]);
    const grp = el("div", "v9-approval-pills", null, { role: "group", "aria-label": title });
    optsList.forEach(([val, lbl]) => {
      const sv = String(val), on = sv === String(curVal);
      grp.appendChild(mkBtn(`v9-approval-pill${on ? " is-active" : ""}`, lbl, () => {
        if (selEl?.disabled) return;
        if (selEl) selEl.value = sv;
        syncDefaultPills(grp, attr, sv);
        onPick?.();
      }, { [attr]: sv, "aria-pressed": on ? "true" : "false" }));
    });
    return appendAll(el("div", "v9-lease-default-pill-row"), [meta, grp]);
  }

  function populateSelect(idOrEl, values, fmt, currentVal) {
    const sel = typeof idOrEl === "string" ? getEl(idOrEl) : idOrEl;
    if (!sel) return;
    sel.textContent = "";
    const list = Array.isArray(values) ? values : [];
    const strVal = String(currentVal);
    list.forEach((val) => {
      const text = typeof fmt === "function" ? fmt(val) : String(val);
      const opt = el("option", null, text, { value: String(val) });
      if (String(val) === strVal) opt.selected = true;
      sel.appendChild(opt);
    });
    const resolved = list.some((val) => String(val) === strVal) ? strVal : String(list[0] ?? "");
    sel.value = resolved;
    const row = getEl("v9LeaseDefaultsRow") || sel.parentNode;
    if (sel.id === "v9LeaseDefaultMaxSelect") syncDefaultPills(row, "data-v9-default-max", resolved);
    else if (sel.id === "v9LeaseDefaultRevisitSelect") syncDefaultPills(row, "data-v9-default-revisit", resolved);
  }

  function syncDefaultControls(meta) {
    const m = normalizeMeta(meta);
    populateSelect("v9LeaseDefaultMaxSelect", m.allowed_hours, (h) => `${h}h`, m.default_max_hours);
    populateSelect("v9LeaseDefaultRevisitSelect", m.allowed_revisit_seconds, formatDuration, m.default_revisit_seconds);
  }

  function ensureLeaseSubsection(opts) {
    const { saveDefaults, lockAllLeases, onGrantStanding, projects, mount, meta } = opts || {};
    const existing = getEl("v9LeaseSubsection");
    if (existing) {
      if (existing._v9Handlers) Object.assign(existing._v9Handlers, { saveDefaults, lockAllLeases, onGrantStanding });
      if (mount && existing.parentNode !== mount) mount.appendChild(existing);
      if (meta) syncDefaultControls(meta);
      if (projects) syncStandingProjectSelect(projects);
      return existing;
    }
    const handlers = { saveDefaults, lockAllLeases, onGrantStanding };
    const leaseSub = el("div", "v9-pk-subsection", null, { id: "v9LeaseSubsection" });
    leaseSub._v9Handlers = handlers;
    const leaseHdr = appendAll(el("div", "v9-pk-lease-hdr"), [
      el("h3", "v9-settings-label", "Session Leases"),
      mkBtn("v9-nav-btn v9-btn-danger-outline", "Lock All Leases", () => handlers.lockAllLeases?.(), { id: "v9LockAllLeasesBtn" }),
    ]);
    const mkHiddenSel = (id, labelTxt) => {
      const sel = el("select", "v9-select hidden", null, { id, "aria-label": labelTxt, "aria-hidden": "true", tabIndex: -1 });
      sel.addEventListener?.("change", () => handlers.saveDefaults?.());
      return sel;
    };
    const m = normalizeMeta(meta);
    const maxSel = mkHiddenSel("v9LeaseDefaultMaxSelect", "Default Max Lease");
    const revSel = mkHiddenSel("v9LeaseDefaultRevisitSelect", "Default Idle Revisit");
    const defaultsRow = appendAll(el("div", "v9-lease-defaults-row", null, { id: "v9LeaseDefaultsRow" }), [
      buildDefaultPillRow("Default Max Lease", "Cap for timed approval requests", "data-v9-default-max", LEASE_EDIT_HOURS.map((h) => [h, `${h}h`]), maxSel, m.default_max_hours, () => handlers.saveDefaults?.()),
      buildDefaultPillRow("Default Idle Revisit", "Idle timeout before re-prompting", "data-v9-default-revisit", LEASE_EDIT_IDLE, revSel, m.default_revisit_seconds, () => handlers.saveDefaults?.()),
      maxSel, revSel, el("span", "v9-inline-saved hidden", "", { id: "v9LeaseDefaultsStatus", role: "status", "aria-live": "polite" }),
    ]);
    const activeHdr = appendAll(el("div", "v9-pk-lease-hdr", null, { id: "v9ActiveLeasesHdr" }), [
      el("h3", "v9-settings-label", "Active Leases"),
      el("span", "v9-pk-badge v9-lease-tier-summary", "0 standing \u00b7 0 timed", { id: "v9LeaseTierSummary" }),
    ]);
    const projSel = el("select", "v9-select", null, { id: "v9StandingLeaseProjectSelect", "aria-label": "Project for standing read-only lease" });
    const chatInp = el("input", "v9-input", null, { type: "text", id: "v9StandingLeaseChatInput", maxLength: 80, placeholder: "Optional chat label", "aria-label": "Optional chat label" });
    const grantBtn = mkBtn("v9-nav-btn v9-btn-primary", "+ Standing Read-Only", () => {
      const selOpt = projSel.options && projSel.selectedIndex >= 0 ? projSel.options[projSel.selectedIndex] : null;
      handlers.onGrantStanding?.({
        standing: true, scope: "read_only",
        project_id: String(projSel.value || "").trim(),
        project_name: String(selOpt?.textContent || projSel.value || "").trim(),
        chat_label: String(chatInp.value || "").trim(),
      });
    }, { id: "v9GrantStandingLeaseBtn" });
    const quickGrantRow = appendAll(el("div", "v9-pk-register-row v9-lease-quick-grant", null, { id: "v9LeaseQuickGrantRow" }), [projSel, chatInp, grantBtn]);
    const leaseStatus = el("div", "v9-pk-status hidden", "", { id: "v9LeasesStatus", role: "status", "aria-live": "polite" });
    appendAll(leaseSub, [leaseHdr, defaultsRow, activeHdr, quickGrantRow, leaseStatus, el("div", "v9-pk-list", "", { id: "v9LeasesList" })]);
    populateSelect(maxSel, m.allowed_hours, (h) => `${h}h`, m.default_max_hours);
    populateSelect(revSel, m.allowed_revisit_seconds, formatDuration, m.default_revisit_seconds);
    syncStandingProjectSelect(projects);
    if (mount) mount.appendChild(leaseSub);
    return leaseSub;
  }

  const api = {
    DEFAULT_META, formatDuration, createLeaseCard, tickLeaseCountdowns, renderLeaseSection,
    renderLeaseList, populateSelect, syncDefaultControls, syncStandingProjectSelect, ensureLeaseSubsection,
  };
  (root.AgyV9 = root.AgyV9 || root.V9 || {}).LeaseUI = api;
  root.V9 = root.V9 || root.AgyV9;
  root.V9.LeaseUI = api;
})();
