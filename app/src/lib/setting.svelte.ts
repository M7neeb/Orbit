import { api } from './api';
import { Trouble } from './trouble.svelte';

const says = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** One group of settings: what the server has, and what went wrong with the last change. */
export class Setting<T> extends Trouble {
  data = $state.raw<T | null>(null);
  busy = $state(false);
  /** Said once after a change that nothing else on the screen shows. */
  note = $state('');
  /** Goes up when a change was refused. Controls are drawn again then, or they would go on showing what was tapped. */
  refused = $state(0);
  private asked = 0;
  constructor(private path: string) { super(); }
  get waiting(): boolean { return this.data === null && !this.problem; }

  async load(): Promise<void> {
    const mine = ++this.asked;
    try {
      const data = await api<T>(this.path);
      if (mine !== this.asked) return;
      this.data = data;
      this.unread = '';
    } catch (error) {
      if (mine === this.asked) this.unread = says(error);
    }
  }

  /** For "Try again": the old reason goes too. */
  retry(): Promise<void> {
    this.problem = '';
    return this.load();
  }

  /** Changes something. The answer is the new state, or it is read again. */
  async change(path: string, body?: unknown, { method, whole = false, note = '' }: { method?: string; whole?: boolean; note?: string } = {}): Promise<boolean> {
    if (this.busy) return false;
    this.busy = true;
    this.note = '';
    try {
      const answer = await api<T>(path, body, method);
      this.problem = '';
      if (whole) {
        this.asked++;
        this.data = answer;
      } else await this.load();
      this.note = note;
      return true;
    } catch (error) {
      this.problem = says(error);
      this.refused++;
      return false;
    } finally {
      this.busy = false;
    }
  }
}
