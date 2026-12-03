// ORBIT on the phone: keeps the page and fonts for when the PC cannot be reached, and shows notifications.
const CACHE = 'orbit-shell-1';
const SHELL = ['/', '/manifest.webmanifest', '/static/icons/icon-192.png',
  '/static/fonts/Spectral-400.woff2', '/static/fonts/Spectral-600.woff2', '/static/fonts/IBMPlexSans-400.woff2',
  '/static/fonts/IBMPlexSans-500.woff2', '/static/fonts/IBMPlexSans-600.woff2', '/static/fonts/IBMPlexMono-500.woff2'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')) return;
  if (e.request.mode === 'navigate') {
    // Always the newest page from the PC; the stored one only when the PC does not answer.
    e.respondWith(fetch(e.request).then(r => {
      if (r.ok) caches.open(CACHE).then(c => c.put('/', r.clone()));
      return r;
    }).catch(() => caches.match('/')));
    return;
  }
  if (url.pathname.startsWith('/static/')) {
    e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request)));
  }
});

self.addEventListener('push', e => {
  let data = {};
  try { data = e.data.json(); } catch (err) { data = {title: 'ORBIT', body: e.data ? e.data.text() : ''}; }
  const options = {body: data.body || '', tag: data.tag, data, icon: '/static/icons/icon-192.png', badge: '/static/icons/icon-192.png'};
  // Android shows these buttons in the notification; the iPhone shows them in ORBIT after a tap.
  if (data.kind) options.actions = [{action: 'done', title: 'Erledigt'}, {action: 'snooze', title: 'In 1 Stunde'}];
  e.waitUntil(self.registration.showNotification(data.title || 'ORBIT', options));
});

self.addEventListener('notificationclick', e => {
  const data = e.notification.data || {};
  e.notification.close();
  if (e.action === 'done' || e.action === 'snooze') {
    const body = {kind: data.kind, id: data.id};
    if (e.action === 'snooze') body.minutes = 60;
    e.waitUntil(fetch('/api/reminders/' + e.action, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}));
    return;
  }
  const target = data.url || '/';
  e.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(list => {
    const open = list.find(c => new URL(c.url).origin === location.origin);
    if (open) return open.navigate(target).then(c => (c || open).focus());
    return self.clients.openWindow(target);
  }));
});
