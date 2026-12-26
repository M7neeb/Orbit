import { describe, expect, it } from 'vitest';
import type { BrainData } from '../src/lib/brain/growth';
import { COLORS, regionLooks } from '../src/lib/brain/looks';
import { arrange, placeAt } from '../src/lib/brain/space';

describe('where the brains stand', () => {
  it('works without any and with one', () => {
    expect(arrange([]).spots).toEqual([]);
    expect(arrange([0.8])).toMatchObject({ ring: 0, reach: 0.8 });
  });
  it('puts the largest in the middle and lets none touch another', () => {
    for (const sizes of [[0.2, 1.4], [0.5, 1, 0.3], [0, 0, 0, 0, 0, 0, 0, 0], [1.4, 1.4, 1.4, 0.1, 0.1, 0.9, 0.4, 1.1, 0.2, 0.3, 1, 1, 0.6, 0.7, 0.8, 0.5]]) {
      const { spots } = arrange(sizes), at = spots.map((s) => placeAt(s, 0.7));
      expect(spots[sizes.indexOf(Math.max(...sizes))].ring).toBe(0);
      for (let i = 0; i < at.length; i++) for (let j = 0; j < i; j++) expect(Math.hypot(at[i][0] - at[j][0], at[i][2] - at[j][2])).toBeGreaterThan(spots[i].radius + spots[j].radius);
    }
  });
});

describe('colours', () => {
  it('start with the colour of the brain and differ inside it', () => {
    const totals = { notes: 0, links: 0, parts: 0 };
    const data = { bodies: [{ id: 'm1', name: 'A', color: 'pink', shape: 'brain', totals }], groups: [1, 2, 3, 4, 5, 6, 7, 8].map((n) => ({ id: `m1:${n}`, name: `${n}`, count: 1, body: 'm1' })) } as unknown as BrainData;
    const looks = regionLooks(data).map((l) => l.css);
    expect(looks[0]).toBe(COLORS.pink.css);
    expect(new Set(looks).size).toBe(8);
  });
});
