/** Where a dot can be in each shape. A point has six numbers: its place, and its place in the smooth young brain. */
export type ShapeName = 'brain' | 'planet' | 'galaxy' | 'hole';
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
    planet() {
      if (rnd() < 0.3) {
        for (;;) {
          const a = rnd() * 6.283, r = 1.32 + 0.62 * Math.sqrt(rnd());
          if (Math.abs(r - 1.62) > 0.035) return same(Math.cos(a) * r, Math.sin(a) * r * 0.34 + bell() * 0.006, Math.sin(a) * r * 0.94);
        }
      }
      for (;;) {
        const d = direction();
        const land = Math.sin(3.1 * d[0] + 2 * Math.sin(2.7 * d[1] + 1)) + Math.sin(4.2 * d[2] + 1.7 * Math.sin(3 * d[0])) > 0.25;
        const r = land ? 0.93 : 0.9;
        if (rnd() < (land ? 1 : 0.16)) return same(d[0] * r, d[1] * r, d[2] * r);
      }
    },
    galaxy() {
      if (rnd() < 0.2) {
        const d = direction(), r = Math.abs(bell()) * 0.42;
        return same(d[0] * r, d[1] * r * 0.7, d[2] * r);
      }
      const t = rnd() ** 0.72, a = Math.floor(rnd() * 3) * 2.094 + t * 4.6 + bell() * (0.34 - 0.12 * t), r = 0.16 + t * 1.6;
      return same(Math.cos(a) * r, bell() * 0.09 * (1.2 - t), Math.sin(a) * r);
    },
    hole() {
      const a = rnd() * 6.283;
      if (rnd() < 0.24) {
        const r = 0.6 + Math.abs(bell()) * 0.07;
        return same(Math.cos(a) * r, Math.sin(a) * r, bell() * 0.02);
      }
      const r = 0.66 + 1.35 * rnd() ** 2.1;
      return same(Math.cos(a) * r, bell() * 0.016 * r + Math.max(0, 0.09 - (r - 0.66) * 0.2) * Math.sin(a * 3) * 0.3, Math.sin(a) * r);
    },
  };
  return makers[shape];
}
