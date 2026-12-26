import { again } from '../api';
import type { BrainData } from './growth';
import type { Report, Scene } from './scene';
import type { ShapeName } from './shapes';

class Brain {
  data = $state.raw<BrainData | null>(null);
  report = $state.raw<Report | null>(null);
  hidden = $state<Record<string, boolean>>({});
  shape = $state<ShapeName>('brain');
  picked = $state<string | null>(null);
  problem = $state('');
  noDrawing = $state(false);
  scene: Scene | null = null;

  async load(): Promise<void> {
    try {
      const data = await again<BrainData>('/api/brain');
      // The same content again needs no new drawing.
      if (data !== this.data && JSON.stringify([data.nodes, data.links]) !== JSON.stringify([this.data?.nodes, this.data?.links])) this.data = data;
      this.problem = '';
    } catch (error) {
      this.problem = error instanceof Error ? error.message : String(error);
    }
  }
  get node() { return this.data?.nodes.find((n) => n.id === this.picked) ?? null; }
}
export const brain = new Brain();
