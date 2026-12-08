/* Forkcast service worker: makes it installable and shows the shell if the network blips.
   Network first for everything; the API and photos are never cached here. */
const CACHE = 'forkcast-v16';
const SHELL = ['/', '/static/app.css', '/static/core.js', '/static/onboard.js', '/static/home.js', '/static/scan.js', '/static/activity.js',
  '/static/editor.js', '/static/progress.js', '/static/nutrients.js', '/static/family.js', '/static/health.js', '/static/diet.js', '/static/profiles.js', '/static/settings.js', '/static/icons/icon-192.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/') || u.pathname.startsWith('/photos/') || u.pathname.endsWith('.apk')) return;
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request, { ignoreSearch: true }).then(r => r || caches.match('/'))));
});
