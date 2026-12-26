import { describe, expect, it } from 'vitest';
import type { BrainData } from '../src/lib/brain/growth';
import { COLORS, regionLooks } from '../src/lib/brain/looks';
import { random } from '../src/lib/brain/shapes';
import { arrange, placeAt } from '../src/lib/brain/space';
import { World } from '../src/lib/brain/world';

describe('where the brains stand', () => {
  it('works without any and with one', () => {
    expect(arrange([]).spots).toEqual([]);
    expect(arrange([0.8])).toMatchObject({ reach: 0.8, spots: [{ role: 'planet', parent: -1 }] });
  });
  it('makes a moon of the smaller one, then another planet, then a sun', () => {
    const roles = (sizes: number[]) => arrange(sizes).spots.map((s) => `${s.role} ${s.parent}`);
    expect(roles([0.2, 1])).toEqual(['moon 1', 'planet -1']);
    expect(roles([1, 0.7, 0.2])).toEqual(['planet -1', 'planet 0', 'moon 0']);
    expect(roles([0.3, 0.9, 0.5, 1.2])).toEqual(['moon 1', 'planet 3', 'planet 3', 'sun -1']);
  });
  it('lets none ever touch another, wherever they are on their way', () => {
    for (const sizes of [[0.2, 1.4], [0.5, 1, 0.3], [0, 0, 0, 0, 0, 0, 0, 0], [1.4, 1.4, 1.4, 0.1, 0.1, 0.9, 0.4, 1.1, 0.2, 0.3, 1, 1, 0.6, 0.7, 0.8, 0.5]]) {
      const { spots, reach } = arrange(sizes);
      for (const time of [0, 13, 77, 400, 5000]) {
        const at = spots.map((_, i) => placeAt(spots, i, time));
        at.forEach((p, i) => {
          expect(Math.hypot(...p) + spots[i].radius).toBeLessThan(reach * 1.05);
          for (let j = 0; j < i; j++) expect(Math.hypot(...p.map((v, k) => v - at[j][k]))).toBeGreaterThan(spots[i].radius + spots[j].radius);
        });
      }
    }
  });
});

describe('the continents', () => {
  const world = new World([400, 210, 120, 0, 40, 3]);
  const unit = (p: number[]) => { const l = Math.hypot(...p); return p.map((v) => v / l); };
  it('give every folder land of its own and leave sea in between', () => {
    expect(world.continents[3]).toBeNull();
    const rnd = random(5);
    for (const g of [0, 1, 2, 4, 5]) for (let i = 0; i < 40; i++) expect(world.land(unit(world.somewhere(g, rnd)))[0]).toBe(g);
    let sea = 0;
    for (let i = 0; i < 2000; i++) { const y = 1 - (2 * i + 1) / 2000, a = i * 2.39996, s = Math.sqrt(1 - y * y); if (world.land([s * Math.cos(a), y, s * Math.sin(a)])[1] < 0) sea++; }
    expect(sea).toBeGreaterThan(900);
    expect(sea).toBeLessThan(1700);
  });
  it('stay where they are when notes and folders are added', () => {
    const before = world.continents.map((c) => c?.middle);
    world.grow([420, 210, 120, 50, 40, 3]);
    expect(world.continents.map((c) => c?.middle).filter((_, g) => g !== 3)).toEqual(before.filter((_, g) => g !== 3));
    expect(world.continents[3]).not.toBeNull();
  });
  it('make the map the picture is drawn from', () => {
    const map = world.map([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1], [0, 1, 1], [1, 0, 1]], 64, 32), land = map.filter((_, i) => i % 4 === 3 && map[i] > 128).length;
    expect(map.length).toBe(64 * 32 * 4);
    expect(land).toBeGreaterThan(300);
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
