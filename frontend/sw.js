// Service worker: caches the app shell so Smart Swap opens instantly and works
// offline (demo mode). API calls are never cached - they are user-specific.
const CACHE = "smartswap-v2";
const SHELL = ["./", "./index.html", "./styles.css", "./app.js", "./api.js", "./auth.js", "./demo-data.js", "./manifest.webmanifest", "./icons/icon.svg"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  // Only the app shell is cached. API calls (same origin when the site is served
  // by API Gateway) must never be cached: they are personal and change.
  const file = url.pathname.split("/").pop() || "index.html";
  const isShell = SHELL.some((s) => s.endsWith("/" + file) || s === "./" + file) || url.pathname.endsWith("/");
  if (e.request.method !== "GET" || url.origin !== self.location.origin || !isShell || file === "config.js") return;
  // network first, cache fallback: deployments show up immediately
  e.respondWith(
    fetch(e.request)
      .then((res) => {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(e.request, copy));
        return res;
      })
      .catch(() => caches.match(e.request))
  );
});
