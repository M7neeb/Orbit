/** Where the brains stand: the largest in the middle, the others on a ring around it. */
import type { ShapeName } from './shapes';

/** How far each shape reaches from its middle. */
export const REACH: Record<ShapeName, number> = { brain: 1.05, planet: 1.95, galaxy: 1.78, hole: 2.02 };
/** Smaller than this nobody could hit it. */
const SMALLEST = 0.32;
const GAP = 0.42;

export type Spot = { ring: number; angle: number; radius: number };
export type Space = { spots: Spot[]; ring: number; reach: number };

export const among = (size: number) => Math.max(SMALLEST, size);

export function arrange(sizes: number[]): Space {
  if (!sizes.length) return { spots: [], ring: 0, reach: 1 };
  const radius = sizes.map(among), middle = radius.indexOf(Math.max(...radius));
  const outside = radius.map((_, i) => i).filter((i) => i !== middle);
  if (!outside.length) return { spots: [{ ring: 0, angle: 0, radius: radius[0] }], ring: 0, reach: radius[0] };
  const widest = Math.max(...outside.map((i) => radius[i]));
  const room = outside.reduce((sum, i) => sum + 2 * radius[i] + GAP, 0);
  const ring = Math.max(radius[middle] + widest + GAP, room / (2 * Math.PI) * 1.08);
  const spots: Spot[] = radius.map((r) => ({ ring: 0, angle: 0, radius: r }));
  // The first two stand left and right, where nothing is in front of them.
  let along = -(2 * radius[outside[0]] + GAP) / room / 2;
  for (const i of outside) {
    const wide = (2 * radius[i] + GAP) / room;
    spots[i] = { ring, angle: (along + wide / 2) * Math.PI * 2, radius: radius[i] };
    along += wide;
  }
  return { spots, ring, reach: ring + widest };
}

export const placeAt = (spot: Spot, turned: number): [number, number, number] =>
  [Math.cos(spot.angle + turned) * spot.ring, 0, Math.sin(spot.angle + turned) * spot.ring];
