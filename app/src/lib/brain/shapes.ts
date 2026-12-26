/** Where a dot can be in each shape. A point has six numbers: its place, and its place in the smooth young brain. */
export type ShapeName = 'brain' | 'planet' | 'ringed' | 'star' | 'galaxy' | 'hole' | 'dna' | 'tree';
/** What they are called in the app. */
export const SHAPES: [ShapeName, string][] = [['brain', 'Brain'], ['planet', 'Planet'], ['ringed', 'Ringed planet'], ['star', 'Star'], ['galaxy', 'Galaxy'], ['hole', 'Black hole'], ['dna', 'DNA'], ['tree', 'Tree']];
/** The ball that hides what is behind it. */
export const BALL: Partial<Record<ShapeName, number>> = { planet: 1, ringed: 0.86, star: 0.94, hole: 0.5 };
export type Random = () => number;

export const random = (seed: number): Random => () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;

export function pointMaker(shape: ShapeName, cortex: Int16Array, rnd: Random): () => number[] {
  const bell = () => (rnd() + rnd() + rnd() + rnd() - 2) * 0.87;
  const direction = () => {
    const u = rnd() * 2 - 1, a = rnd() * 6.2832, s = Math.sqrt(1 - u * u);
    return [s * Math.cos(a), u, s * Math.sin(a)];
  };
  const same = (x: number, y: number, z: number) => [x, y, z, x, y, z];
  const young = (x: number, y: number, z: number) => [x, y, z, x * 0.9, y * 0.9, z * 0.9];
  let next = 0;

  const makers: Record<ShapeName, () => number[]> = {
    brain() {
      const part = rnd() * 100;
      if (part > 97.6) { // stem
        const t = rnd(), a = rnd() * 6.28, w = 0.15 - 0.065 * t;
        return young(-0.2 - 0.1 * t - 0.1 * t * t + Math.cos(a) * w, -0.42 - 0.56 * t, Math.sin(a) * w);
      }
      if (part > 84) { // cerebellum, with its fine horizontal folds
        for (;;) {
          const side = rnd() < 0.5 ? -1 : 1, d = direction(), y = d[1];
          const fold = Math.abs(Math.sin(y * 13 + 1.5 * Math.sin(d[0] * 2.2)));
          if (rnd() > fold ** 4 + 0.03 || y > 0.62) continue;
          const k = 0.96 + 0.05 * fold;
          return young(-0.68 + d[0] * 0.4 * k, -0.56 + y * 0.27 * k, side * 0.21 + d[2] * 0.34 * k);
        }
      }
      const count = cortex.length / 6, again = next >= count, i = (next++ % count) * 6;
      return [0, 1, 2, 3, 4, 5].map((k) => cortex[i + k] / 20000 + (again && k < 3 ? bell() * 0.012 : 0));
    },
    // Where on the globe is decided by world.ts; this is only the ball.
    planet() {
      const d = direction();
      return same(d[0], d[1], d[2]);
    },
    ringed() {
      if (rnd() < 0.42) {
        for (;;) {
          const a = rnd() * 6.283, r = 1.18 + 0.74 * Math.sqrt(rnd());
          if (Math.abs(r - 1.58) > 0.04) return same(Math.cos(a) * r, bell() * 0.008, Math.sin(a) * r);
        }
      }
      const d = direction();
      return same(d[0] * 0.88, d[1] * 0.88, d[2] * 0.88);
    },
    star() {
      const d = direction(), high = rnd() < 0.14 ? 1.02 + 0.3 * rnd() ** 2 : 0.97;
      return same(d[0] * high, d[1] * high, d[2] * high);
    },
    dna() {
      const t = rnd() * 2 - 1, turn = t * 7.6, side = rnd() < 0.5 ? 0 : Math.PI, part = rnd();
      if (part < 0.34) {
        // The steps of the ladder, each in one place along it.
        const step = Math.round(t * 23) / 23, a = step * 7.6, k = rnd() * 2 - 1;
        return same(Math.cos(a) * 0.44 * k, step * 1.6, Math.sin(a) * 0.44 * k);
      }
      const a = turn + side + bell() * 0.07, r = 0.46 + bell() * 0.02;
      return same(Math.cos(a) * r, t * 1.6 + bell() * 0.012, Math.sin(a) * r);
    },
    tree() {
      const part = rnd();
      // Every branch carries a crown of its own.
      const n = Math.floor(rnd() * 13), a = n * 2.39996, up = 1 - n / 13, far = 0.35 + 0.5 * Math.sqrt(1 - up * up * 0.8), end = [Math.cos(a) * far, 0.05 + up * 0.85, Math.sin(a) * far];
      if (part < 0.07) {
        const t = 0.45 + 0.55 * rnd(), bow = Math.sin(t * 3.14) * 0.1, w = 0.035 * (1 - t);
        return same(end[0] * t ** 1.3 + bell() * w, -0.25 + (end[1] + 0.25) * t + bow, end[2] * t ** 1.3 + bell() * w);
      }
      const d = direction(), r = (0.3 + 0.08 * Math.sin(n * 7)) * (0.72 + 0.28 * rnd());
      return same(end[0] + d[0] * r, end[1] + Math.abs(d[1]) * r * 0.8 - (d[1] < 0 ? 0.06 : 0), end[2] + d[2] * r);
    },
    galaxy() {
      if (rnd() < 0.1) {
        const d = direction(), r = Math.abs(bell()) * 0.6;
        return same(d[0] * r, d[1] * r * 0.7, d[2] * r);
      }
      const t = rnd() ** 0.62, a = Math.floor(rnd() * 3) * 2.094 + t * 4.6 + bell() * (0.34 - 0.12 * t), r = 0.16 + t * 1.6;
      return same(Math.cos(a) * r, bell() * 0.09 * (1.2 - t), Math.sin(a) * r);
    },
    hole() {
      const a = rnd() * 6.283;
      const r = 0.72 + 1.25 * rnd() ** 1.15;
      return same(Math.cos(a) * r, bell() * 0.016 * r + Math.max(0, 0.09 - (r - 0.66) * 0.2) * Math.sin(a * 3) * 0.3, Math.sin(a) * r);
    },
  };
  return makers[shape];
}
