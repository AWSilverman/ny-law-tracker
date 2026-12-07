// Offline support for the home-screen app.
// Pages: try the network first (so a new weekly digest shows up), fall back to the saved copy after
// four seconds or when offline. Icons and the manifest: saved copy first.
const CACHE = "ny-law-tracker-v1";
const CORE = ["./", "./index.html", "./legislation.html", "./archive.html",
              "./manifest.webmanifest", "./icons/icon-192.png", "./icons/apple-touch-icon.png"];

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
  if (req.method !== "GET" || new URL(req.url).origin !== self.location.origin) return;

  if (req.mode === "navigate" || req.destination === "document") {
    const network = fetch(req).then((res) => save(req, res));
    event.respondWith(
      Promise.race([network, timeout(4000)])
        .catch(() => caches.match(req).then((hit) => hit || network))
        .catch(() => caches.match("./index.html"))
    );
    event.waitUntil(network.catch(() => null));
    return;
  }

  event.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((res) => save(req, res))));
});
