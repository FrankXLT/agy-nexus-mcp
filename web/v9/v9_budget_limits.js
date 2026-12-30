/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Gemini API Budget Limits Dialog & Save Controller */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const DEFAULTS = { "5h": 5, "7d": 20 };
  let triggerRef = null;
  let onSavedCb = null;
  let bound = false;
  let saving = false;
  let activeBudgetRef = null;
  let activeSyncRef = null;
  const boundBtns = typeof WeakSet === "function" ? new WeakSet() : null;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const esc = (s) => (typeof V9.escHtml === "function"
    ? V9.escHtml(s)
    : String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));

  function fmtUsd(val) {
    if (typeof V9.fmtBudgetUsd === "function") return V9.fmtBudgetUsd(val);
    if (typeof V9.fmtUsd === "function") return String(V9.fmtUsd(val) ?? "$0").replace(/^(-?\$[\d,]+)\.00$/, "$1");
    const n = Number(val || 0);
    if (!Number.isFinite(n)) return "$0";
    const cents = Math.round(Math.abs(n) * 100), sign = n < 0 && cents > 0 ? "-" : "";
    return cents % 100 === 0 ? `${sign}$${Math.round(cents / 100)}` : `${sign}$${(cents / 100).toFixed(2)}`;
  }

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
    root?.V9AuthBoot?.clearWarmStats?.();
    V9.AuthBoot?.clearWarmStats?.();
  }

  function dispatchBudgetChanged(budget) {
    try {
      if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") {
        root.dispatchEvent(new CustomEvent("v9-budget-changed", { detail: { budget } }));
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

  function estimateWindowCalls(w, spent, pacerApi) {
    const raw = w.call_count ?? w.calls ?? w.estimated_calls ?? w.active_calls ?? pacerApi.call_count ?? pacerApi.calls;
    if (raw != null && Number.isFinite(Number(raw))) {
      const c = Math.max(0, Math.round(Number(raw)));
      return `${c} ${c === 1 ? "call" : "calls"}`;
    }
    if (Array.isArray(w.series) && w.series.length > 1) {
      let drops = 0;
      for (let i = 1; i < w.series.length; i += 1) {
        if (Number(w.series[i]?.remaining_usd) < Number(w.series[i - 1]?.remaining_usd) - 0.0001) drops += 1;
      }
      if (drops > 0) return `~${drops} ${drops === 1 ? "call" : "calls"}`;
    }
    return spent > 0 ? "Active spend" : "0 calls";
  }

  function isCapLatched(b) {
    if (!b || typeof b !== "object" || b.configured === false) return false;
    const st = String(b.state || "").trim();
    if (/^(not\s*configured|unconfigured)$/i.test(st)) return false;
    return Boolean(b.spend_cap_reached || /cap.?reached/i.test(st));
  }

  function isZeroRollingMonthlyCap(gab, w5, w7) {
    if (!isCapLatched(gab)) return false;
    const latch = gab.spend_cap_latch && typeof gab.spend_cap_latch === "object" ? gab.spend_cap_latch : null;
    const scope = String(latch?.scope || "").trim().toLowerCase();
    if (scope && scope !== "monthly") return false;
    const rst = String(latch?.reset_time || "").trim(), rstMs = rst ? Date.parse(rst) : NaN;
    if (Number.isFinite(rstMs) && rstMs <= Date.now()) return false;
    const hasMonthlyTxt = /monthly/i.test(`${latch?.reason || ""} ${gab.cap_reset_label || ""} ${gab.spend_cap_reason || ""}`);
    const hasLiveReset = Number.isFinite(rstMs) && rstMs > Date.now();
    if (!(scope === "monthly" || hasMonthlyTxt || hasLiveReset)) return false;
    const g5 = gab.windows?.["5h"]?.spent_usd, g7 = gab.windows?.["7d"]?.spent_usd;
    if ((g5 != null && (!Number.isFinite(Number(g5)) || Number(g5) < 0)) || (g7 != null && (!Number.isFinite(Number(g7)) || Number(g7) < 0))) return false;
    const r5 = w5?.spent ?? g5, r7 = w7?.spent ?? g7;
    const n5 = r5 == null ? 0 : (typeof r5 === "boolean" || r5 === "" ? NaN : Number(r5));
    const n7 = r7 == null ? 0 : (typeof r7 === "boolean" || r7 === "" ? NaN : Number(r7));
    if (!Number.isFinite(n5) || !Number.isFinite(n7) || n5 < 0 || n7 < 0) return false;
    const s5 = Math.round(n5 * 100) / 100, s7 = Math.round(n7 * 100) / 100;
    return Number.isFinite(s5) && s5 === 0 && Number.isFinite(s7) && s7 === 0;
  }

  function formatCapResetLabel(raw) {
    const txt = String(raw || "").trim();
    if (!txt) return "";
    const ms = Date.parse(txt);
    if (!Number.isFinite(ms)) return txt;
    try {
      return new Intl.DateTimeFormat("en-US", {
        timeZone: "America/Los_Angeles", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short",
      }).format(new Date(ms));
    } catch (_err) {
      return txt;
    }
  }

  function readWindowMetrics(b, winKey, bundle) {
    const budget = b && typeof b === "object" ? b : {};
    const w = (budget.windows && budget.windows[winKey]) || {};
    const pacerApi = bundle?.quota_and_pools?.pacer_summary?.api?.[winKey] || {};
    const limit = Number.isFinite(Number(w.limit_usd)) && Number(w.limit_usd) >= 0 ? Number(w.limit_usd) : readWindowLimit(budget, winKey);
    const spentRaw = Number(w.spent_usd ?? pacerApi.spent_usd ?? 0);
    const spent = Number.isFinite(spentRaw) && spentRaw >= 0 ? Math.round(spentRaw * 100) / 100 : 0;
    const remRaw = w.headroom_usd != null ? Number(w.headroom_usd) : (w.remaining_usd != null ? Number(w.remaining_usd) : limit - spent);
    const rem = Number.isFinite(remRaw) ? Math.max(0, Math.round(remRaw * 100) / 100) : Math.max(0, Math.round((limit - spent) * 100) / 100);
    const over = spent > limit ? Math.round((spent - limit) * 100) / 100 : 0;
    const pctUsed = limit > 0 ? Math.min(100, Math.max(0, Math.round((spent / limit) * 1000) / 10)) : (spent > 0 ? 100 : 0);
    const capLatched = isCapLatched(budget);
    const headroomOk = capLatched ? false : (w.headroom_ok !== undefined ? Boolean(w.headroom_ok) : (limit <= 0 ? spent <= 0 : spent < limit));
    const state = capLatched || (limit > 0 && spent >= limit) || (limit <= 0 && spent > 0) ? "fault" : (!headroomOk || pctUsed >= 80 ? "warn" : "nominal");
    return { limit, spent, rem, over, pctUsed, headroomOk, state, callsText: estimateWindowCalls(w, spent, pacerApi) };
  }

  function resolveBudgetPill(b, w5, w7) {
    const budget = b && typeof b === "object" ? b : {};
    const m5 = w5 || {}, m7 = w7 || {};
    const raw = String(budget.state || "").trim(), up = raw.toUpperCase();
    const uncfg = /^(not\s*configured|unconfigured)$/i.test(raw) || budget.configured === false;
    if (!uncfg && isZeroRollingMonthlyCap(budget, w5, w7)) {
      return { state: "crit", label: "Monthly Cap" };
    }
    if (!uncfg && (budget.spend_cap_reached || /cap.?reached/i.test(raw))) {
      return { state: "crit", label: "0% Cap Reached" };
    }
    if (up === "OVER" || up === "BLOCKED" || up === "BUDGET_LOW" || (!uncfg && (m5.over > 0 || m7.over > 0 || m5.state === "fault" || m7.state === "fault"))) {
      return { state: "crit", label: up === "BLOCKED" ? "BLOCKED" : "OVER" };
    }
    if (up === "WARN" || up === "CAUTION" || up === "LOW HEADROOM" || (!uncfg && (m5.headroomOk === false || m7.headroomOk === false))) {
      return { state: "warn", label: up === "WARN" || up === "CAUTION" ? up : "LOW HEADROOM" };
    }
    if (uncfg) return { state: "nominal", label: "Not Configured" };
    return { state: "nominal", label: raw || "OK" };
  }

  function resolveCatalogMeta(bundle, b, pill) {
    const bun = bundle && typeof bundle === "object" ? bundle : {};
    const budget = b && typeof b === "object" ? b : {};
    const p = pill && typeof pill === "object" ? pill : { state: "nominal", label: "OK" };
    const pc = bun.pricing_catalog && typeof bun.pricing_catalog === "object" ? bun.pricing_catalog : {};
    const sync = bun.catalog_sync && typeof bun.catalog_sync === "object" ? bun.catalog_sync : null;
    const drift = (bun.model_drift_status && typeof bun.model_drift_status === "object" ? bun.model_drift_status : bun.billing_comparison?.drift_status) || {};
    const ver = String(budget.catalog_version || pc.catalog_version || pc.version || sync?.local_version || "").trim();
    const rev = pc.catalog_revision ?? sync?.effective_revision ?? sync?.bundled_revision ?? null;
    const dCount = Number(drift.drift_count || 0), dStat = String(drift.status || "").trim().toUpperCase();
    const bookTxt = ver ? `Price Book ${ver}${rev != null ? ` (rev ${rev})` : ""}` : (rev != null ? `Price Book rev ${rev}` : "Bundled Price Book");
    const capLatched = isCapLatched(budget) || (budget.configured !== false && /cap.?reached|monthly\s*cap/i.test(String(p.label || "")));
    const resetLabel = capLatched ? formatCapResetLabel(budget.spend_cap_latch?.reset_time || budget.reset_time || bun.quota_summary?.api_cap_reset_time) : "";
    const capTxt = resetLabel ? `Upstream 429 Cap Reached · Resets ${resetLabel}` : "Upstream 429 Cap Reached";
    const govTxt = budget.configured === false
      ? "API key not configured"
      : (capLatched ? capTxt : (budget.min_headroom_usd != null ? `Min headroom ${fmtUsd(budget.min_headroom_usd)}` : `Governor ${p.label}`));
    const footTxt = [bookTxt, govTxt].filter(Boolean).join(" · ");
    const btnLabel = dStat === "DRIFT_DETECTED" && dCount > 0 ? `Price Book · ${dCount} drift` : (ver ? `Price Book (${ver})` : "Price Book");
    const syncPayload = sync || {
      effective_revision: rev || 1, upstream_revision: rev || 1, local_version: ver || undefined,
      diff: { revision_from: rev || 1, revision_to: rev || 1, updated_at: ver || "bundled", summary_lines: [footTxt] },
    };
    return { btnLabel, footTxt, syncPayload };
  }

  function renderWindowCardHtml(label, m) {
    const pctRound = Math.round(m.pctUsed), remTxt = m.over > 0 ? `${fmtUsd(m.over)} over` : `${fmtUsd(m.rem)} left`;
    return `<div class="v9-api-gov-cell" data-state="${esc(m.state)}"><div class="va-kpi-gauge-head"><span class="va-kpi-gauge-label">${esc(label)}</span><span class="v9-kpi-head-pill">${esc(pctRound)}% used</span></div><div class="va-kpi-gauge-val">${esc(fmtUsd(m.spent))} / ${esc(fmtUsd(m.limit))}</div><div class="va-kpi-gauge-track" role="progressbar" aria-valuenow="${pctRound}" aria-valuemin="0" aria-valuemax="100" aria-label="${esc(label)} spend"><div class="va-kpi-gauge-fill v9-api-gov-fill" data-state="${esc(m.state)}" style="inline-size:${m.pctUsed.toFixed(1)}%"></div></div><div class="va-kpi-gauge-stats v9-kpi-foot"><span>${esc(remTxt)}</span><span>${esc(m.callsText)}</span></div></div>`;
  }

  function bindBudgetCardActions(bodyEl) {
    const onAction = (id, el) => {
      if (id === "v9ApiEditLimitsBtn") openDialog({ budget: activeBudgetRef, triggerEl: el || null });
      else if (id === "v9ApiPriceBookBtn") V9.CatalogBanner?.openDiffModal?.(activeSyncRef);
    };
    ["v9ApiEditLimitsBtn", "v9ApiPriceBookBtn"].forEach((id) => {
      const btn = getEl(id);
      if (btn && !boundBtns?.has(btn) && typeof btn.addEventListener === "function") {
        boundBtns?.add(btn);
        btn.addEventListener("click", () => onAction(id, btn));
      }
    });
    if (!boundBtns?.has(bodyEl) && typeof bodyEl.addEventListener === "function") {
      boundBtns?.add(bodyEl);
      bodyEl.addEventListener("click", (ev) => {
        const hit = ev?.target?.closest ? ev.target.closest("#v9ApiEditLimitsBtn, #v9ApiPriceBookBtn") : ev?.target;
        const id = hit && hit.id;
        if ((id === "v9ApiEditLimitsBtn" || id === "v9ApiPriceBookBtn") && !boundBtns?.has(hit)) onAction(id, hit);
      });
    }
  }

  function renderApiBudgetCard(bundle) {
    const cardEl = getEl("v9ApiBudgetCard"), bodyEl = getEl("v9ApiBudgetBody");
    if (!cardEl || !bodyEl || !bundle || typeof bundle !== "object") return;
    const b = bundle.gemini_api_budget && typeof bundle.gemini_api_budget === "object"
      ? bundle.gemini_api_budget
      : (V9.state?.demoMode && typeof V9.DemoQuota?.buildDemoBudget === "function" ? V9.DemoQuota.buildDemoBudget(bundle) : {});
    const w5 = readWindowMetrics(b, "5h", bundle), w7 = readWindowMetrics(b, "7d", bundle);
    const pill = resolveBudgetPill(b, w5, w7), cat = resolveCatalogMeta(bundle, b, pill);
    activeBudgetRef = b;
    activeSyncRef = cat.syncPayload;
    const subEl = getEl("v9ApiBudgetSub"), footEl = getEl("v9ApiBudgetFoot");
    if (subEl) {
      const sumTxt = `5h ${fmtUsd(w5.spent)}/${fmtUsd(w5.limit)} · 7d ${fmtUsd(w7.spent)}/${fmtUsd(w7.limit)}`;
      subEl.innerHTML = `<span class="v9-billing-span v9-mono-num">${esc(sumTxt)}</span> <span class="va-pill" data-variant="status" data-state="${esc(pill.state)}">${esc(pill.label)}</span>`;
    }
    const priceBtn = typeof V9.CatalogBanner?.openDiffModal === "function"
      ? `<button type="button" id="v9ApiPriceBookBtn" class="va-btn v9-nav-btn">${esc(cat.btnLabel)}</button>` : "";
    bodyEl.innerHTML = `<div class="v9-api-gov-strip">${renderWindowCardHtml("5h Window", w5)}${renderWindowCardHtml("7d Weekly", w7)}</div><div class="v9-budget-actions"><button type="button" id="v9ApiEditLimitsBtn" class="va-btn v9-nav-btn">Edit Limits</button>${priceBtn}</div>`;
    bindBudgetCardActions(bodyEl);
    if (footEl) footEl.textContent = cat.footTxt;
  }

  if (typeof root.addEventListener === "function" && !V9._v9ApiBudgetListenersBound) {
    V9._v9ApiBudgetListenersBound = true;
    root.addEventListener("v9-budget-changed", () => {
      if (V9.state?.bundle && getEl("v9ApiBudgetCard") && getEl("v9ApiBudgetBody")) renderApiBudgetCard(V9.state.bundle);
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
  V9.ApiBudget = {
    render: renderApiBudgetCard,
    renderApiBudgetCard,
    readWindowMetrics,
    resolveBudgetPill,
    resolveCatalogMeta,
    isZeroRollingMonthlyCap,
  };
})();
