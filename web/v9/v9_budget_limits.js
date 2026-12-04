/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Gemini API Budget Limits Dialog & Save Controller */
(() => {
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const DEFAULTS = { "5h": 5, "7d": 20 };
  let triggerRef = null;
  let onSavedCb = null;
  let bound = false;
  let saving = false;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);

  function readWindowLimit(budget, winKey) {
    const raw = budget && budget.windows && budget.windows[winKey] && budget.windows[winKey].limit_usd;
    const n = Number(raw);
    return Number.isFinite(n) && n >= 0 ? n : DEFAULTS[winKey];
  }

  function setError(msg) {
    const errEl = getEl("v9BudgetLimitsError");
    if (!errEl) return;
    const txt = String(msg || "").trim();
    errEl.textContent = txt;
    errEl.classList?.toggle?.("hidden", !txt);
  }

  function setBusy(busy) {
    saving = Boolean(busy);
    const saveBtn = getEl("v9BudgetLimitsSaveBtn");
    if (!saveBtn) return;
    saveBtn.disabled = saving;
    saveBtn.setAttribute?.("aria-busy", String(saving));
    saveBtn.textContent = saving ? "Saving..." : "Save";
  }

  function prefillInputs(budget) {
    const map = [
      ["v9Limit5hInput", readWindowLimit(budget, "5h")],
      ["v9Limit7dInput", readWindowLimit(budget, "7d")],
    ];
    map.forEach(([id, val]) => {
      const inp = getEl(id);
      if (inp) inp.value = String(val);
    });
  }

  function getFocusable(dlg) {
    if (!dlg || typeof dlg.querySelectorAll !== "function") return [];
    return Array.from(dlg.querySelectorAll('input:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex="-1"])'));
  }

  function closeDialog(restoreFocus) {
    const dlg = getEl("v9BudgetLimitsDialog");
    if (!dlg) return;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else {
      dlg.open = false;
      dlg.removeAttribute?.("open");
    }
    setError("");
    setBusy(false);
    if (restoreFocus && triggerRef && typeof triggerRef.focus === "function") {
      triggerRef.focus();
    }
  }

  function openDialog(opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    const dlg = getEl("v9BudgetLimitsDialog");
    if (!dlg) return;
    bindEvents();
    triggerRef = o.triggerEl || getEl("v9BudgetLimitsBtn") || null;
    onSavedCb = typeof o.onSaved === "function" ? o.onSaved : null;
    const budget = o.budget || (V9.state && V9.state.bundle && V9.state.bundle.gemini_api_budget) || null;
    prefillInputs(budget);
    setError("");
    setBusy(false);
    if (!dlg.open) {
      if (typeof dlg.showModal === "function") dlg.showModal();
      else {
        dlg.open = true;
        dlg.setAttribute?.("open", "");
      }
    }
    getEl("v9Limit5hInput")?.focus?.();
  }

  function parseInputValue(id, label) {
    const inp = getEl(id);
    const raw = inp ? String(inp.value ?? "").trim() : "";
    if (!raw) return { error: `Enter a valid dollar limit for ${label}.` };
    const val = Number(raw);
    if (!Number.isFinite(val) || val < 0) return { error: `${label} limit must be a non-negative number.` };
    return { value: Math.round(val * 100) / 100 };
  }

  function invalidateStatsAndPacerCaches() {
    if (V9.state) V9.state.pacerData = null;
    window?.V9AuthBoot?.clearWarmStats?.();
    V9.AuthBoot?.clearWarmStats?.();
  }

  function dispatchBudgetChanged(budget) {
    try {
      if (typeof window !== "undefined" && typeof window.dispatchEvent === "function" && typeof CustomEvent === "function") {
        window.dispatchEvent(new CustomEvent("v9-budget-changed", { detail: { budget } }));
      }
    } catch (_e) {}
  }

  async function handleSave(e) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    if (saving) return;
    const p5 = parseInputValue("v9Limit5hInput", "5-hour");
    if (p5.error) { setError(p5.error); getEl("v9Limit5hInput")?.focus?.(); return; }
    const p7 = parseInputValue("v9Limit7dInput", "7-day");
    if (p7.error) { setError(p7.error); getEl("v9Limit7dInput")?.focus?.(); return; }

    const limits_usd = { "5h": p5.value, "7d": p7.value };
    setError("");

    if (V9.state && V9.state.demoMode) {
      const updated = V9.DemoQuota && typeof V9.DemoQuota.setLimits === "function"
        ? V9.DemoQuota.setLimits(limits_usd)
        : null;
      if (updated && V9.state.bundle) V9.state.bundle.gemini_api_budget = updated;
      invalidateStatsAndPacerCaches();
      closeDialog(true);
      if (typeof onSavedCb === "function") onSavedCb(updated);
      else if (V9.LiveQuota?.render && V9.state.bundle) V9.LiveQuota.render(V9.state.bundle);
      dispatchBudgetChanged(updated);
      V9.showToast?.("Updated demo budget limits");
      return;
    }

    setBusy(true);
    try {
      const res = await V9.apiFetch("/web/api/budget", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limits_usd }),
      });
      if (res && res.locked) {
        setBusy(false);
        setError("Session locked — unlock with your passphrase to update budget limits.");
        return;
      }
      if (res && res.error) {
        setBusy(false);
        setError(String(res.error));
        return;
      }
      const nextBudget = res && res.windows ? res : null;
      if (nextBudget && V9.state && V9.state.bundle) {
        V9.state.bundle.gemini_api_budget = nextBudget;
      }
      invalidateStatsAndPacerCaches();
      const dlgEl = getEl("v9BudgetLimitsDialog");
      const stillOpen = Boolean(dlgEl && (dlgEl.open || (typeof dlgEl.matches === "function" && dlgEl.matches(":popover-open"))));
      if (stillOpen) closeDialog(true);
      if (typeof onSavedCb === "function") onSavedCb(nextBudget);
      else if (V9.LiveQuota?.render && V9.state?.bundle) V9.LiveQuota.render(V9.state.bundle);
      dispatchBudgetChanged(nextBudget);
      if (stillOpen) V9.showToast?.("Saved Gemini API budget limits");
    } catch (err) {
      setBusy(false);
      setError((err && err.message) || "Failed to save budget limits.");
    }
  }

  async function fetchBudgetStatus() {
    if (V9.state && V9.state.demoMode) {
      return V9.DemoQuota?.buildDemoBudget?.(V9.state.bundle) || null;
    }
    return V9.apiFetch("/web/api/budget");
  }

  function bindEvents() {
    const dlg = getEl("v9BudgetLimitsDialog");
    if (!dlg || bound) return;
    bound = true;
    getEl("v9BudgetLimitsCloseBtn")?.addEventListener?.("click", () => closeDialog(true));
    getEl("v9BudgetLimitsCancelBtn")?.addEventListener?.("click", () => closeDialog(true));
    getEl("v9BudgetLimitsForm")?.addEventListener?.("submit", handleSave);
    dlg.addEventListener?.("cancel", (ev) => {
      ev.preventDefault?.();
      closeDialog(true);
    });
    dlg.addEventListener?.("keydown", (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault?.();
        closeDialog(true);
        return;
      }
      if (ev.key === "Tab") {
        const items = getFocusable(dlg);
        if (!items.length) return;
        const first = items[0], last = items[items.length - 1];
        const active = typeof document !== "undefined" ? document.activeElement : null;
        if (ev.shiftKey && (active === first || !dlg.contains?.(active))) {
          ev.preventDefault?.();
          last.focus?.();
        } else if (!ev.shiftKey && active === last) {
          ev.preventDefault?.();
          first.focus?.();
        }
      }
    });
  }

  V9.BudgetLimits = {
    DEFAULTS,
    openDialog,
    closeDialog,
    bindEvents,
    handleSave,
    fetchBudgetStatus,
  };
})();
