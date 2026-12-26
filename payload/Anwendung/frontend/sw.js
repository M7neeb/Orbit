// ORBIT on the phone: keeps the page for when the PC cannot be reached, and shows notifications.
const CACHE = 'orbit-shell-2';
const SHELL = ['/manifest.webmanifest', '/static/icons/icon-192.png',
  '/static/next/geist-latin-wght-normal.woff2', '/static/next/geist-latin-ext-wght-normal.woff2'];

// The page names its script and styles with the start of their checksum. All of one version belong together, so nothing is
// replaced before every part of the new version has arrived whole.
async function renew() {
  const page = await fetch('/', {cache: 'no-store'}), text = await page.clone().text();
  const parts = [...text.matchAll(/(?:src|href)="(\/static\/next\/[^"]+\?v=(\w+))"/g)];
  if (!page.ok || page.redirected || !parts.length) throw new Error('This is not the page of ORBIT');
  const cache = await caches.open(CACHE), fresh = [];
  for (const [, part, mark] of parts) {
    if (await cache.match(part)) continue;
    const file = await fetch(part, {cache: 'no-store'});
    const sum = new Uint8Array(await crypto.subtle.digest('SHA-256', await file.clone().arrayBuffer()));
    if (!file.ok || !Array.from(sum, b => b.toString(16).padStart(2, '0')).join('').startsWith(mark)) throw new Error(part + ' belongs to another version');
    fresh.push([part, file]);
  }
  for (const [part, file] of fresh) await cache.put(part, file);
  await cache.put('/', page);
  for (const old of await cache.keys()) {
    const {pathname, search} = new URL(old.url);
    if (search && !parts.some(p => p[1] === pathname + search)) await cache.delete(old);
  }
}
// One after the other: two at once would throw away each other's files.
let last = Promise.resolve();
const keep = () => { const run = last.then(renew); last = run.catch(() => {}); return run; };

// A browser gives up on a worker whose install failed until the page is opened again, so one hiccup gets a second chance.
const first = () => caches.open(CACHE).then(c => c.addAll(SHELL)).then(keep);
self.addEventListener('install', e => {
  e.waitUntil(first().catch(() => new Promise(done => setTimeout(done, 1000)).then(first)).then(() => self.skipWaiting()));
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
    const fresh = fetch(e.request);
    if (url.pathname === '/') e.waitUntil(fresh.then(keep).catch(() => {}));
    e.respondWith(fresh.catch(() => caches.match('/')));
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
  if (data.kind) options.actions = [{action: 'done', title: 'Done'}, {action: 'snooze', title: 'In 1 hour'}];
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
