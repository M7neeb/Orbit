import { createHash, webcrypto } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { beforeEach, expect, it } from 'vitest';

const code = readFileSync(new URL('../../payload/Anwendung/frontend/sw.js', import.meta.url), 'utf8');
const at = (path: string) => new URL(path, 'https://orbit.test').href;
const mark = (text: string) => createHash('sha256').update(text).digest('hex').slice(0, 10);

let shelf: Map<string, string>, server: { page: string; script: string; styles: string; status: number }, slow: number[], keep: () => Promise<void>, on: Record<string, (e: object) => void>;
const page = (v: string) => `<script src="/static/next/app.js?v=${mark('script ' + v)}"></script><link href="/static/next/index.css?v=${mark('styles ' + v)}">`;
const release = (v: string) => { server = { page: page(v), script: 'script ' + v, styles: 'styles ' + v, status: 200 }; };

beforeEach(() => {
  shelf = new Map([[at('/manifest.webmanifest'), '{}']]);
  slow = [];
  on = {};
  const cache = {
    addAll: async () => {},
    match: async (path: string) => (shelf.has(at(path)) ? new Response(shelf.get(at(path))) : undefined),
    put: async (path: string, r: Response) => void shelf.set(at(path), await r.text()),
    keys: async () => [...shelf.keys()].map((url) => ({ url })),
    delete: async (r: { url: string }) => shelf.delete(r.url),
  };
  const fetch = async (path: string) => {
    const { page: html, styles, status } = server;
    await new Promise((done) => setTimeout(done, slow.shift() ?? 0));
    return new Response(path === '/' ? html : path.includes('app.js') ? server.script : styles, { status: path === '/' ? status : 200 });
  };
  keep = new Function('caches', 'fetch', 'crypto', 'self', code + '\nreturn keep;')({ open: async () => cache }, fetch, webcrypto, { addEventListener: (name: string, does: (e: object) => void) => { on[name] = does; }, skipWaiting() {} });
});

const whole = (v: string) => {
  expect(shelf.get(at('/'))).toBe(page(v));
  expect([...shelf.keys()].filter((k) => k.includes('?')).sort()).toEqual([at(`/static/next/app.js?v=${mark('script ' + v)}`), at(`/static/next/index.css?v=${mark('styles ' + v)}`)].sort());
};

it('replaces a version by the next one and keeps the rest', async () => {
  release('1'); await keep(); whole('1');
  release('2'); await keep(); whole('2');
  expect(shelf.has(at('/manifest.webmanifest'))).toBe(true);
});

it('ends with the newest version when two are asked for at once', async () => {
  release('1');
  slow = [40];
  const first = keep();
  await new Promise((done) => setTimeout(done, 5));
  const second = keep();
  setTimeout(() => release('2'), 10);
  await Promise.allSettled([first, second]);
  whole('2');
});

it.each([
  ['an error page', () => { server.status = 500; }],
  ['a page without a script', () => { server.page = '<h1>Sign in</h1>'; }],
  ['a file of another version', () => { server.script = 'script 3'; }],
])('keeps the version it has when it gets %s', async (_what, spoil) => {
  release('1'); await keep();
  release('2'); spoil();
  await expect(keep()).rejects.toThrow();
  whole('1');
  release('2'); await keep(); whole('2');
});

it('installs even if the first try fails', async () => {
  release('1');
  server.status = 500;
  setTimeout(() => release('1'), 200);
  let done: Promise<void> | undefined;
  on.install({ waitUntil: (work: Promise<void>) => { done = work; } });
  await done;
  whole('1');
});
