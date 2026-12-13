// Offline support for the home-screen app.
// Pages and the search index: try the network first (so a new weekly digest shows up), fall back to
// the saved copy after four seconds or when offline. Icons, scripts and the manifest: saved copy first.
const CACHE = "ny-law-tracker-v2";
const CORE = ["./", "./index.html", "./decisions.html", "./legislation.html", "./archive.html", "./search.html",
              "./search.js", "./search-index.json", "./manifest.webmanifest", "./icons/icon-192.png",
              "./icons/apple-touch-icon.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(CORE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

function save(request, response) {
  if (response && response.ok) {
    const copy = response.clone();
    caches.open(CACHE).then((c) => c.put(request, copy));
  }
  return response;
}

function timeout(ms) {
  return new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), ms));
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;

  const fresh = req.mode === "navigate" || req.destination === "document" || url.pathname.endsWith(".json");
  if (fresh) {
    const network = fetch(req).then((res) => save(req, res));
    event.respondWith(
      Promise.race([network, timeout(4000)])
        .catch(() => caches.match(req, {ignoreSearch: true}).then((hit) => hit || network))
        .catch(() => caches.match("./index.html"))
    );
    event.waitUntil(network.catch(() => null));
    return;
  }

  event.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((res) => save(req, res))));
});
