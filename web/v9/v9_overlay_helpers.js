/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Three-Group Overlay Helpers: Navigation Groups, Lease Filter Bar, Newsfeed Prose Split & Toast Dismiss */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const OVERLAY_GROUPS = Object.freeze([
    Object.freeze({
      id: "account",
      label: "Account and Access",
      items: Object.freeze([
        Object.freeze({ id: "profile", label: "Profile and Passkeys" }),
        Object.freeze({ id: "leases", label: "Active Leases" }),
      ]),
    }),
    Object.freeze({
      id: "settings",
      label: "Settings",
      items: Object.freeze([
        Object.freeze({ id: "appearance", label: "Appearance" }),
        Object.freeze({ id: "security", label: "Security and Timeouts" }),
        Object.freeze({ id: "budget", label: "Budget and Pricing" }),
        Object.freeze({ id: "notifications", label: "Notifications" }),
      ]),
    }),
    Object.freeze({
      id: "system",
      label: "System and Community",
      items: Object.freeze([
        Object.freeze({ id: "updates", label: "Updates and Health" }),
        Object.freeze({ id: "newsfeed", label: "Newsfeed" }),
        Object.freeze({ id: "support", label: "Support and Glossary" }),
      ]),
    }),
  ]);

  const SECTION_IDS = Object.freeze([
    "profile",
    "leases",
    "appearance",
    "security",
    "budget",
    "notifications",
    "updates",
    "newsfeed",
    "support",
  ]);

  const SECTION_ALIASES = Object.freeze({
    settings: "appearance",
    about: "updates",
    health: "updates",
    release: "updates",
    changelog: "updates",
    issue: "support",
    glossary: "support",
    account: "profile",
    passkeys: "profile",
    "active-leases": "leases",
    active_leases: "leases",
    timeouts: "security",
    pricing: "budget",
    quota: "budget",
    alerts: "notifications",
    news: "newsfeed",
    pulse: "newsfeed",
  });

  const TOAST_DISMISS_KEY = "agy_v9_toast_dismiss_s";
  const TOAST_DISMISS_OPTIONS = Object.freeze([
    Object.freeze({ seconds: 8, label: "8s" }),
    Object.freeze({ seconds: 15, label: "15s" }),
    Object.freeze({ seconds: 30, label: "30s" }),
    Object.freeze({ seconds: 0, label: "Manual" }),
  ]);
  const TOAST_VALID_SECONDS = new Set([0, 8, 15, 30]);
  const LEASE_FILTERS = Object.freeze([
    Object.freeze({ id: "all", label: "All" }),
    Object.freeze({ id: "standing", label: "Standing" }),
    Object.freeze({ id: "timed", label: "Timed" }),
    Object.freeze({ id: "pending", label: "Pending" }),
  ]);

  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (v) => (typeof V9.escHtml === "function"
    ? V9.escHtml(v)
    : String(v == null ? "" : v).replace(/[&<>"']/g, (ch) => ESC_MAP[ch]));

  const filterBarCache = typeof WeakMap === "function" ? new WeakMap() : null;

  const RE_BACKTICK = /`([^`]+)`/g;
  const RE_PATH = /(?:^|[\s(,;:])(?:(?:src|web|tests|scripts|docs|config|api)\/[A-Za-z0-9._\-/]+|[A-Za-z0-9._-]+\.(?:py|js|mjs|cjs|css|html|md|json|ya?ml|toml|sh|sql)(?::\d+)?)\b/gi;
  const RE_FLAG = /(?:^|\s)--[a-zA-Z][a-zA-Z0-9_-]*(?:=[^\s,;)]+)?/g;
  const RE_SHA = /\b(?:commit\s+|sha[:\s]+)?(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b/gi;

  function el(tag, className, text, attrs) {
    if (typeof document === "undefined" || typeof document.createElement !== "function") return null;
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs && typeof attrs === "object") {
      Object.entries(attrs).forEach(([k, v]) => {
        if (v === undefined || v === null) return;
        if (k === "role" || k === "for" || k.startsWith("aria-") || k.startsWith("data-")) {
          node.setAttribute?.(k, String(v));
        } else {
          node[k] = v;
        }
      });
    }
    return node;
  }

  function resolveSectionId(sectionId) {
    const raw = String(sectionId || "").trim().toLowerCase();
    if (SECTION_IDS.includes(raw)) return raw;
    if (Object.prototype.hasOwnProperty.call(SECTION_ALIASES, raw)) return SECTION_ALIASES[raw];
    return "profile";
  }

  function syncPicker(pickerEl, sectionId) {
    if (!pickerEl) return "";
    const resolved = resolveSectionId(sectionId);
    const selectEl = String(pickerEl.tagName || "").toUpperCase() === "SELECT"
      ? pickerEl
      : pickerEl.querySelector?.("select");
    if (selectEl) {
      const opts = Array.from(selectEl.options || []);
      if (!opts.length || opts.some((o) => String(o.value || "").toLowerCase() === resolved)) {
        selectEl.value = resolved;
      }
    }
    const items = pickerEl.querySelectorAll?.("[data-overlay-picker-item], [data-drawer-tab]") || [];
    Array.from(items).forEach((btn) => {
      const id = String(btn.getAttribute?.("data-overlay-picker-item") || btn.getAttribute?.("data-drawer-tab") || "").trim().toLowerCase();
      const active = resolveSectionId(id) === resolved && id !== "";
      btn.classList?.toggle?.("is-active", active);
      if (btn.hasAttribute?.("aria-selected")) btn.setAttribute("aria-selected", active ? "true" : "false");
      if (btn.hasAttribute?.("aria-pressed")) btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    return resolved;
  }

  function buildLeaseFilterBarDom(filterBtns, countNodes) {
    const bar = el("div", "v9-lease-filter-bar", null, { "data-lease-filter-bar": "1" });
    const search = el("input", "v9-input v9-lease-search-input", null, {
      type: "search", id: "v9LeaseSearchInput", placeholder: "Search leases...",
      "aria-label": "Search leases", autocomplete: "off",
    });
    const group = el("div", "v9-lease-filter-group", null, {
      role: "group", "aria-label": "Filter leases by tier",
    });
    LEASE_FILTERS.forEach(({ id, label }) => {
      const isInit = id === "all";
      const btn = el("button", isInit ? "v9-lease-filter-btn is-active" : "v9-lease-filter-btn", null, {
        type: "button", "data-lease-filter": id, "aria-pressed": isInit ? "true" : "false",
      });
      btn.appendChild(el("span", "v9-lease-filter-label", label));
      const cnt = el("span", "v9-lease-filter-count hidden", "", { "data-filter-count": id });
      btn.appendChild(cnt);
      countNodes[id] = cnt;
      filterBtns[id] = btn;
      group.appendChild(btn);
    });
    bar.appendChild(search);
    bar.appendChild(group);
    return bar;
  }

  function applyFilterCounts(countNodes, counts) {
    const src = counts && typeof counts === "object" ? counts : {};
    LEASE_FILTERS.forEach(({ id }) => {
      const node = countNodes[id];
      if (!node) return;
      const val = Number(src[id]);
      if (Number.isFinite(val) && val >= 0) {
        node.textContent = String(Math.round(val));
        node.classList?.remove?.("hidden");
      } else {
        node.textContent = "";
        node.classList?.add?.("hidden");
      }
    });
  }

  function ensureLeaseFilterBar(parent, onFilterChange) {
    if (!parent || typeof document === "undefined") {
      return { bar: null, getState: () => ({ query: "", tier: "all" }), setCounts: () => {}, reset: () => {} };
    }
    if (filterBarCache && filterBarCache.has(parent)) {
      const cached = filterBarCache.get(parent);
      if (typeof onFilterChange === "function") cached._onChange = onFilterChange;
      return cached;
    }
    const state = { query: "", tier: "all" };
    const countNodes = {}, filterBtns = {};
    const api = { bar: null, _onChange: typeof onFilterChange === "function" ? onFilterChange : null };
    const emit = () => { if (typeof api._onChange === "function") api._onChange({ query: state.query, tier: state.tier }); };
    let bar = parent.querySelector?.('[data-lease-filter-bar="1"]') || null;
    if (!bar) {
      bar = buildLeaseFilterBarDom(filterBtns, countNodes);
      if (typeof parent.prepend === "function") parent.prepend(bar);
      else if (parent.firstChild && typeof parent.insertBefore === "function") parent.insertBefore(bar, parent.firstChild);
      else parent.appendChild?.(bar);
    } else {
      Array.from(bar.querySelectorAll?.("[data-lease-filter]") || []).forEach((btn) => {
        const id = String(btn.getAttribute?.("data-lease-filter") || "").toLowerCase();
        if (id) { filterBtns[id] = btn; countNodes[id] = btn.querySelector?.("[data-filter-count]") || null; }
      });
    }
    const searchEl = bar.querySelector?.("#v9LeaseSearchInput");
    if (searchEl && !searchEl.dataset?.v9FilterBound) {
      if (searchEl.dataset) searchEl.dataset.v9FilterBound = "1";
      searchEl.addEventListener("input", () => { state.query = String(searchEl.value || ""); emit(); });
    }
    Object.entries(filterBtns).forEach(([id, btn]) => {
      if (btn.dataset?.v9FilterBound) return;
      if (btn.dataset) btn.dataset.v9FilterBound = "1";
      btn.addEventListener("click", () => {
        state.tier = LEASE_FILTERS.some((f) => f.id === id) ? id : "all";
        Object.entries(filterBtns).forEach(([k, node]) => {
          const active = k === state.tier;
          node.classList?.toggle?.("is-active", active);
          node.setAttribute?.("aria-pressed", active ? "true" : "false");
        });
        emit();
      });
    });
    api.bar = bar;
    api.getState = () => ({ query: state.query, tier: state.tier });
    api.setCounts = (counts) => applyFilterCounts(countNodes, counts);
    api.reset = () => {
      state.query = "";
      state.tier = "all";
      if (searchEl) searchEl.value = "";
      Object.entries(filterBtns).forEach(([k, node]) => {
        const active = k === "all";
        node.classList?.toggle?.("is-active", active);
        node.setAttribute?.("aria-pressed", active ? "true" : "false");
      });
      applyFilterCounts(countNodes, {});
    };
    if (filterBarCache) filterBarCache.set(parent, api);
    return api;
  }

  function matchesLeaseQuery(item, q) {
    if (!q) return true;
    const fields = [
      item?.project_name, item?.project_id, item?.chat_label, item?.lease_id,
      item?.match_code, item?.scope, item?.lease_mode, item?.label,
      item?.title, item?.id, item?.request_id,
    ];
    return fields.some((val) => val != null && String(val).toLowerCase().includes(q));
  }

  function filterLeases(leases, query, filterTier, pendingItems) {
    const tier = String(filterTier || "all").trim().toLowerCase();
    const q = String(query || "").trim().toLowerCase();
    if (tier === "pending") {
      return (Array.isArray(pendingItems) ? pendingItems : []).filter((item) => item && typeof item === "object" && matchesLeaseQuery(item, q));
    }
    return (Array.isArray(leases) ? leases : []).filter((item) => {
      if (!item || typeof item !== "object") return false;
      const isStanding = item.standing === true;
      if (tier === "standing" && !isStanding) return false;
      if (tier === "timed" && isStanding) return false;
      return matchesLeaseQuery(item, q);
    });
  }

  function splitProseAndTechnical(linesOrText) {
    const rawLines = Array.isArray(linesOrText)
      ? linesOrText
      : String(linesOrText == null ? "" : linesOrText).split(/\r?\n/);
    const prose = [], technical = [];
    rawLines.forEach((raw) => {
      const line = String(raw == null ? "" : raw).trim();
      if (!line) return;
      const hasTech = RE_BACKTICK.test(line) || RE_PATH.test(line) || RE_FLAG.test(line) || RE_SHA.test(line);
      RE_BACKTICK.lastIndex = 0; RE_PATH.lastIndex = 0; RE_FLAG.lastIndex = 0; RE_SHA.lastIndex = 0;
      if (!hasTech) { prose.push(line); return; }
      const cleaned = line
        .replace(RE_BACKTICK, " ")
        .replace(RE_PATH, (m) => (/^[(,;:]/.test(m) ? `${m[0]} ` : " "))
        .replace(RE_FLAG, " ")
        .replace(RE_SHA, " ")
        .replace(/\(\s*[,;:\s/-]*\)/g, "")
        .replace(/\s+([.,;:])/g, "$1")
        .replace(/\s{2,}/g, " ")
        .replace(/^[\s\-:;,.]+|[\s\-:;,]+$/g, "")
        .trim();
      const words = cleaned.match(/[A-Za-z]{2,}/g) || [];
      technical.push(line);
      if (words.length >= 3) prose.push(cleaned);
    });
    return { prose, technical };
  }

  function buildTechDetailsHtml(detailsArr) {
    const items = (Array.isArray(detailsArr) ? detailsArr : String(detailsArr == null ? "" : detailsArr).split(/\r?\n/))
      .map((item) => String(item == null ? "" : item).trim())
      .filter(Boolean);
    if (!items.length) return "";
    const rows = items.map((line) => `<li><code>${esc(line)}</code></li>`).join("");
    return `<details class="v9-tech-details"><summary class="v9-tech-details-summary">Technical Details</summary><ul class="v9-tech-details-list">${rows}</ul></details>`;
  }

  function getToastDismissSeconds() {
    try {
      const raw = root.localStorage?.getItem?.(TOAST_DISMISS_KEY);
      if (raw == null || raw === "") return 8;
      const parsed = Number.parseInt(String(raw), 10);
      return TOAST_VALID_SECONDS.has(parsed) ? parsed : 8;
    } catch (_err) {
      return 8;
    }
  }

  function setToastDismissSeconds(seconds) {
    const val = TOAST_VALID_SECONDS.has(Number(seconds)) ? Number(seconds) : 8;
    try { root.localStorage?.setItem?.(TOAST_DISMISS_KEY, String(val)); } catch (_err) {}
    try {
      if (typeof CustomEvent === "function" && typeof root.dispatchEvent === "function") {
        root.dispatchEvent(new CustomEvent("v9:toast-dismiss-change", { detail: { seconds: val } }));
      }
    } catch (_err) {}
    return val;
  }

  function renderAutoDismissCard(mountEl) {
    if (!mountEl || typeof document === "undefined") return null;
    let card = mountEl.querySelector?.('[data-toast-dismiss-card="1"]') || null;
    if (!card) {
      card = el("div", "v9-settings-section v9-toast-dismiss-card", null, { "data-toast-dismiss-card": "1" });
      mountEl.appendChild(card);
    }
    card.textContent = "";
    const current = getToastDismissSeconds();
    const row = el("div", "v9-lease-default-pill-row");
    const meta = el("div", "v9-toggle-meta");
    meta.appendChild(el("span", "v9-settings-label", "Toast Auto-Dismiss"));
    meta.appendChild(el("span", "v9-settings-hint", "Duration before status and refresh alerts dismiss automatically."));
    const pills = el("div", "v9-approval-pills v9-toast-dismiss-pills", null, {
      role: "group",
      "aria-label": "Toast auto-dismiss duration",
    });
    const btns = [];
    TOAST_DISMISS_OPTIONS.forEach(({ seconds, label }) => {
      const active = seconds === current;
      const btn = el("button", active ? "v9-approval-pill is-active" : "v9-approval-pill", label, {
        type: "button",
        "data-toast-dismiss": String(seconds),
        "aria-pressed": active ? "true" : "false",
      });
      btn.addEventListener?.("click", () => {
        const next = setToastDismissSeconds(seconds);
        btns.forEach(({ node, val }) => {
          const isOn = val === next;
          node.classList?.toggle?.("is-active", isOn);
          node.setAttribute?.("aria-pressed", isOn ? "true" : "false");
        });
      });
      btns.push({ node: btn, val: seconds });
      pills.appendChild(btn);
    });
    row.appendChild(meta);
    row.appendChild(pills);
    card.appendChild(row);
    return card;
  }

  V9.OverlayHelpers = Object.freeze({
    OVERLAY_GROUPS,
    SECTION_IDS,
    SECTION_ALIASES,
    TOAST_DISMISS_KEY,
    resolveSectionId,
    syncPicker,
    ensureLeaseFilterBar,
    filterLeases,
    splitProseAndTechnical,
    buildTechDetailsHtml,
    renderAutoDismissCard,
    getToastDismissSeconds,
  });
})();
