// Service worker: caches the player app shell so a browser player can reload/reboot while the
// server is unreachable. Only active in secure contexts (HTTPS or localhost). Media assets are
// stored in IndexedDB by the player itself, not here.
const SHELL = "signmaster-shell-v1";
const FILES = ["./", "index.html", "player.js", "player.css", "fonts/fonts.css"];
const sw = self as unknown as ServiceWorkerGlobalScope;

sw.addEventListener("install", (e: ExtendableEvent) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)).then(() => sw.skipWaiting()));
});
sw.addEventListener("activate", (e: ExtendableEvent) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))).then(() => sw.clients.claim()));
});
sw.addEventListener("fetch", (e: FetchEvent) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.indexOf("/api/") >= 0) return;
  // network-first for the shell (picks up updates), cache fallback when offline
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request, { ignoreSearch: true }).then((r) => r || caches.match("index.html")) as Promise<Response>));
});
