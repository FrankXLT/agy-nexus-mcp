const CACHE_NAME = "agy-nexus-v5.2.1";
const SHELL_ASSETS = [
  /* AGY_SW_ASSETS_START */
  "/web/v9/dist/v9_studio_css.9f963af2.min.css?v=5.2.1",
  "/web/v9/dist/v9_auth_boot.3c951c4a.min.js?v=5.2.1",
  "/web/v9/dist/v9_vendor.6e33bb74.min.js?v=5.2.1",
  "/web/v9/dist/v9_gallery_tools.cc494492.min.js?v=5.2.1",
  "/web/v9/dist/v9_studio_js.158a845e.min.js?v=5.2.1",
  "/web/demo_snapshot.js?v=5.2.1",
  "/web/gallery_page.css?v=5.2.1",
  "/web/gallery_page.js?v=5.2.1",
  "/web/manifest.webmanifest",
  "/web/icon.svg",
  "/web/icon-192.png",
  "/web/icon-512.png",
  "/web/demo_thumb_desktop.png",
  "/web/demo_thumb_workspace.png",
  "/web/demo_thumb_foldable.png",
  "/web/demo_thumb_mobile.png",
  "/web/demo_thumb_health.png",
  /* AGY_SW_ASSETS_END */
];
const SHELL_NAMES = new Set([
  /* AGY_SW_NAMES_START */
  "v9/dist/v9_studio_css.9f963af2.min.css",
  "v9/dist/v9_auth_boot.3c951c4a.min.js",
  "v9/dist/v9_vendor.6e33bb74.min.js",
  "v9/dist/v9_gallery_tools.cc494492.min.js",
  "v9/dist/v9_studio_js.158a845e.min.js",
  "demo_snapshot.js",
  "gallery_page.css",
  "gallery_page.js",
  "manifest.webmanifest",
  "icon.svg",
  "icon-192.png",
  "icon-512.png",
  "demo_thumb_desktop.png",
  "demo_thumb_workspace.png",
  "demo_thumb_foldable.png",
  "demo_thumb_mobile.png",
  "demo_thumb_health.png",
  /* AGY_SW_NAMES_END */
]);
const IMMUTABLE_DIST_RE = /(?:^|\/)v9\/dist\/.+\.[0-9a-f]{8}\.min\.(?:js|css)$/i;
const ALLOWED_LEASE_DURATIONS = new Set([1, 2, 4, 8, 12]);
const NETWORK_ONLY_HTML_PATHS = new Set([
  "/web", "/web/", "/web/index.html",
  "/web/v9", "/web/v9/", "/web/v9/index.html",
  "/web/approve", "/web/approve/", "/web/approve.html",
]);

function getAcceptHeader(req) {
  if (!req || !req.headers || typeof req.headers.get !== "function") return "";
  return String(req.headers.get("accept") || req.headers.get("Accept") || "").toLowerCase();
}

function isNetworkOnlyRequest(req, url) {
  if (!req || (req.method && req.method !== "GET")) return true;
  if (req.mode === "navigate" || req.destination === "document") return true;
  if (getAcceptHeader(req).includes("text/html")) return true;
  if (!url) return true;
  const pn = url.pathname || "";
  if (pn.includes("/web/api/") || NETWORK_ONLY_HTML_PATHS.has(pn)) return true;
  const webIdx = pn.indexOf("/web");
  return webIdx !== -1 && NETWORK_ONLY_HTML_PATHS.has(pn.slice(webIdx));
}

function isCacheableShellAsset(url, req) {
  if (isNetworkOnlyRequest(req, url) || url.origin !== self.location.origin || req.headers?.has?.("X-Nexus-Passphrase")) return false;
  const webIdx = url.pathname.indexOf("/web/");
  if (webIdx === -1) return false;
  return SHELL_NAMES.has(url.pathname.slice(webIdx + 5));
}

function canonicalCacheKey(url) {
  const webIdx = url.pathname.indexOf("/web/");
  if (webIdx === -1) return url.href;
  return new URL(`${url.pathname.slice(webIdx)}${url.search || ""}`, self.location.origin).href;
}

self.addEventListener("install", (event) => {
  self.skipWaiting();
  const swPath = (self.location && self.location.pathname) || "/web/sw.js";
  const webBase = swPath.replace(/\/sw\.js$/, "") || "/web";
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.allSettled(
        SHELL_ASSETS.map((asset) => {
          const fetchUrl = new URL(`${webBase}${asset.slice(4)}`, self.location.origin).href;
          const canonUrl = new URL(asset, self.location.origin).href;
          return fetch(fetchUrl).then((resp) => (resp && resp.status === 200 ? cache.put(canonUrl, resp) : undefined));
        })
      )
    )
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (!req || req.method !== "GET" || req.mode === "navigate" || req.destination === "document") return;
  if (getAcceptHeader(req).includes("text/html")) return;
  let url;
  try {
    url = new URL(req.url);
  } catch (_e) {
    return;
  }
  if (isNetworkOnlyRequest(req, url) || !isCacheableShellAsset(url, req)) return;
  const cacheKey = canonicalCacheKey(url);
  if (IMMUTABLE_DIST_RE.test(url.pathname)) {
    event.respondWith(
      caches.match(cacheKey).then((cached) => cached || fetch(req).then((resp) => {
        if (resp && resp.status === 200) {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(cacheKey, copy)).catch(() => {});
        }
        return resp;
      }))
    );
    return;
  }
  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.status === 200) {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(cacheKey, copy)).catch(() => {});
        }
        return resp;
      })
      .catch(() => caches.match(cacheKey))
  );
});

function getWebBase() {
  const swPath = (self.location && self.location.pathname) || "/web/sw.js";
  return swPath.replace(/\/sw\.js$/, "") || "/web";
}

function resolveDefaultDuration(data) {
  const raw = data && typeof data.default_duration_hours !== "boolean" ? Number(data.default_duration_hours) : NaN;
  return ALLOWED_LEASE_DURATIONS.has(raw) ? raw : 4;
}

function resolveSafeTargetUrl(data) {
  const webBase = getWebBase();
  const reqId = data && data.request_id ? String(data.request_id) : "";
  if (reqId) return webBase + "/approve?lease_request=" + encodeURIComponent(reqId);
  const raw = data && typeof data.url === "string" ? data.url.trim() : "";
  if (!raw) return webBase;
  try {
    const parsed = new URL(raw, self.location.origin);
    if (parsed.origin === self.location.origin) {
      let pn = parsed.pathname;
      if (pn === "/web" || pn.startsWith("/web/")) pn = webBase + pn.slice(4);
      return pn + parsed.search + parsed.hash;
    }
  } catch (_e) {}
  return webBase;
}

async function focusOrOpenWindow(targetUrl, msg) {
  const webBase = getWebBase();
  const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const webClient = list.find((c) => {
    try {
      const u = new URL(c.url);
      return u.origin === self.location.origin && (u.pathname === webBase || u.pathname.startsWith(webBase + "/") || u.pathname.startsWith("/web"));
    } catch (_e) {
      return false;
    }
  });
  if (webClient) {
    if (typeof webClient.focus === "function") await webClient.focus().catch(() => {});
    if (msg && typeof webClient.postMessage === "function") webClient.postMessage(msg);
    return webClient;
  }
  if (typeof self.clients.openWindow === "function") {
    const opened = await self.clients.openWindow(targetUrl);
    if (opened && msg && typeof opened.postMessage === "function") opened.postMessage(msg);
    return opened;
  }
  return null;
}

self.addEventListener("push", (event) => {
  const webBase = getWebBase();
  let payload = {};
  try {
    payload = event.data ? event.data.json() : {};
  } catch (_e) {
    let txt = "";
    try { txt = event.data ? event.data.text() : ""; } catch (_e2) {}
    payload = { title: "AGY-Nexus", body: txt };
  }
  if (!payload || typeof payload !== "object") payload = {};
  const data = (payload.data && typeof payload.data === "object") ? payload.data : payload;
  const isLease = (data.event || payload.event) === "lease_approval";
  const title = String(payload.title || (isLease ? "Remote Lease Request" : "AGY-Nexus"));
  const body = String(
    payload.body || (isLease ? [data.caller_project, data.session_title, data.match_code ? "Code: " + data.match_code : ""].filter(Boolean).join(" | ") : "")
  );
  const options = {
    body,
    icon: webBase + "/icon-192.png",
    badge: webBase + "/icon-192.png",
    tag: data.tag || payload.tag || ("nexus-" + (data.request_id || data.notice_id || data.event || payload.event || "notice")),
    requireInteraction: isLease,
    data: payload.data || payload,
  };
  if (isLease) {
    const dur = resolveDefaultDuration(data);
    options.actions = data.standing === true
      ? [{ action: "approve_standing", title: "Approve Standing" }, { action: "deny", title: "Deny" }]
      : [{ action: "approve_" + dur + "h", title: "Approve (" + dur + "h)" }, { action: "deny", title: "Deny" }];
  }
  event.waitUntil(self.registration.showNotification(title, options));
});

function buildLeaseActionBody(action, data) {
  if (action === "deny") return { action: "deny" };
  if (action === "approve_standing") return { action: "approve", scope: "read_only", standing: true };
  const m = /^approve_(\d+)h$/.exec(action);
  if (!m && action !== "approve_default") return null;
  const parsed = m ? Number(m[1]) : 0;
  const dur = parsed > 0 ? parsed : resolveDefaultDuration(data);
  const body = { action: "approve", duration_hours: dur };
  if (data && data.standing === true) body.standing = false;
  const rawRev = data && typeof data.default_revisit_seconds !== "boolean" && data.default_revisit_seconds !== "" && data.default_revisit_seconds != null
    ? Number(data.default_revisit_seconds)
    : NaN;
  if (Number.isInteger(rawRev) && rawRev > 0) body.revisit_seconds = Math.min(rawRev, dur * 3600);
  return body;
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const webBase = getWebBase();
  const action = event.action || "";
  const data = (event.notification && event.notification.data && typeof event.notification.data === "object") ? event.notification.data : {};
  const targetUrl = resolveSafeTargetUrl(data);
  event.waitUntil((async () => {
    const reqBody = data.request_id ? buildLeaseActionBody(action, data) : null;
    if (reqBody) {
      let ok = false;
      try {
        const resp = await fetch(webBase + "/api/leases/requests/" + encodeURIComponent(data.request_id) + "/respond", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(reqBody),
        });
        ok = Boolean(resp && resp.ok);
      } catch (_e) {
        ok = false;
      }
      if (ok) {
        const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
        const msg = { type: "nexus:lease_resolved", request_id: data.request_id, status: action === "deny" ? "DENIED" : "APPROVED" };
        list.forEach((c) => { if (typeof c.postMessage === "function") c.postMessage(msg); });
        return;
      }
      await focusOrOpenWindow(targetUrl, { type: "nexus:open_lease_request", request_id: data.request_id, payload: data });
      return;
    }
    await focusOrOpenWindow(targetUrl, { type: "nexus:notification_click", payload: data });
  })());
});

