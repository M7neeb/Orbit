import { describe, expect, it } from 'vitest';
import { folds, size, Timeline, volume, type BrainData } from '../src/lib/brain/growth';

const make = (notes: number, extra: Partial<BrainData> = {}): BrainData => ({
  bodies: [{ id: 'own', name: 'ORBIT', color: 'white', shape: 'brain', totals: { notes, links: 0, parts: notes * 2 } }],
  groups: [{ id: 'notes', name: 'Notes', count: notes, body: 'own' }, { id: 'chats', name: 'Chats', count: 0, body: 'own' }],
  nodes: Array.from({ length: notes }, (_, i) => ({ id: `notes:${i}`, group: 'notes', title: `${i}`, born: `2026-01-${String((i % 28) + 1).padStart(2, '0')}`, parts: [['2026-01-28', 2]] })),
  links: [], totals: { notes, links: 0, parts: notes * 2 }, days: [], ...extra,
});

describe('size', () => {
  it('grows with the content and has no jump', () => {
    const sizes = [0, 1, 74, 406, 1400, 3000, 9000].map((n) => size(n));
    expect(sizes.map((s) => +s.toFixed(2))).toEqual([0.1, 0.16, 0.36, 0.56, 0.8, 1, 1.4]);
  });
  it('folds only when there is something to fold', () => {
    expect(folds(0)).toBe(0);
    expect(folds(74)).toBe(0);
    expect(folds(1400)).toBeGreaterThan(0.5);
    expect(folds(3000)).toBe(1);
  });
  it('counts links and paragraphs less than notes', () => {
    expect(volume({ notes: 10, links: 8, parts: 100 })).toBe(14);
  });
});

describe('timeline', () => {
  it('is empty at the start and complete today', () => {
    const t = new Timeline(make(56), '2026-02-10');
    expect(t.at(0)).toEqual({ notes: 0, links: 0, parts: 0, per: [0, 0] });
    expect(t.at(1)).toEqual({ notes: 56, links: 0, parts: 112, per: [56, 0] });
    const steps = [0.1, 0.3, 0.5, 0.7, 0.9].map((a) => t.at(a).notes);
    expect([...steps].sort((a, b) => a - b)).toEqual(steps);
    expect(t.dayAt(0)).toBe('2026-01-01');
    expect(t.dayAt(1)).toBe('2026-02-10');
  });
  it('works with nothing and with one busy day', () => {
    expect(new Timeline(make(0), '2026-02-10').at(1).notes).toBe(0);
    const one = make(20);
    one.nodes.forEach((n) => { n.born = '2026-02-10'; n.parts = []; });
    expect(new Timeline(one, '2026-02-10').at(0.5).notes).toBeGreaterThan(5);
    expect(new Timeline(one, '2026-02-10').at(0.5).notes).toBeLessThan(15);
  });
  it('shows a link only when both of its notes are there', () => {
    const data = make(28, { links: [['notes:0', 'notes:27'], ['notes:3', 'gone']] });
    const t = new Timeline(data, '2026-01-28');
    expect(t.links).toHaveLength(1);
    expect(t.at(0.9).links).toBe(0);
    expect(t.links[0].at).toBe(t.born[27]);
  });
  it('trusts the counts of past days, also for things deleted since', () => {
    const t = new Timeline(make(28, { days: [['2026-01-10', 40, 6, 90]] }), '2026-01-28');
    expect(t.at(10.0001 / 28)).toMatchObject({ notes: 40, links: 6, parts: 90 });
    expect(t.at(12.99 / 28).notes).toBe(43);
    expect(t.at(1).notes).toBe(28);
  });
  it('keeps the count right when only the newest notes were sent', () => {
    const data = make(10);
    data.groups[0].count = data.totals.notes = 500;
    const t = new Timeline(data, '2026-01-28');
    expect(t.at(1).per[0]).toBe(500);
    expect(t.at(0.99).notes).toBe(500);
  });
  it('is never younger than its notes, even with a clock that was wrong', () => {
    const data = make(3);
    data.nodes[0].born = '2031-01-01';
    const t = new Timeline(data, '2026-01-28');
    expect(Math.max(...t.born)).toBeLessThan(1);
  });
});
