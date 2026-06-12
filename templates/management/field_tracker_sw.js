/*
 * CCMIS Field Tracker service worker — v{{ tracker_version }}
 *
 * Strategy: NETWORK-FIRST for every GET. The cache is only a fallback for
 * when the device is actually offline, so backend/frontend deploys are
 * always picked up on the next online load (no stale-app problem).
 * Non-GET requests (sync POSTs) are never intercepted.
 */
'use strict';

const VERSION = '{{ tracker_version }}';
const CACHE = 'ccmis-field-' + VERSION;
const PAGE_URL = '{% url "management:field-tracker" %}';

/* Best-effort precache so the app works offline even if some resources
 * were never fetched while online. Failures are ignored (e.g. CDN down). */
const PRECACHE = [
  PAGE_URL,
  'https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css',
  'https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css',
  'https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js',
];

self.addEventListener('install', (event) => {
  self.skipWaiting(); // new worker takes over immediately
  event.waitUntil(
    caches.open(CACHE).then((cache) =>
      Promise.allSettled(PRECACHE.map((url) => cache.add(url)))
    )
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      // Delete every cache from previous versions.
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((k) => k.startsWith('ccmis-field-') && k !== CACHE)
          .map((k) => caches.delete(k))
      );
      await self.clients.claim(); // control open pages without reload
    })()
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return; // sync POSTs go straight to network
  const url = new URL(req.url);
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return; // e.g. chrome-extension://
  if (url.pathname.endsWith('/sw.js')) return; // never cache the worker
  event.respondWith(networkFirst(req));
});

async function networkFirst(req) {
  const cache = await caches.open(CACHE);
  try {
    const fresh = await fetch(req);
    // Cache successful (or opaque CDN) responses for offline fallback.
    if (fresh && (fresh.ok || fresh.type === 'opaque')) {
      cache.put(req, fresh.clone());
    }
    return fresh;
  } catch (err) {
    const cached = await cache.match(req);
    if (cached) return cached;
    // Offline navigation fallback: serve the cached tracker page.
    if (req.mode === 'navigate') {
      const page = await cache.match(PAGE_URL);
      if (page) return page;
    }
    throw err;
  }
}
