import { afterEach, expect, it, vi } from 'vitest';
import { again } from '../src/lib/api';

afterEach(() => vi.unstubAllGlobals());

/** Answers like ORBIT: 304 when the app already has what is there. */
function answers(now: () => { path: string; tasks: string[] }) {
  const asked: (string | undefined)[] = [];
  vi.stubGlobal('fetch', async (path: string, options: { headers: Record<string, string> }) => {
    const body = JSON.stringify({ ...now(), path }), tag = `"${body.length}${body}"`, known = options.headers['If-None-Match'];
    asked.push(known);
    return known === tag ? new Response(null, { status: 304 }) : new Response(body, { headers: { etag: tag } });
  });
  return asked;
}

it('gives back the same list until something has changed', async () => {
  let tasks = ['one'];
  const asked = answers(() => ({ path: '', tasks }));
  const first = await again<{ tasks: string[] }>('/api/plan');
  expect(asked).toEqual([undefined]);
  expect(await again('/api/plan')).toBe(first);
  tasks = ['one', 'two'];
  const next = await again<{ tasks: string[] }>('/api/plan');
  expect(next.tasks).toEqual(['one', 'two']);
  expect(await again('/api/plan')).toBe(next);
});

it('does not take the answer for other days', async () => {
  const asked = answers(() => ({ path: '', tasks: [] }));
  await again('/api/plan?since=2026-01-01');
  expect(await again<{ path: string }>('/api/plan?since=2025-01-01')).toMatchObject({ path: '/api/plan?since=2025-01-01' });
  expect(asked.at(-1)).toBeUndefined();
});
