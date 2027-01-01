/* On-demand loader for the depersonalized demo snapshot (~13.9 MB).
 * Keeps live authenticated /web boot fast by deferring snapshot fetch until Demo Mode is entered.
 */
(function (root) {
  "use strict";

  var V9 = (root.V9 = root.V9 || {});
  var AgyV9 = (root.AgyV9 = root.AgyV9 || {});
  var DEFAULT_VERSION = "5.6.6";
  var SCRIPT_SELECTOR = 'script[data-v9-demo-loader="1"]';
  var loadPromise = null;

  function isNonEmptyObject(value) {
    return Boolean(value && typeof value === "object" && Object.keys(value).length > 0);
  }

  function hasSnapshotData() {
    if (isNonEmptyObject(root.DEMO_SNAPSHOT)) return true;
    var agySnap = root.AgyDemoSnapshot;
    return Boolean(agySnap && isNonEmptyObject(agySnap.bundles));
  }

  function resolveAppVersion() {
    if (root.V9AuthBoot && root.V9AuthBoot.APP_VERSION) {
      return String(root.V9AuthBoot.APP_VERSION);
    }
    if (typeof document !== "undefined" && document && typeof document.querySelector === "function") {
      var studioScript = document.querySelector('script[src*="v9_studio_js"]');
      var src = studioScript ? (studioScript.getAttribute("src") || studioScript.src || "") : "";
      var match = String(src).match(/[?&]v=([^&]+)/);
      if (match && match[1]) return match[1];
    }
    return DEFAULT_VERSION;
  }

  function resolveDemoSnapshotSrc() {
    var appVersion = encodeURIComponent(resolveAppVersion());
    var loc = root.location || {};
    var hostname = String(loc.hostname || "");
    var pathname = String(loc.pathname || "");
    var isStaticShowcase = Boolean(
      root.AGY_STATIC_SHOWCASE ||
      /(?:\.github\.io)$/i.test(hostname) ||
      /\/demo\/(?:index\.html)?$/i.test(pathname)
    );
    if (isStaticShowcase) {
      var prefix = /\/demo\//i.test(pathname) ? "../" : "./";
      return prefix + "demo_snapshot.js?v=" + appVersion;
    }
    var basePath = root.V9AuthBoot && typeof root.V9AuthBoot.getBasePath === "function"
      ? root.V9AuthBoot.getBasePath()
      : "";
    return basePath + "/web/demo_snapshot.js?v=" + appVersion;
  }

  function attachScriptListeners(script, onLoad, onError) {
    if (typeof script.addEventListener === "function") {
      script.addEventListener("load", onLoad, { once: true });
      script.addEventListener("error", onError, { once: true });
      return;
    }
    var prevLoad = script.onload;
    var prevError = script.onerror;
    script.onload = function (ev) { if (typeof prevLoad === "function") prevLoad.call(this, ev); onLoad(ev); };
    script.onerror = function (ev) { if (typeof prevError === "function") prevError.call(this, ev); onError(ev); };
  }

  function findReusableScript(src) {
    var nodes = typeof document.querySelectorAll === "function"
      ? document.querySelectorAll(SCRIPT_SELECTOR)
      : (typeof document.querySelector === "function" ? [document.querySelector(SCRIPT_SELECTOR)] : []);
    for (var i = 0; i < nodes.length; i += 1) {
      var node = nodes[i];
      if (!node) continue;
      var nodeSrc = typeof node.getAttribute === "function" ? node.getAttribute("src") : node.src;
      if (nodeSrc === src || node.src === src) return node;
    }
    return null;
  }

  function ensureDemoSnapshotLoaded() {
    if (hasSnapshotData()) return Promise.resolve(true);
    if (loadPromise) return loadPromise;
    if (typeof document === "undefined" || !document || !document.head || typeof document.createElement !== "function") {
      return Promise.resolve(hasSnapshotData());
    }

    var src = resolveDemoSnapshotSrc();
    loadPromise = new Promise(function (resolve, reject) {
      var settled = false;
      var timerId = null;
      var existing = findReusableScript(src);
      if (existing && typeof existing.getAttribute === "function" && existing.getAttribute("data-v9-demo-status") === "error") {
        if (existing.parentNode) existing.parentNode.removeChild(existing);
        existing = null;
      }

      var script = existing || document.createElement("script");
      if (!existing) {
        script.src = src;
        script.async = true;
        if (typeof script.setAttribute === "function") {
          script.setAttribute("fetchpriority", "low");
          script.setAttribute("data-v9-demo-loader", "1");
        }
      }

      function clearLoadTimer() {
        if (timerId === null) return;
        var clearFn = typeof clearTimeout === "function" ? clearTimeout : root.clearTimeout;
        if (typeof clearFn === "function") clearFn(timerId);
        timerId = null;
      }

      function handleLoad() {
        if (settled) return;
        settled = true;
        clearLoadTimer();
        if (hasSnapshotData()) {
          if (typeof script.setAttribute === "function") script.setAttribute("data-v9-demo-status", "loaded");
          resolve(true);
          return;
        }
        if (typeof script.setAttribute === "function") script.setAttribute("data-v9-demo-status", "error");
        if (script.parentNode) script.parentNode.removeChild(script);
        loadPromise = null;
        resolve(false);
      }

      function handleError() {
        if (settled) return;
        settled = true;
        clearLoadTimer();
        loadPromise = null;
        if (typeof script.setAttribute === "function") script.setAttribute("data-v9-demo-status", "error");
        if (script.parentNode) script.parentNode.removeChild(script);
        reject(new Error("Demo snapshot failed to load"));
      }

      attachScriptListeners(script, handleLoad, handleError);
      var setFn = typeof setTimeout === "function" ? setTimeout : root.setTimeout;
      if (typeof setFn === "function") timerId = setFn(handleError, 20000);
      if (!existing) document.head.appendChild(script);
    });
    return loadPromise;
  }

  V9.ensureDemoSnapshotLoaded = ensureDemoSnapshotLoaded;
  AgyV9.ensureDemoSnapshotLoaded = ensureDemoSnapshotLoaded;
})(typeof globalThis !== "undefined" ? globalThis : window);
