const CACHE_NAME = "agy-nexus-v4.4.0";
const SHELL_ASSETS = [
  /* AGY_SW_ASSETS_START */
  "/web/v9/dist/v9_studio_css.fea2564d.min.css?v=4.4.0",
  "/web/v9/dist/v9_auth_boot.a1ba048a.min.js?v=4.4.0",
  "/web/v9/dist/v9_vendor.6e33bb74.min.js?v=4.4.0",
  "/web/v9/dist/v9_gallery_tools.cc494492.min.js?v=4.4.0",
  "/web/v9/dist/v9_studio_js.71fa0d35.min.js?v=4.4.0",
  "/web/demo_snapshot.js?v=4.4.0",
  "/web/gallery_page.css?v=4.4.0",
  "/web/gallery_page.js?v=4.4.0",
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
  "v9/dist/v9_studio_css.fea2564d.min.css",
  "v9/dist/v9_auth_boot.a1ba048a.min.js",
  "v9/dist/v9_vendor.6e33bb74.min.js",
  "v9/dist/v9_gallery_tools.cc494492.min.js",
  "v9/dist/v9_studio_js.71fa0d35.min.js",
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

function isCacheableShellAsset(url, req) {
  if (url.origin !== self.location.origin || url.pathname.includes("/web/api/") || req.headers.has("X-Nexus-Passphrase")) return false;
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
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (!isCacheableShellAsset(url, req)) return;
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
