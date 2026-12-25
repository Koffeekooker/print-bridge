importScripts('./sw-slicer.js');   // Mini-Slicer, added by publish-print-bridge.sh
// =====================================================================
//  Service worker: makes the app work offline and receives files that
//  are shared to it from other Android apps ("Teilen" -> app).
//
//  STL Viewer and Print Bridge both live on koffeekooker.github.io and
//  therefore share one cache storage: each app only touches caches with
//  its own PREFIX. (publish-print-bridge.sh sets PREFIX and VERSION.)
// =====================================================================
const PREFIX = 'printbridge';
const VERSION = PREFIX + '-v29-307b8441';   // set by publish-print-bridge.sh
const SHARED = PREFIX + '-shared';       // inbox for files shared from other apps
const APP_FILES = ['./', './index.html', './app.js', './repair-worker.js', './manifest.webmanifest',
                   './icons/icon-192.png', './icons/icon-512.png', './icons/icon-maskable-512.png',
                   // OpenCascade for STEP/IGES (7.6 MB, cached once so it also works offline)
                   './vendor/occt/occt-import-js.js', './vendor/occt/occt-import-js-worker.js', './vendor/occt/occt-import-js.wasm'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(APP_FILES)).then(() => self.skipWaiting()));
});

// Delete only OUR old versions – never the other app's caches. A second copy of this app in
// another folder (…/stl-viewer-test/) uses the same cache names: only files of our folder go.
async function dropOwn(name) {
  const c = await caches.open(name), all = await c.keys();
  const own = all.filter(r => r.url.startsWith(self.registration.scope));
  await Promise.all(own.map(r => c.delete(r)));
  if (own.length === all.length) await caches.delete(name);
}
self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys
        .filter(k => k.startsWith(PREFIX + '-') && k !== VERSION && k !== SHARED)
        .map(dropOwn)))
      .then(() => self.clients.claim())
  );
});

// The page asks "version" -> answer with our cache name (shown under Info)
self.addEventListener('message', e => {
  if (e.data === 'version' && e.ports[0]) e.ports[0].postMessage(VERSION);
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);

  // --- Share target: Android posts the shared file here ---
  if (e.request.method === 'POST' && url.pathname.endsWith('/share-target')) {
    e.respondWith((async () => {
      const file = (await e.request.formData()).get('file');
      if (file) {
        await (await caches.open(SHARED)).put('shared-file', new Response(file, {
          headers: { 'X-File-Name': encodeURIComponent(file.name || 'geteilt.stl') },
        }));
      }
      // 303 = "see other": the browser follows with a normal GET
      return Response.redirect(new URL('./?shared=1', self.registration.scope).href, 303);
    })());
    return;
  }

  // --- Only our own files from the cache; anything else (e.g. the Mac) goes to the network ---
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  e.respondWith(caches.open(VERSION)
    .then(c => c.match(e.request, { ignoreSearch: true }))
    .then(hit => hit || fetch(e.request)));
});
