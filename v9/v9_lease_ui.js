/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Concurrent Per-Chat Session Leases UI */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;

  const DEFAULT_META = {
    allowed_hours: [1, 4, 8, 12],
    allowed_revisit_seconds: [900, 1800, 3600, 7200],
    default_max_hours: 4,
    default_revisit_seconds: 3600,
  };

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);

  function appendAll(parent, children) {
    children.forEach((child) => {
      if (child) parent.appendChild(child);
    });
    return parent;
  }

  function el(tag, className, text, attrs) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) {
      Object.entries(attrs).forEach(([k, v]) => {
        if (k === "role" || k === "for" || k.startsWith("aria-")) node.setAttribute?.(k, v);
        else node[k] = v;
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

  function renderLeaseList(leases, handlers) {
    const host = getEl("v9LeasesList");
    if (!host) return;
    host.textContent = "";
    const list = (Array.isArray(leases) ? leases : []).filter((l) => l && !l.revoked);
    if (!list.length) {
      host.appendChild(el("p", "v9-pk-empty", "No active scoped leases. Grant a time-bounded scoped session token when issuing a cloud or mobile handoff."));
      return;
    }
    const onRevoke = typeof handlers === "function" ? handlers : handlers?.revokeLease;
    list.forEach((lease) => {
      const lid = String(lease.lease_id || "");
      const row = el("div", "v9-lease-item");
      if (lid && row.dataset) row.dataset.leaseId = lid;
      const meta = el("div", "v9-pk-meta");
      const titleTxt = lease.chat_label || lease.project_name || lease.project_id || "Project";
      const sessCount = countLeaseSessions(lease);
      const subTxt = [
        lid,
        lease.token_prefix,
        `${sessCount} session(s)`,
        `${formatDuration(lease.remaining_revisit_s)} idle`,
        `${formatDuration(lease.remaining_max_s)} max`,
      ].filter(Boolean).join(" \u00b7 ");
      const badges = el("div", "v9-pk-badges");
      const projLabel = lease.project_name || lease.project_id;
      if (projLabel) badges.appendChild(el("span", "v9-pk-badge", projLabel));
      badges.appendChild(el("span", "v9-pk-badge", lease.scope === "read_handoff" ? "Read + Handoff" : "Read-Only"));
      appendAll(meta, [el("div", "v9-pk-title", titleTxt), el("div", "v9-pk-sub", subTxt), badges]);
      const actions = el("div", "v9-pk-actions");
      appendAll(actions, [
        el("span", "v9-pk-badge", `${lease.duration_hours || 4}h`),
        mkBtn("v9-nav-btn v9-btn-danger-outline", "Revoke", () => onRevoke?.(lid)),
      ]);
      appendAll(row, [meta, actions]);
      host.appendChild(row);
    });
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
    sel.value = list.some((val) => String(val) === strVal) ? strVal : String(list[0] ?? "");
  }

  function syncDefaultControls(meta) {
    const m = normalizeMeta(meta);
    populateSelect("v9LeaseDefaultMaxSelect", m.allowed_hours, (h) => `${h}h`, m.default_max_hours);
    populateSelect("v9LeaseDefaultRevisitSelect", m.allowed_revisit_seconds, formatDuration, m.default_revisit_seconds);
  }

  function ensureLeaseSubsection(opts) {
    const { saveDefaults, lockAllLeases, mount, meta } = opts || {};
    const existing = getEl("v9LeaseSubsection");
    if (existing) {
      if (existing._v9Handlers) Object.assign(existing._v9Handlers, { saveDefaults, lockAllLeases });
      if (mount && existing.parentNode !== mount) mount.appendChild(existing);
      if (meta) syncDefaultControls(meta);
      return existing;
    }
    const handlers = { saveDefaults, lockAllLeases };
    const leaseSub = el("div", "v9-pk-subsection", null, { id: "v9LeaseSubsection" });
    leaseSub._v9Handlers = handlers;
    const leaseHdr = el("div", "v9-pk-lease-hdr");
    const defaultsRow = el("div", "v9-lease-defaults-row", null, { id: "v9LeaseDefaultsRow" });
    const mkSelField = (id, labelTxt) => {
      const lbl = el("label", "v9-settings-budget-field", labelTxt, { for: id });
      const sel = el("select", "v9-select", null, { id, "aria-label": labelTxt });
      sel.addEventListener?.("change", () => handlers.saveDefaults?.());
      lbl.appendChild(sel);
      return { lbl, sel };
    };
    const maxField = mkSelField("v9LeaseDefaultMaxSelect", "Default Max Lease");
    const revField = mkSelField("v9LeaseDefaultRevisitSelect", "Default Idle Revisit");
    const statusSpan = el("span", "v9-inline-saved hidden", "", { id: "v9LeaseDefaultsStatus", role: "status", "aria-live": "polite" });
    appendAll(defaultsRow, [maxField.lbl, revField.lbl, statusSpan]);
    appendAll(leaseHdr, [
      el("h3", "v9-settings-label", "Session Leases"),
      mkBtn("v9-nav-btn v9-btn-danger-outline", "Lock All Leases", () => handlers.lockAllLeases?.(), { id: "v9LockAllLeasesBtn" }),
    ]);
    appendAll(leaseSub, [leaseHdr, defaultsRow, el("div", "v9-pk-list", "", { id: "v9LeasesList" })]);
    const m = normalizeMeta(meta);
    populateSelect(maxField.sel, m.allowed_hours, (h) => `${h}h`, m.default_max_hours);
    populateSelect(revField.sel, m.allowed_revisit_seconds, formatDuration, m.default_revisit_seconds);
    if (mount) mount.appendChild(leaseSub);
    return leaseSub;
  }

  const api = {
    DEFAULT_META,
    formatDuration,
    renderLeaseList,
    populateSelect,
    syncDefaultControls,
    ensureLeaseSubsection,
  };
  (root.AgyV9 = root.AgyV9 || root.V9 || {}).LeaseUI = api;
  root.V9 = root.V9 || root.AgyV9;
  root.V9.LeaseUI = api;
})();
