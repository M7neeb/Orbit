/** Where the brains stand: the smallest ones are moons, the others planets, and with enough of them the largest is the sun. */
import type { ShapeName } from './shapes';

/** How far each shape reaches from its middle. */
export const REACH: Record<ShapeName, number> = { brain: 1.05, planet: 1.08, ringed: 1.95, star: 1.35, galaxy: 1.78, hole: 2.02, dna: 1.7, tree: 1.35 };
/** Smaller than this nobody could hit it. */
const SMALLEST = 0.36;
const GAP = 0.13;
/** From this many on there is a sun. */
const SOLAR = 4;

export type Role = 'sun' | 'planet' | 'moon';
/** parent: the one it goes around, or -1. */
export type Spot = { role: Role; parent: number; ring: number; angle: number; speed: number; lean: number; radius: number };
export type Space = { spots: Spot[]; reach: number };

export const among = (size: number) => Math.max(SMALLEST, size);

export function arrange(sizes: number[]): Space {
  const radius = sizes.map(among), order = sizes.map((_, i) => i).sort((a, b) => sizes[b] - sizes[a] || a - b), n = sizes.length;
  const spots: Spot[] = radius.map((r) => ({ role: 'planet', parent: -1, ring: 0, angle: 0, speed: 0, lean: 0, radius: r }));
  if (!n) return { spots, reach: 1 };
  const middle = order[0], solar = n >= SOLAR;
  if (solar) { spots[middle].role = 'sun'; spots[middle].radius = Math.max(spots[middle].radius * 1.3, 0.9); }
  // Two make a planet with a moon, three add another planet.
  const planets = order.slice(1, solar ? 1 + Math.ceil((n - 1) * 0.6) : Math.max(1, n - 1)), moons = order.slice(1 + planets.length);
  const homes = solar ? planets : [middle, ...planets], room = spots.map((s) => s.radius);
  moons.forEach((m, k) => {
    const home = homes[k % homes.length];
    // A moon never outshines its planet.
    spots[m].radius = Math.min(radius[m], spots[home].radius * 0.6);
    spots[m] = { ...spots[m], role: 'moon', parent: home, ring: room[home] + spots[m].radius + GAP * 0.8, angle: k * 2.4 + 0.5, speed: 0.11 / (1 + k * 0.15), lean: 0.12 + (k % 3) * 0.08 };
    room[home] += 2 * spots[m].radius + GAP;
  });
  let edge = room[middle];
  planets.forEach((p, k) => {
    const ring = edge + room[p] + GAP;
    spots[p] = { ...spots[p], parent: middle, ring, angle: 0.3 + k * 2.39996, speed: 0.05 / (1 + k * 0.5), lean: ((k % 3) - 1) * 0.05 };
    edge = ring + room[p];
  });
  return { spots, reach: edge };
}

/** Where one of them is after some time. */
export function placeAt(spots: Spot[], i: number, time: number): [number, number, number] {
  const s = spots[i];
  if (s.parent < 0) return [0, 0, 0];
  const [x, y, z] = placeAt(spots, s.parent, time), a = s.angle + time * s.speed;
  return [x + Math.cos(a) * s.ring, y + Math.sin(a) * s.ring * s.lean, z + Math.sin(a) * s.ring];
}
