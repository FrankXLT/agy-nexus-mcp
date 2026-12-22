/* SPDX-License-Identifier: Apache-2.0 */
/* Antigravity Nexus Public Site — Unified 46px Topbar Popovers, 4-Theme Sync, Quickstart & Copy */
(() => {
  const THEME_KEY = "nexus_v9_theme";
  const THEMES = {
    white: { id: "white", scheme: "light", bg: "#FFFFFF" },
    paper: { id: "paper", scheme: "light", bg: "#F6F4EF" },
    "dark-paper": { id: "dark-paper", scheme: "dark", bg: "#141312" },
    dark: { id: "dark", scheme: "dark", bg: "#090D16" },
  };
  const QUICKSTARTS = {
    stdio: {
      cmd: "docker run -i --rm ghcr.io/frankxlt/agy-nexus-mcp:5.5.0 --stdio",
      caption: "Runs the Two-Doorway Setup locally in terminal mode — safe catalog tools work immediately without secrets.",
    },
    http: {
      cmd: "git clone https://github.com/FrankXLT/agy-nexus-mcp.git && cd agy-nexus-mcp && python3 ag_bridge.py",
      caption: "Launches the full local coding bridge, live 6-tab Overwatch Studio (Analytics, Billing Metrics, Handoffs, Relays, Docs & Captures, Git), Passkey / IP-gated recovery auth, and 100% Lease-Only MCP.",
    },
  };
  const DARK_MQL = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const VIEWPORT_PAD = 8;
  const PULSE_FALLBACK_MS = 3500;
  let currentTheme = "white";
  let autoTheme = false;
  let pulseCleanup = null;
  let lastCopyMsg = "";
  const copyTimers = new WeakMap();

  function isAutoThemeValue(raw) {
    const key = String(raw || "").trim().toLowerCase();
    return key === "auto" || key === "system";
  }

  function normalizeTheme(raw) {
    const key = String(raw || "").trim();
    if (Object.hasOwn(THEMES, key)) return key;
    if (isAutoThemeValue(key)) return DARK_MQL && DARK_MQL.matches ? "dark" : "white";
    return null;
  }

  function readRawUrlTheme() {
    try {
      return new URLSearchParams(window.location.search).get("theme");
    } catch (_err) {
      return null;
    }
  }

  function readRawStoredTheme() {
    try {
      return localStorage.getItem(THEME_KEY);
    } catch (_err) {
      return null;
    }
  }

  function readStoredTheme() {
    return normalizeTheme(readRawStoredTheme());
  }

  function writeStoredTheme(theme) {
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch (_err) {
      /* Safe no-op in restricted browsing storage */
    }
  }

  function syncPulseTheme(rawTheme) {
    const pulseEl = document.getElementById("siteOawPulse");
    if (!pulseEl) return;
    const theme = normalizeTheme(rawTheme) || "white";
    if (pulseEl.getAttribute("theme") !== theme) {
      pulseEl.setAttribute("theme", theme);
    }
  }

  function syncThemeUI(rawTheme) {
    const theme = normalizeTheme(rawTheme) || "white";
    const meta = THEMES[theme];
    currentTheme = theme;
    document.documentElement.setAttribute("data-theme", theme);
    const metaScheme = document.querySelector('meta[name="color-scheme"]');
    if (metaScheme) metaScheme.setAttribute("content", meta.scheme);
    const metaColor = document.querySelector('meta[name="theme-color"]');
    if (metaColor) metaColor.setAttribute("content", meta.bg);
    document.querySelectorAll("[data-theme-opt]").forEach((btn) => {
      const active = btn.getAttribute("data-theme-opt") === theme;
      btn.setAttribute("aria-pressed", String(active));
      btn.classList.toggle("is-active", active);
    });
    syncPulseTheme(theme);
    return theme;
  }

  function commitTheme(theme, persist) {
    const resolved = syncThemeUI(theme);
    if (persist) writeStoredTheme(resolved);
    if (window.AgyV9 && typeof window.AgyV9.applyTheme === "function") {
      if (window.AgyV9.state?.theme !== resolved) window.AgyV9.applyTheme(resolved);
      return resolved;
    }
    window.dispatchEvent(new CustomEvent("v9-theme-changed", { detail: { theme: resolved } }));
    return resolved;
  }

  function setTheme(rawTheme, persist = true) {
    autoTheme = isAutoThemeValue(rawTheme);
    return commitTheme(rawTheme, persist);
  }

  function initThemeControls() {
    const rawUrl = readRawUrlTheme();
    const rawStored = readRawStoredTheme();
    const urlTheme = normalizeTheme(rawUrl);
    const storedTheme = normalizeTheme(rawStored);
    const rootAttr = document.documentElement.getAttribute("data-theme");
    const initialRaw = urlTheme ? rawUrl : (storedTheme ? rawStored : rootAttr) || "white";
    setTheme(initialRaw, Boolean(urlTheme));
    document.querySelectorAll("[data-theme-opt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setTheme(btn.getAttribute("data-theme-opt"), true);
      });
    });
    window.addEventListener("storage", (ev) => {
      if (ev.key === null || ev.key === THEME_KEY) {
        const nextRaw = readRawStoredTheme();
        autoTheme = isAutoThemeValue(nextRaw);
        syncThemeUI(normalizeTheme(nextRaw) || "white");
      }
    });
    window.addEventListener("v9-theme-changed", (ev) => {
      const rawNext = ev?.detail?.theme;
      const next = normalizeTheme(rawNext);
      if (next && next !== currentTheme) {
        autoTheme = isAutoThemeValue(rawNext);
        syncThemeUI(next);
      }
    });
    if (DARK_MQL) {
      const onMediaChange = (ev) => {
        if (!autoTheme) return;
        const prefersDark = typeof ev?.matches === "boolean" ? ev.matches : Boolean(DARK_MQL.matches);
        commitTheme(prefersDark ? "dark" : "white", false);
      };
      if (typeof DARK_MQL.addEventListener === "function") DARK_MQL.addEventListener("change", onMediaChange);
      else if (typeof DARK_MQL.addListener === "function") DARK_MQL.addListener(onMediaChange);
    }
  }

  function hasNativePopover() {
    return typeof HTMLElement !== "undefined" && Object.hasOwn(HTMLElement.prototype, "popover");
  }

  function hasAnchorCss() {
    return typeof CSS !== "undefined" && typeof CSS.supports === "function" && CSS.supports("position-area", "block-end");
  }

  function clearPopoverPosition(pop) {
    if (!pop) return;
    Object.assign(pop.style, { position: "", margin: "", inset: "", top: "", left: "" });
    pop.style.removeProperty("position-anchor");
  }

  function clampPopover(pop, trigger, alignRight) {
    if (!pop || !trigger) return;
    clearPopoverPosition(pop);
    const rect = pop.getBoundingClientRect();
    const trig = trigger.getBoundingClientRect();
    const computedAnchor = typeof getComputedStyle === "function" ? getComputedStyle(pop).positionAnchor : "";
    const hasComputedAnchor = Boolean(computedAnchor && computedAnchor !== "none" && computedAnchor !== "auto");
    const anchored = hasAnchorCss() && hasComputedAnchor;
    const overflows = rect.right > window.innerWidth - VIEWPORT_PAD || rect.left < VIEWPORT_PAD;
    if (anchored && !overflows && rect.bottom <= window.innerHeight - VIEWPORT_PAD) return;

    const maxLeft = Math.max(VIEWPORT_PAD, window.innerWidth - rect.width - VIEWPORT_PAD);
    const rawLeft = alignRight ? trig.right - rect.width : trig.left;
    const rawTop = Math.min(trig.bottom + 6, Math.max(VIEWPORT_PAD, window.innerHeight - rect.height - VIEWPORT_PAD));
    pop.style.setProperty("position-anchor", "none");
    Object.assign(pop.style, {
      position: "fixed",
      margin: "0",
      inset: "auto",
      top: `${Math.round(Math.max(VIEWPORT_PAD, rawTop))}px`,
      left: `${Math.round(Math.min(Math.max(VIEWPORT_PAD, rawLeft), maxLeft))}px`,
    });
  }

  function isPopoverOpen(entry, native) {
    if (native) {
      try { return entry.el.hasAttribute("popover") && entry.el.matches(":popover-open"); } catch (_e) { return false; }
    }
    return entry.el.classList.contains("is-open");
  }

  function bindPopoverEntry(entry, native, closeAll) {
    if (!native) {
      entry.trigger.addEventListener("click", () => {
        const opening = !isPopoverOpen(entry, native);
        closeAll(opening ? entry.el : null);
        entry.el.classList.toggle("is-open", opening);
        entry.trigger.setAttribute("aria-expanded", String(opening));
        if (opening) clampPopover(entry.el, entry.trigger, entry.alignRight);
        else clearPopoverPosition(entry.el);
      });
    }
    entry.el.addEventListener("toggle", (ev) => {
      const open = ev.newState === "open";
      entry.trigger.setAttribute("aria-expanded", String(open));
      if (open) requestAnimationFrame(() => clampPopover(entry.el, entry.trigger, entry.alignRight));
      else clearPopoverPosition(entry.el);
    });
    entry.el.addEventListener("click", (ev) => {
      const origin = ev.target instanceof Element ? ev.target : ev.target?.parentElement;
      if (origin && origin.closest("a[href]") && isPopoverOpen(entry, native)) closeAll(null);
    });
  }

  function initTopbarPopovers() {
    const entries = [
      { popId: "oawContextPopover", triggerId: "btnContextSwitcher", alignRight: false },
      { popId: "oawPillarPopover", triggerId: "btnPillarSwitcher", alignRight: true },
      { popId: "oawUserPopover", triggerId: "btnUserMenu", alignRight: true },
    ]
      .map((item) => ({
        ...item,
        el: document.getElementById(item.popId),
        trigger: document.querySelector(`[popovertarget="${item.popId}"]`) || document.getElementById(item.triggerId),
      }))
      .filter((item) => item.el && item.trigger);
    if (!entries.length) return;

    const native = hasNativePopover();
    const closeAll = (exceptEl = null) => {
      entries.forEach((entry) => {
        const { el, trigger } = entry;
        if (el === exceptEl) return;
        if (native) {
          try { if (el.hasAttribute("popover") && el.matches(":popover-open")) el.hidePopover(); } catch (_e) {}
          return;
        }
        el.classList.remove("is-open");
        clearPopoverPosition(el);
        trigger.setAttribute("aria-expanded", "false");
      });
    };

    entries.forEach((entry) => bindPopoverEntry(entry, native, closeAll));

    document.addEventListener("keydown", (ev) => {
      if (ev.key !== "Escape") return;
      if (document.querySelector("dialog[open]")) return;
      const openEntry = entries.find((entry) => isPopoverOpen(entry, native));
      if (!openEntry) return;
      if (!native) closeAll(null);
      requestAnimationFrame(() => openEntry.trigger.focus({ preventScroll: true }));
    });
    if (!native) {
      document.addEventListener("click", (ev) => {
        const path = typeof ev.composedPath === "function" ? ev.composedPath() : [ev.target];
        if (!entries.some((entry) => path.includes(entry.el) || path.includes(entry.trigger))) {
          closeAll(null);
        }
      });
    }
    window.addEventListener("resize", () => {
      entries.forEach((entry) => {
        if (isPopoverOpen(entry, native)) clampPopover(entry.el, entry.trigger, entry.alignRight);
      });
    });
  }

  function initQuickstartSwitcher() {
    const cmdEl = document.getElementById("quickstart-cmd");
    if (!cmdEl) return;
    const capEl = document.getElementById("quickstartCaption");
    const boxEl = document.getElementById("quickstartBox");
    const setMode = (mode, src, scrollIntoView = false) => {
      const key = Object.hasOwn(QUICKSTARTS, mode) ? mode : "stdio";
      const cfg = QUICKSTARTS[key];
      cmdEl.textContent = src?.dataset?.quickstartCmd || cfg.cmd;
      if (capEl) capEl.textContent = src?.dataset?.quickstartCaption || cfg.caption;
      document.querySelectorAll("[data-quickstart-mode]").forEach((btn) => {
        const active = btn.getAttribute("data-quickstart-mode") === key;
        btn.setAttribute("aria-pressed", String(active));
        if (btn.classList.contains("hero-cmd-pill")) btn.classList.toggle("is-selected", active);
      });
      if (scrollIntoView && boxEl) boxEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
    };
    document.querySelectorAll("[data-quickstart-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setMode(btn.getAttribute("data-quickstart-mode"), btn, btn.classList.contains("hero-cmd-pill"));
      });
    });
  }

  function findStatusBubble(button) {
    const sib = button?.nextElementSibling;
    if (sib && sib.getAttribute("role") === "status") return sib;
    return button?.parentElement ? button.parentElement.querySelector('[role="status"]') : null;
  }

  function reportCopy(button, ok) {
    if (!button) return;
    const tip = findStatusBubble(button);
    clearTimeout(copyTimers.get(button));
    button.removeAttribute("data-copied");
    button.removeAttribute("data-failed");
    let message = ok ? "Copied" : "Copy failed";
    if (message === lastCopyMsg) message += "\u00A0";
    lastCopyMsg = message;
    if (tip) tip.textContent = "";
    void button.offsetWidth;
    button.setAttribute(ok ? "data-copied" : "data-failed", "true");
    requestAnimationFrame(() => { if (tip) tip.textContent = message; });
    copyTimers.set(button, setTimeout(() => {
      button.removeAttribute("data-copied");
      button.removeAttribute("data-failed");
      if (tip) tip.textContent = "";
    }, 2000));
  }

  async function runCopyCommand(button, targetEl) {
    if (!button) return;
    const target = targetEl || document.getElementById(button.getAttribute("commandfor") || "quickstart-cmd");
    const raw = target ? (target.matches("input, textarea") ? target.value : (target.innerText || target.textContent || "")) : "";
    const text = String(raw).trim();
    if (!text) return reportCopy(button, false);
    try {
      if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") throw new Error("no clipboard");
      await navigator.clipboard.writeText(text);
      reportCopy(button, true);
    } catch (_err) {
      reportCopy(button, false);
    }
  }

  function initCopyCommands() {
    document.addEventListener("command", (ev) => {
      if (ev.command === "--copy") runCopyCommand(ev.source, ev.target);
    }, true);
    if (!("CommandEvent" in window)) {
      document.addEventListener("click", (ev) => {
        if (ev.defaultPrevented) return;
        const origin = ev.target instanceof Element ? ev.target : ev.target?.parentElement;
        const button = origin ? origin.closest('button[command="--copy"]') : null;
        if (button) runCopyCommand(button, document.getElementById(button.getAttribute("commandfor") || "quickstart-cmd"));
      });
    }
  }

  function initPulseFeed() {
    if (typeof pulseCleanup === "function") {
      pulseCleanup();
      pulseCleanup = null;
    }
    const pulseEl = document.getElementById("siteOawPulse");
    if (!pulseEl) return;
    const sectionEl = document.getElementById("community-pulse") || (typeof pulseEl.closest === "function" ? pulseEl.closest("#community-pulse") : null);
    const containerEl = (typeof pulseEl.closest === "function" ? pulseEl.closest(".site-container--pulse") : null) || document.querySelector(".site-container--pulse");
    let settled = false;
    let fallbackTimer = 0;

    function cleanupPulse() {
      if (fallbackTimer) {
        clearTimeout(fallbackTimer);
        fallbackTimer = 0;
      }
      pulseEl.removeEventListener("pulse:loaded", handleLoaded);
      pulseEl.removeEventListener("pulse:offline", handleOffline);
      if (pulseCleanup === cleanupPulse) pulseCleanup = null;
    }

    function handleLoaded() {
      if (settled) return;
      settled = true;
      cleanupPulse();
      if (containerEl) containerEl.classList.remove("is-pulse-collapsed");
      if (sectionEl) sectionEl.classList.remove("is-pulse-collapsed");
      if (pulseEl.hidden) pulseEl.hidden = false;
    }

    function handleOffline() {
      if (settled) return;
      settled = true;
      cleanupPulse();
      if (containerEl) containerEl.classList.add("is-pulse-collapsed");
      if (sectionEl) sectionEl.classList.add("is-pulse-collapsed");
      pulseEl.hidden = true;
    }

    syncPulseTheme(currentTheme);

    if (pulseEl.shadowRoot) {
      if (pulseEl.shadowRoot.querySelector(".pulse-card, .pulse-empty")) {
        handleLoaded();
        return;
      }
      if (pulseEl.hidden) {
        handleOffline();
        return;
      }
    }

    pulseCleanup = cleanupPulse;
    pulseEl.addEventListener("pulse:loaded", handleLoaded, { once: true });
    pulseEl.addEventListener("pulse:offline", handleOffline, { once: true });
    fallbackTimer = setTimeout(handleOffline, PULSE_FALLBACK_MS);
  }

  function boot() {
    initThemeControls();
    initPulseFeed();
    initTopbarPopovers();
    initQuickstartSwitcher();
    initCopyCommands();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
  else boot();

  window.AgySiteShell = { setTheme, applyTheme: setTheme, getTheme: () => currentTheme };
})();
