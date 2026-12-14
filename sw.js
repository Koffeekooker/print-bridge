// Service worker: offline app shell + receiving files shared from other apps.
// Bump VERSION whenever app files change.
const VERSION = 'printbridge-v1';
const APP_FILES = ['./', './index.html', './app.js', './manifest.webmanifest',
                   './icons/icon-192.png', './icons/icon-512.png', './icons/icon-maskable-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(APP_FILES)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== VERSION && k !== 'printbridge-shared').map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  // Android "Share" -> POST with the file; keep it and open the app
  if (e.request.method === 'POST' && url.pathname.endsWith('/share-target')) {
    e.respondWith((async () => {
      const file = (await e.request.formData()).get('file');
      if (file) {
        await (await caches.open('printbridge-shared')).put('shared-file',
          new Response(file, { headers: { 'X-File-Name': encodeURIComponent(file.name || 'geteilt.stl') } }));
      }
      return Response.redirect(new URL('./?shared=1', self.registration.scope).href, 303);
    })());
    return;
  }
  // Only our own app files come from the cache. Requests to the Mac go
  // straight to the network (url.origin differs).
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  e.respondWith(caches.match(e.request, { ignoreSearch: true }).then(hit => hit || fetch(e.request)));
});
