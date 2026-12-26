import { again, api } from '../api';
import type { Body, BrainData } from './growth';
import { colorOf, regionLooks } from './looks';
import type { Report, Scene } from './scene';

const told = (d: BrainData | null) => JSON.stringify([d?.bodies, d?.groups, d?.nodes, d?.links]);

class Brain {
  data = $state.raw<BrainData | null>(null);
  report = $state.raw<Report | null>(null);
  hidden = $state<Record<string, boolean>>({});
  /** The brain that is open. Null shows all of them. */
  open = $state<string | null>(null);
  picked = $state<string | null>(null);
  /** The camera is not where it started. */
  away = $state(false);
  /** The panel for a new brain is open. */
  making = $state(false);
  problem = $state('');
  noDrawing = $state(false);
  scene: Scene | null = null;

  async load(): Promise<void> {
    try {
      const data = await again<BrainData>('/api/brain');
      // The same content again needs no new drawing.
      if (data !== this.data && told(data) !== told(this.data)) this.data = data;
      if (this.open && !this.data?.bodies.some((b) => b.id === this.open)) this.open = null;
      this.problem = '';
    } catch (error) {
      this.problem = error instanceof Error ? error.message : String(error);
    }
  }
  get node() { return this.nodes.get(this.picked ?? '') ?? null; }
  readonly nodes = $derived(new Map((this.data?.nodes ?? []).map((n) => [n.id, n])));
  readonly bodies = $derived(this.data?.bodies ?? []);
  readonly many = $derived(this.bodies.length > 1);
  /** The brain on the screen: the open one, or the only one there is. */
  readonly body = $derived<Body | null>(this.many ? this.bodies.find((b) => b.id === this.open) ?? null : this.bodies[0] ?? null);
  /** What each region is called and its colour. */
  readonly regions = $derived.by(() => {
    const data = this.data, looks = data ? regionLooks(data) : [];
    return new Map((data?.groups ?? []).map((g, i) => [g.id, { ...g, css: looks[i].css, at: i }]));
  });
  /** What each note is linked with. */
  readonly links = $derived.by(() => {
    const out = new Map<string, string[]>();
    const join = (a: string, b: string) => { const l = out.get(a); if (l) { if (!l.includes(b)) l.push(b); } else out.set(a, [b]); };
    for (const [a, b] of this.data?.links ?? []) { join(a, b); join(b, a); }
    return out;
  });
  color(id: string): string { return this.regions.get(this.nodes.get(id)?.group ?? '')?.css ?? colorOf('white').css; }

  enter(id: string | null): void {
    this.picked = null;
    this.making = false;
    this.open = id;
    this.scene?.pick(null);
  }
  go(id: string | null): void {
    this.picked = id;
    this.scene?.pick(id);
  }
  /** Colour and shape are drawn at once and saved behind it. */
  async look(id: string, change: { color?: string; shape?: Body['shape'] }): Promise<void> {
    const before = this.data;
    if (!before) return;
    this.data = { ...before, bodies: before.bodies.map((b) => (b.id === id ? { ...b, ...change } : b)) };
    try {
      if (id === 'own') await api('/api/brains/usual', change);
      else await api(`/api/minds/${id.slice(1)}`, change, 'PUT');
    } catch (error) {
      this.problem = error instanceof Error ? error.message : String(error);
      void this.load();
    }
  }
}
export const brain = new Brain();
