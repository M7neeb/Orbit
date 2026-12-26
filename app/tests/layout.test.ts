import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { Layout, type Dot } from '../src/lib/brain/layout';
import { SHAPES } from '../src/lib/brain/shapes';

const file = readFileSync('public/data/cortex.bin');
const cortex = new Int16Array(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength));
const dots = (...counts: number[]): Dot[] => counts.flatMap((n, group) => Array.from({ length: n }, (_, i) => ({ key: `${group}:${i}`, group })));
const at = (l: Layout, i: number) => Array.from(l.points.slice(i * 6, i * 6 + 3));
const far = (a: number[], b: number[]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

it('works for nothing, one note and an empty group', () => {
  const l = new Layout('brain', cortex);
  l.place([], 2, 0, new Map());
  expect(l.points).toHaveLength(0);
  l.place(dots(0, 1), 2, 1, new Map());
  expect(l.points.every(Number.isFinite)).toBe(true);
  expect(l.hubs[0]).toBeNull();
  expect(l.hubs[1]).toHaveLength(6);
});

it('leaves everything where it is when something is added or deleted', () => {
  const l = new Layout('brain', cortex), first = dots(40, 30);
  l.place(first, 3, 70, new Map());
  const before = new Map(first.map((d, i) => [d.key, at(l, i)]));
  const next = [...first.slice(5), { key: 'new', group: 0 }, { key: 'other', group: 2 }];
  l.place(next, 3, next.length, new Map());
  next.forEach((d, i) => { if (before.has(d.key)) expect(at(l, i)).toEqual(before.get(d.key)); });
  expect(l.hubs[2]).not.toBeNull();
});

it('puts linked notes close together', () => {
  const l = new Layout('brain', cortex), many = dots(300);
  const links = new Map<number, number[]>();
  for (let i = 0; i < 300; i += 2) { links.set(i, [i + 1]); links.set(i + 1, [i]); }
  l.place(many, 1, 300, links);
  let linked = 0, other = 0;
  for (let i = 0; i < 300; i += 2) { linked += far(at(l, i), at(l, i + 1)); other += far(at(l, i), at(l, (i + 151) % 300)); }
  expect(linked).toBeLessThan(other * 0.6);
});

it('lays out a full brain in a blink', () => {
  const started = performance.now();
  new Layout('brain', cortex).place(dots(20000, 9000, 5000, 3000, 1000), 5, 20000, new Map());
  expect(performance.now() - started).toBeLessThan(3000);
});

describe('a new brain', () => {
  const dot = (key: string, group: number): Dot => ({ key, group });
  it('can be empty in every shape, and takes its first notes later', () => {
    for (const [shape] of SHAPES) {
      const layout = new Layout(shape, cortex);
      layout.place([], 0, 0, new Map());
      expect(layout.points.length).toBe(0);
      layout.place([dot('a', 0), dot('b', 1), dot('a/0', 0)], 2, 2, new Map([[0, [1]], [1, [0]]]));
      expect([...layout.points].every(Number.isFinite)).toBe(true);
      layout.place([], 2, 0, new Map());
      layout.place([dot('c', 1)], 2, 1, new Map());
      expect(layout.points.length).toBe(6);
    }
  });
});
