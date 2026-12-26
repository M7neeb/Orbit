/** The earth of a brain: every folder is a continent, sized by what is in it, with sea in between. */
import type { Random } from './shapes';

type Place = number[];
type Continent = { middle: Place; reach: number };

/** How much of the globe is land, and the most that one continent may take. */
const LAND = 0.42, MOST = 0.085, STRAIT = 0.1;
const dot = (a: Place, b: Place) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const unit = (a: Place): Place => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const angle = (a: Place, b: Place) => Math.acos(Math.max(-1, Math.min(1, dot(a, b))));

const grain = (x: number, y: number, z: number) => {
  let h = Math.imul(x, 374761393) ^ Math.imul(y, 668265263) ^ Math.imul(z, 2147483647);
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
};
/** Smooth noise from -1 to 1. */
export function noise(x: number, y: number, z: number): number {
  const X = Math.floor(x), Y = Math.floor(y), Z = Math.floor(z), s = (t: number) => t * t * (3 - 2 * t);
  const u = s(x - X), v = s(y - Y), w = s(z - Z), mix = (a: number, b: number, t: number) => a + (b - a) * t;
  const row = (j: number, k: number) => mix(grain(X, Y + j, Z + k), grain(X + 1, Y + j, Z + k), u);
  return mix(mix(row(0, 0), row(1, 0), v), mix(row(0, 1), row(1, 1), v), w) * 2 - 1;
}
const rough = (p: Place, seed: number) => noise(p[0] * 2.4 + seed, p[1] * 2.4, p[2] * 2.4) * 0.34 + noise(p[0] * 5.5, p[1] * 5.5 + seed, p[2] * 5.5) * 0.2 + noise(p[0] * 12, p[1] * 12, p[2] * 12 + seed) * 0.09;

export class World {
  readonly continents: (Continent | null)[] = [];

  constructor(counts: number[]) { this.grow(counts); }

  /** Continents that are there stay where they are; a new folder rises from the widest sea. */
  grow(counts: number[]): void {
    const weight = counts.map((n) => n ** 0.55), all = weight.reduce((a, b) => a + b, 0) || 1, old = [...this.continents];
    counts.forEach((n, g) => {
      if (!n) { this.continents[g] = old[g] ?? null; return; }
      const reach = Math.acos(1 - 2 * Math.min(MOST, (LAND * weight[g]) / all));
      this.continents[g] = old[g] ?? { middle: [0, 0, 0], reach };
    });
    const fresh = this.continents.map((c, g) => ({ c, g })).filter((o): o is { c: Continent; g: number } => o.c !== null && !old[o.g]).sort((a, b) => b.c.reach - a.c.reach);
    const set = this.continents.filter((c, g): c is Continent => c !== null && !!old[g]);
    for (const { c } of fresh) {
      let best: Place = [0.2, 0.25, 0.95], room = -Infinity;
      for (let i = 0; i < 400; i++) {
        const y = 1 - (2 * (i + 0.5)) / 400, a = i * 2.39996 + 1.2, s = Math.sqrt(1 - y * y), p = [s * Math.cos(a), y, s * Math.sin(a)];
        // Not at the poles, where nobody looks, and the first one where the picture begins.
        const free = (set.length ? Math.min(...set.map((o) => angle(o.middle, p) - o.reach)) : p[2]) - Math.max(0, Math.abs(y) - 0.55) * 1.6;
        if (free > room) [best, room] = [p, free];
      }
      c.middle = unit(best);
      set.push(c);
    }
    if (old.some(Boolean)) return;
    for (let round = 0; round < 260; round++) {
      for (const a of set) for (const b of set) {
        if (a === b) continue;
        const lack = a.reach + b.reach + STRAIT - angle(a.middle, b.middle);
        if (lack <= 0) continue;
        const away = a.middle.map((v, k) => v - b.middle[k]);
        a.middle = unit(a.middle.map((v, k) => v + away[k] * lack * 0.12));
        a.middle[1] = Math.max(-0.72, Math.min(0.72, a.middle[1]));
        a.middle = unit(a.middle);
      }
    }
  }

  /** Whose land a place is and how far from the coast: above 0 is land. */
  land(p: Place): [number, number] {
    let best = -1, high = -Infinity;
    this.continents.forEach((c, g) => {
      if (!c) return;
      const off = angle(p, c.middle), h = off > c.reach * 1.75 ? c.reach - off : c.reach * (1 + rough(p, g * 7.3)) - off;
      if (h > high) [best, high] = [g, h];
    });
    return [best, high];
  }

  /** A place on the land of a folder, near to another one if there is one. */
  somewhere(group: number, rnd: Random, near?: Place): Place {
    const c = this.continents[group];
    if (!c) return [0, 1, 0];
    const from = unit(near ?? c.middle), wide = near ? 0.075 : c.reach * 1.3;
    const side = unit(Math.abs(from[1]) < 0.9 ? [from[2], 0, -from[0]] : [1, 0, 0]), up = [from[1] * side[2] - from[2] * side[1], from[2] * side[0] - from[0] * side[2], from[0] * side[1] - from[1] * side[0]];
    for (let i = 0; i < 60; i++) {
      // Around a note the houses stand closer together.
      const off = near ? wide * rnd() ** 1.7 : Math.acos(1 - rnd() * (1 - Math.cos(wide))), a = rnd() * 6.2832, s = Math.sin(off);
      const p = from.map((v, k) => v * Math.cos(off) + (side[k] * Math.cos(a) + up[k] * Math.sin(a)) * s);
      const [own, high] = this.land(p);
      if (own === group && high > 0.035) return p;
    }
    return from;
  }

  /** The map the graphics card draws from: the colour of the land, and its height around the coast. */
  map(colors: number[][], width = 256, height = 128): Uint8Array {
    const out = new Uint8Array(width * height * 4);
    for (let y = 0; y < height; y++) {
      const up = Math.cos(((y + 0.5) / height) * Math.PI), s = Math.sqrt(1 - up * up);
      for (let x = 0; x < width; x++) {
        const a = ((x + 0.5) / width - 0.5) * 2 * Math.PI, [g, high] = this.land([s * Math.cos(a), up, s * Math.sin(a)]);
        const rgb = colors[g] ?? [0.5, 0.5, 0.5], at = (y * width + x) * 4;
        for (let k = 0; k < 3; k++) out[at + k] = Math.round(Math.min(1, rgb[k]) * 255);
        out[at + 3] = g < 0 ? 0 : Math.round(Math.max(0, Math.min(1, 0.5 + high * 1.2)) * 255);
      }
    }
    return out;
  }
}

/** The same kind of map for a star or a gas giant: the colour of the nearest notes. */
export function patches(places: ArrayLike<number>, groups: number[], colors: number[][], width = 128, height = 64): Uint8Array {
  const out = new Uint8Array(width * height * 4), step = Math.max(1, Math.floor(groups.length / 500)), some: { p: Place; g: number }[] = [];
  for (let i = 0; i < groups.length; i += step) some.push({ p: unit([places[i * 6], places[i * 6 + 1], places[i * 6 + 2]]), g: groups[i] });
  for (let y = 0; y < height; y++) {
    const up = Math.cos(((y + 0.5) / height) * Math.PI), s = Math.sqrt(1 - up * up);
    for (let x = 0; x < width; x++) {
      const a = ((x + 0.5) / width - 0.5) * 2 * Math.PI, d = [s * Math.cos(a), up, s * Math.sin(a)], sum = [0, 0, 0, 1e-6];
      for (const o of some) {
        const w = Math.max(0, dot(o.p, d)) ** 40, rgb = colors[o.g];
        for (let k = 0; k < 3; k++) sum[k] += rgb[k] * w;
        sum[3] += w;
      }
      for (let k = 0; k < 3; k++) out[(y * width + x) * 4 + k] = Math.round(Math.min(1, sum[k] / sum[3]) * 255);
      out[(y * width + x) * 4 + 3] = 255;
    }
  }
  return out;
}

/** How far the outline of the brain is from its middle in every direction, written into the fourth part of a map. */
export function outline(map: Uint8Array, cortex: Int16Array, width = 128, height = 64): void {
  const far = new Float32Array(width * height), n = cortex.length / 6;
  for (let i = 0; i < n; i++) {
    const x = cortex[i * 6 + 3] / 20000, y = cortex[i * 6 + 4] / 20000 - 0.1, z = cortex[i * 6 + 5] / 20000, r = Math.hypot(x, y, z), up = Math.acos(y / r) / Math.PI, a = Math.atan2(z, x) / (2 * Math.PI) + 0.5;
    const at = Math.min(height - 1, Math.floor(up * height)) * width + Math.min(width - 1, Math.floor(a * width));
    far[at] = Math.max(far[at], r);
  }
  // Empty places and rough ones take on what is around them.
  let now = far;
  for (let round = 0; round < 7; round++) {
    const next = new Float32Array(now.length);
    for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
      let sum = 0, count = 0;
      const wide = Math.min(8, Math.round(1 / Math.max(0.12, Math.sin(((y + 0.5) / height) * Math.PI))));
      for (let j = -1; j <= 1; j++) for (let k = -wide; k <= wide; k++) {
        const v = now[Math.max(0, Math.min(height - 1, y + j)) * width + ((x + k + width) % width)];
        if (v > 0) { sum += v; count++; }
      }
      next[y * width + x] = count ? sum / count : 0;
    }
    now = next;
  }
  now.forEach((v, i) => { map[i * 4 + 3] = Math.round(Math.min(1, v / 1.4) * 255); });
}

/** Colours from the bottom to the top, for something that stands upright. */
export function upright(places: ArrayLike<number>, groups: number[], colors: number[][], tall: number, height = 64): Uint8Array {
  const out = new Uint8Array(height * 4);
  for (let y = 0; y < height; y++) {
    const at = ((y + 0.5) / height - 0.5) * 2 * tall, sum = [0, 0, 0, 1e-6];
    for (let i = 0; i < groups.length; i++) {
      const w = Math.exp(-(((places[i * 6 + 1] - at) / 0.09) ** 2));
      for (let k = 0; k < 3; k++) sum[k] += colors[groups[i]][k] * w;
      sum[3] += w;
    }
    for (let k = 0; k < 3; k++) out[y * 4 + k] = Math.round(Math.min(1, sum[k] / sum[3]) * 255);
    out[y * 4 + 3] = 255;
  }
  return out;
}
