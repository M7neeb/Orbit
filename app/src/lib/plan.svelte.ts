import { again, api } from './api';
import { add, iso } from './dates';
import { Trouble } from './trouble.svelte';

export type Project = { id: number; name: string; description: string; due_date: string | null; archived_at: string | null; open_tasks: number; notes: number };
export type Task = { id: number; title: string; project_id: number | null; due_date: string | null; due_time: string | null; remind_at: string | null; done_at: string | null };
export type Appointment = {
  id: number; title: string; date: string; time: string | null; end_time: string | null; place: string; remind_before: number | null;
  calendar: string | null; calendar_name: string | null; color: string | null; editable: boolean; recurring: number; status: string | null; info: string | null;
};
export type Note = { id: number; title: string; body: string; project_id: number | null; updated_at: string };
export type Data = { projects: Project[]; tasks: Task[]; events: Appointment[]; notes: Note[]; today: string };

class Plan extends Trouble {
  data = $state.raw<Data | null>(null);
  /** Goes up when something here was changed, so the brain can follow. */
  changed = $state(0);
  private since = '';
  private asked = 0;
  private latest: Promise<void> | null = null;

  get today(): string { return this.data?.today ?? iso(new Date()); }
  get projects(): Project[] { return this.data?.projects ?? []; }
  project(id: number | null): Project | undefined { return this.projects.find((p) => p.id === id); }

  /** Without a day ORBIT sends the last 30 days and everything ahead. */
  load(since = this.since): Promise<void> {
    this.since = since;
    // Somebody may ask again meanwhile. Whoever waits here then needs that answer, not this one.
    const run: Promise<void> = this.read(++this.asked).then(() => (this.latest === run ? undefined : this.latest!));
    return (this.latest = run);
  }
  private async read(mine: number): Promise<void> {
    try {
      const data = await again<Data>('/api/plan' + (this.since ? `?since=${this.since}` : ''));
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

  /** Makes sure the days from `day` on are there. */
  reach(day: string): void {
    if (day < (this.since || add(this.today, -30))) void this.load(day);
  }

  /** Puts a saved note in place at once, so an older list cannot bring the text before it back. */
  put(note: Note): void {
    this.asked++;
    if (this.data) this.data = { ...this.data, notes: [note, ...this.data.notes.filter((n) => n.id !== note.id)] };
  }

  /** Changes one thing and reads everything again. Returns null when ORBIT refused; the reason is then in `problem`. */
  async change<T = unknown>(method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown): Promise<T | null> {
    let done: T;
    try {
      done = await api<T>('/api/plan/' + path, body, method);
    } catch (error) {
      this.problem = says(error);
      return null;
    }
    this.problem = '';
    await this.load();
    this.changed++;
    return done;
  }
}
const says = (error: unknown) => (error instanceof Error ? error.message : String(error));
export const plan = new Plan();
