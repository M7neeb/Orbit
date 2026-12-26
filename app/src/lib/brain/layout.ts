/** Gives every dot its place: each group its own region, sized by its content, and linked notes close together. */
import { pointMaker, random, type Random, type ShapeName } from './shapes';
import { World } from './world';

export type Dot = { key: string; group: number };
type Links = Map<number, number[]>;

const NEIGHBOURS = 12;

export class Layout {
  /** Six numbers per dot, see shapes.ts. */
  points = new Float32Array(0);
  /** The middle of each group's region, or null while it is empty. */
  hubs: (number[] | null)[] = [];
  /** The land of a planet. */
  world: World | null = null;
  private places = new Map<string, number[]>();
  private readonly rnd: Random = random(7);
  private readonly make: () => number[];

  constructor(readonly shape: ShapeName, private readonly cortex: Int16Array) {
    this.make = pointMaker(shape, cortex, this.rnd);
  }

  /** Mirrored halves of the brain count as near, so a region covers the same part on both sides. */
  private far(a: number[], b: number[]): number {
    const z = this.shape === 'brain' ? (Math.abs(a[2]) - Math.abs(b[2])) * 0.67 : a[2] - b[2];
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + z * z;
  }

  /** notes: how many of the first dots are notes. links: neighbours by dot number. */
  place(dots: Dot[], groups: number, notes: number, links: Links): void {
    const known = dots.filter((d) => this.places.has(d.key)).length;
    if (this.shape === 'planet') this.settle(dots, groups, notes, links, !this.world || known < dots.length * 0.5);
    else if (known < dots.length * 0.5) this.arrange(dots, groups, notes, links);
    else this.extend(dots, links);
    this.points = new Float32Array(dots.length * 6);
    dots.forEach((d, i) => this.points.set(this.places.get(d.key)!, i * 6));
    this.places = new Map(dots.map((d) => [d.key, this.places.get(d.key)!]));
    this.hubs = this.middles(dots, groups);
  }

  /** On a planet every folder has its own land, and the paragraphs stand around their note like the lights of a town. */
  private settle(dots: Dot[], groups: number, notes: number, links: Links, anew: boolean): void {
    const count = Array.from({ length: groups }, () => 0), members = count.map((): number[] => []);
    dots.slice(0, notes).forEach((d, i) => { count[d.group]++; members[d.group].push(i); });
    if (anew) { this.places.clear(); this.world = new World(count); } else this.world!.grow(count);
    const world = this.world!, six = (p: number[], high: number) => [p[0] * high, p[1] * high, p[2] * high, p[0] * high, p[1] * high, p[2] * high];
    const found = dots.slice(0, notes).map((d) => this.places.get(d.key) ?? six(world.somewhere(d.group, this.rnd), 1.006));
    if (anew) this.pull(found, dots, members, new Map(count.map((_, g) => [g, g])), notes, links);
    const at = new Map(dots.slice(0, notes).map((d, i) => [d.key, found[i]]));
    dots.forEach((d, i) => {
      if (i < notes) { this.places.set(d.key, found[i]); return; }
      if (this.places.has(d.key)) return;
      const note = at.get(d.key.slice(0, d.key.lastIndexOf('/')))?.slice(0, 3);
      this.places.set(d.key, six(world.somewhere(d.group, this.rnd, note), 1.002));
    });
  }

  /** New things join what is there; nothing that has a place moves. */
  private extend(dots: Dot[], links: Links): void {
    const hubs = this.middles(dots.filter((d) => this.places.has(d.key)), this.hubs.length);
    dots.forEach((d, i) => {
      if (this.places.has(d.key)) return;
      const linked = (links.get(i) ?? []).map((j) => this.places.get(dots[j].key)).find(Boolean);
      const to = linked ?? hubs[d.group];
      const others = hubs.filter((h): h is number[] => h !== null);
      let best = this.make(), score = -Infinity;
      for (let n = 0; n < 40; n++) {
        const p = this.make();
        const s = to ? -Math.abs(this.far(p, to) - 0.02) : Math.min(...others.map((h) => this.far(p, h)));
        if (s > score) [best, score] = [p, s];
      }
      this.places.set(d.key, best);
      hubs[d.group] ??= best;
    });
  }

  private middles(dots: Dot[], groups: number): (number[] | null)[] {
    const sums = Array.from({ length: groups }, () => [0, 0, 0, 0]);
    for (const d of dots) {
      const p = this.places.get(d.key)!, s = sums[d.group];
      s[0] += p[0]; s[1] += p[1]; s[2] += p[2]; s[3]++;
    }
    const best: (number[] | null)[] = sums.map(() => null), score = sums.map(() => Infinity);
    for (const d of dots) {
      const p = this.places.get(d.key)!, s = sums[d.group];
      // Rather a little to the front, where the label can point at it.
      const far = this.far(p, [s[0] / s[3], s[1] / s[3], s[2] / s[3]]) - p[2] * 0.3;
      if (far < score[d.group]) [best[d.group], score[d.group]] = [p, far];
    }
    return best;
  }

  private arrange(dots: Dot[], groups: number, notes: number, links: Links): void {
    const count = Array.from({ length: groups }, () => 0);
    for (const d of dots) count[d.group]++;
    const used = count.map((_, g) => g).filter((g) => count[g]);
    if (!used.length) return;
    const cloud = Array.from({ length: 2400 }, pointMaker(this.shape, this.cortex, random(11)));
    const places = dots.map(() => this.make());

    // Well spread anchors first, then a balance so each region gets as many dots as it needs.
    const anchors = [cloud[0].slice(0, 3)];
    while (anchors.length < used.length) {
      let best = cloud[0], score = -1;
      for (const p of cloud) {
        const s = Math.min(...anchors.map((a) => this.far(a, p)));
        if (s > score) [best, score] = [p, s];
      }
      anchors.push(best.slice(0, 3));
    }
    anchors.sort((a, b) => Math.atan2(a[1], a[0]) - Math.atan2(b[1], b[0]));
    const weight = anchors.map(() => 0);
    for (let round = 0; round < 70; round++) {
      const got = anchors.map(() => 0), sum = anchors.map(() => [0, 0, 0]);
      for (const p of cloud) {
        let near = 0, low = Infinity;
        anchors.forEach((a, j) => { const s = this.far(p, a) - weight[j]; if (s < low) [near, low] = [j, s]; });
        got[near]++;
        for (let k = 0; k < 3; k++) sum[near][k] += p[k];
      }
      anchors.forEach((a, j) => {
        weight[j] += (count[used[j]] / dots.length - got[j] / cloud.length) * 1.1;
        if (got[j] && round < 40) for (let k = 0; k < 3; k++) a[k] += (sum[j][k] / got[j] - a[k]) * 0.12;
      });
    }
    const free = used.map((g) => count[g]), region: number[][][] = used.map(() => []);
    places.map((p) => ({ p, wish: anchors.map((a, j) => [this.far(p, a) - weight[j], j]).sort((x, y) => x[0] - y[0]) }))
      .sort((x, y) => x.wish[0][0] - (x.wish[1]?.[0] ?? 0) - (y.wish[0][0] - (y.wish[1]?.[0] ?? 0)))
      .forEach(({ p, wish }) => {
        const j = wish.find(([, g]) => free[g] > 0)![1];
        free[j]--;
        region[j].push(p);
      });
    for (const points of region) {
      for (let i = points.length - 1; i > 0; i--) {
        const j = Math.floor(this.rnd() * (i + 1));
        [points[i], points[j]] = [points[j], points[i]];
      }
    }
    const at = used.map(() => 0), slot = new Map(used.map((g, j) => [g, j])), members = used.map((): number[] => []);
    const found = dots.map((d, i) => { const j = slot.get(d.group)!; members[j].push(i); return region[j][at[j]++]; });
    this.pull(found, dots, members, slot, notes, links);
    this.places = new Map(dots.map((d, i) => [d.key, found[i]]));
  }

  /** Swaps places inside a region as long as that makes the links shorter. */
  private pull(found: number[][], dots: Dot[], members: number[][], slot: Map<number, number>, notes: number, links: Links): void {
    const linked = [...links.keys()].filter((i) => i < notes);
    const length = (i: number, p: number[], not: number) => {
      let sum = 0;
      for (const j of (links.get(i) ?? []).slice(0, NEIGHBOURS)) if (j !== not) sum += Math.sqrt(this.far(p, found[j]));
      return sum;
    };
    for (let round = 0; round < 24; round++) {
      for (const i of linked) {
        const own = members[slot.get(dots[i].group)!], j = own[Math.floor(this.rnd() * own.length)];
        if (i === j) continue;
        const before = length(i, found[i], j) + length(j, found[j], i), after = length(i, found[j], j) + length(j, found[i], i);
        if (after < before) [found[i], found[j]] = [found[j], found[i]];
      }
    }
  }
}
