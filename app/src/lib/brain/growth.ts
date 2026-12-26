/** How big the brain is and what it held on any day. Pure numbers, no drawing. */
import type { ShapeName } from './shapes';

/** One brain: what ORBIT remembers itself, or one that was added. */
export type Body = { id: string; name: string; color: string; shape: ShapeName; totals: Totals };
export type Group = { id: string; name: string; count: number; body: string };
export type Node = { id: string; group: string; title: string; born: string; parts: [string, number][] };
export type Totals = { notes: number; links: number; parts: number };
export type BrainData = { bodies: Body[]; groups: Group[]; nodes: Node[]; links: [string, string][]; totals: Totals; days: [string, number, number, number][] };
export type Moment = Totals & { per: number[] };

/** A note counts 1, four links count 1, fifty paragraphs count 1. About 3,000 fills the normal size. */
export const volume = (t: Totals) => t.notes + t.links / 4 + t.parts / 50;
export const FULL = 3000;
export const size = (volume: number) => (volume > 0 ? 0.1 + 0.9 * Math.cbrt(volume / FULL) : 0.1);

const ease = (a: number, b: number, x: number) => {
  const t = Math.max(0, Math.min(1, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
/** 0 is the smooth young brain, 1 the folded one. */
export const folds = (volume: number) => ease(0.3, 0.95, Math.cbrt(volume / FULL));

const DAY = 86_400_000;
const number = (day: string) => Math.round(Date.parse(day + 'T00:00:00Z') / DAY);

/** Puts everything on a line from the first day (0) to today (1) and answers what was there at any point of it. */
export class Timeline {
  readonly first: number;
  readonly span: number;
  /** When each note arrived, in the order of data.nodes. */
  readonly born: Float64Array;
  /** When each batch of paragraphs arrived: note index, moment, how many. */
  readonly parts: { node: number; at: number; count: number }[] = [];
  /** Links in the order they appeared, as note indexes. */
  readonly links: { a: number; b: number; at: number }[] = [];
  private readonly group: number[];
  private readonly hidden: number[];

  constructor(readonly data: BrainData, today: string) {
    const now = number(today);
    const days = data.nodes.map((n) => Math.min(now, number(n.born)));
    this.first = days.reduce((a, b) => Math.min(a, b), now);
    this.span = now - this.first + 1;
    const ids = new Map(data.nodes.map((n, i) => [n.id, i]));
    const groups = new Map(data.groups.map((g, i) => [g.id, i]));
    this.group = data.nodes.map((n) => groups.get(n.group) ?? 0);

    // Things of the same day follow each other, so one busy day grows too instead of appearing at once.
    const batches: { node: number; day: number; count: number }[] = [];
    data.nodes.forEach((n, node) => n.parts.forEach(([day, count]) => batches.push({ node, day: Math.max(days[node], Math.min(now, number(day))), count })));
    const inDay = new Map<number, number>();
    for (const d of days) inDay.set(d, (inDay.get(d) ?? 0) + 1);
    for (const b of batches) inDay.set(b.day, (inDay.get(b.day) ?? 0) + 1);
    const taken = new Map<number, number>();
    const place = (day: number) => {
      const n = (taken.get(day) ?? 0) + 1;
      taken.set(day, n);
      return (day - this.first + n / (inDay.get(day)! + 1)) / this.span;
    };
    this.born = Float64Array.from(days, place);
    for (const b of batches) this.parts.push({ node: b.node, at: place(b.day), count: b.count });
    for (const [x, y] of data.links) {
      const a = ids.get(x), b = ids.get(y);
      if (a !== undefined && b !== undefined && a !== b) this.links.push({ a, b, at: Math.max(this.born[a], this.born[b]) });
    }
    this.links.sort((a, b) => a.at - b.at);
    const seen = data.groups.map(() => 0);
    for (const g of this.group) seen[g]++;
    this.hidden = data.groups.map((g, i) => Math.max(0, g.count - seen[i]));
  }

  dayAt(age: number): string {
    return new Date((this.first + Math.min(this.span - 1, Math.floor(age * this.span))) * DAY).toISOString().slice(0, 10);
  }

  at(age: number): Moment {
    if (age >= 1) return { ...this.data.totals, per: this.data.groups.map((g) => g.count) };
    const per = this.data.groups.map((_, i) => (age > 0 ? this.hidden[i] : 0));
    // Past days were counted while they happened. That also remembers what has been deleted since.
    const complete = Math.floor(age * this.span);
    let from = -1;
    const now: Totals = { notes: age > 0 ? this.hidden.reduce((a, b) => a + b, 0) : 0, links: 0, parts: 0 };
    for (const [day, notes, links, parts] of this.data.days) {
      const index = number(day) - this.first;
      if (index < complete && index >= 0) {
        Object.assign(now, { notes, links, parts });
        from = (index + 1) / this.span;
      }
    }
    this.born.forEach((at, i) => {
      if (at > age) return;
      per[this.group[i]]++;
      if (at >= from) now.notes++;
    });
    for (const l of this.links) if (l.at <= age && l.at >= from) now.links++;
    for (const p of this.parts) if (p.at <= age && p.at >= from) now.parts += p.count;
    return { ...now, per };
  }

  /** The same for each brain on its own. */
  bodiesAt(age: number): Totals[] {
    if (age >= 1) return this.data.bodies.map((b) => b.totals);
    const out = this.data.bodies.map((): Totals => ({ notes: 0, links: 0, parts: 0 }));
    const home = this.data.groups.map((g) => Math.max(0, this.data.bodies.findIndex((b) => b.id === g.body)));
    if (age > 0) this.hidden.forEach((n, g) => { out[home[g]].notes += n; });
    this.born.forEach((at, i) => { if (at <= age) out[home[this.group[i]]].notes++; });
    for (const l of this.links) if (l.at <= age) out[home[this.group[l.a]]].links++;
    for (const p of this.parts) if (p.at <= age) out[home[this.group[p.node]]].parts += p.count;
    return out;
  }
}

export const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
