/** The colours of the brains and of the regions in them. */
import type { BrainData } from './growth';

export type Look = { rgb: [number, number, number]; css: string };
export const COLORS: Record<string, Look> = {
  green: { rgb: [0.2, 0.92, 0.6], css: '#54e3a6' },
  cyan: { rgb: [0.2, 0.8, 1], css: '#62d9f5' },
  amber: { rgb: [1, 0.72, 0.26], css: '#ffd36b' },
  pink: { rgb: [1, 0.32, 0.68], css: '#ff74bd' },
  coral: { rgb: [1, 0.34, 0.24], css: '#ff7a66' },
  blue: { rgb: [0.36, 0.6, 1], css: '#7fb0ff' },
  lime: { rgb: [0.72, 0.95, 0.24], css: '#c3ee62' },
  sand: { rgb: [0.9, 0.78, 0.62], css: '#e6cfae' },
  white: { rgb: [0.82, 0.88, 1], css: '#dfe7f5' },
};
const OWN: Record<string, string> = { chats: 'blue', facts: 'amber', notes: 'green', plans: 'coral', projects: 'pink' };

export const colorOf = (name: string): Look => COLORS[name] ?? COLORS.white;

/** One look per region, in the order of data.groups. The largest region of a brain has the colour of the brain. */
export function regionLooks(data: BrainData): Look[] {
  const names = Object.keys(COLORS).filter((n) => n !== 'white'), used = new Map<string, number>();
  return data.groups.map((g) => {
    if (OWN[g.id]) return COLORS[OWN[g.id]];
    const n = used.get(g.body) ?? 0, first = Math.max(0, names.indexOf(data.bodies.find((b) => b.id === g.body)?.color ?? ''));
    used.set(g.body, n + 1);
    return COLORS[names[(first + n) % names.length]];
  });
}
/** The colour of what ORBIT holds itself: chats, notes, tasks. */
export const lookOf = (group: string): Look => colorOf(OWN[group]);
