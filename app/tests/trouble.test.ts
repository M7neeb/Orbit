import { afterEach, expect, it, vi } from 'vitest';
import { inbox } from '../src/lib/mail.svelte';
import { plan } from '../src/lib/plan.svelte';
import { Setting } from '../src/lib/setting.svelte';

let down = false;
const answers = (path: string, options?: RequestInit) => {
  if (down) throw new TypeError('offline');
  if (options?.body) return new Response(JSON.stringify({ detail: 'Not like this.' }), { status: 400 });
  return new Response(JSON.stringify(path.includes('/api/mail') ? { mails: [], accounts: [] } : { tasks: [], events: [], notes: [], projects: [], today: '2026-12-26' }));
};
vi.stubGlobal('fetch', async (path: string, options?: RequestInit) => answers(path, options));
afterEach(() => { down = false; });

const setting = new Setting('/api/settings/internet');
it.each([
  ['the calendar and tasks', plan, () => plan.change('POST', 'quick', { text: 'x' })],
  ['a setting', setting, () => setting.change('/api/settings/internet', { city: 'x' })],
  ['a mail', inbox, () => { inbox.write({ to: 'nobody', text: 'Hi' }); return inbox.check(); }],
])('keeps why %s was refused while it reads again', async (_what, place, refuse) => {
  await refuse();
  expect(place.problem).toBe('Not like this.');
  await place.load();
  expect(place.problem).toBe('Not like this.');
  await place.retry();
  expect(place.problem).toBe('');
  down = true;
  await place.load();
  expect(place.problem).not.toBe('');
  down = false;
  await place.load();
  expect(place.problem).toBe('');
});
