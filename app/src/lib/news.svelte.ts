import { api, ApiError, OFFLINE } from './api';
import { say } from './dates';
import { plan } from './plan.svelte';
import { view } from './view.svelte';

type Problem = { code: string; level: 'error' | 'warning'; text: string; fix: string };
type Update = { available: boolean; version: string | null; state: string; progress: number | null; install_requested: boolean; desktop: boolean };
export type Item = { id: string; text: string; more?: string; bad?: boolean; actions: { name: string; run: () => void }[] };
type Reminder = { kind: 'task' | 'event'; id: number };

/** What ORBIT has to say outside of a chat: something is wrong, an update is there, a reminder was tapped. */
class News {
  private problems = $state.raw<Problem[]>([]);
  private update = $state.raw<Update | null>(null);
  private reminder = $state.raw<Reminder | null>(null);
  private failed = $state('');
  private hidden = $state<string[]>([]);
  private timer = 0;

  start(): () => void {
    void this.look();
    const back = () => { if (!document.hidden) void this.look(); };
    document.addEventListener('visibilitychange', back);
    return () => { clearTimeout(this.timer); document.removeEventListener('visibilitychange', back); };
  }
  private async look(): Promise<void> {
    clearTimeout(this.timer);
    let soon = false;
    if (!document.hidden) {
      try {
        this.problems = (await api<{ problems?: Problem[] }>('/api/health')).problems ?? [];
        this.update = await api<Update>('/api/update');
      } catch (error) {
        // Not reachable is worth saying; one odd answer is not.
        if (error instanceof ApiError && error.status === 0) this.problems = [{ code: 'offline', level: 'error', text: OFFLINE, fix: '' }];
        soon = true;
      }
      if (this.reminder && !plan.data) void plan.load();
      soon ||= this.busy || (!!this.reminder && !plan.data);
    }
    this.timer = window.setTimeout(() => void this.look(), soon ? 3000 : 30_000);
  }
  private get busy(): boolean { return !!this.update && (this.update.install_requested || ['downloading', 'installing'].includes(this.update.state)); }

  remind(kind: Reminder['kind'], id: number): void {
    this.failed = '';
    this.reminder = { kind, id };
  }
  private async answer(what: 'done' | 'snooze'): Promise<void> {
    const about = this.reminder;
    if (!about) return;
    try {
      await api(`/api/reminders/${what}`, { ...about, ...(what === 'snooze' && { minutes: 60 }) });
      if (this.reminder === about) this.reminder = null;
      await plan.load();
      plan.changed++;
    } catch (error) {
      this.failed = error instanceof Error ? error.message : String(error);
    }
  }
  private async install(): Promise<void> {
    try { await api('/api/update/install', {}); } catch { view.go('settings', 'updates'); }
    void this.look();
  }

  get items(): Item[] {
    const out: Item[] = [], r = this.reminder, u = this.update;
    const task = r?.kind === 'task' ? plan.data?.tasks.find((t) => t.id === r.id && !t.done_at) : undefined;
    const event = r?.kind === 'event' ? plan.data?.events.find((e) => e.id === r.id) : undefined;
    if (task || event) {
      const day = task ? task.due_date : event!.date, clock = task ? task.due_time : event!.time;
      out.push({ id: 'reminder', text: (task ?? event)!.title, more: this.failed || [day && say(day, plan.today), clock].filter(Boolean).join(', '), bad: !!this.failed,
        actions: [{ name: 'Done', run: () => void this.answer('done') }, { name: 'In 1 hour', run: () => void this.answer('snooze') }] });
    }
    const p = this.problems.find((x) => x.level === 'error') ?? this.problems.find((x) => !this.hidden.includes(x.code));
    // On the way through the first settings this would only repeat what stands there.
    if (p && !(p.code === 'no_model' && view.screen === 'settings')) {
      out.push({ id: p.code, text: p.text, more: p.fix, bad: p.level === 'error', actions: p.level === 'warning' ? [{ name: 'Hide', run: () => { this.hidden.push(p.code); } }] : /model|llama/.test(p.code) ? [{ name: 'Open settings', run: () => view.go('settings', 'model') }] : [] });
    }
    if (u?.desktop && this.busy) out.push({ id: 'update', text: u.state === 'downloading' ? `Downloading the update${u.progress === null ? '' : `, ${u.progress}%`}` : 'Updating. ORBIT starts again by itself.', actions: [] });
    else if (u?.desktop && u.state === 'failed') out.push({ id: 'update', text: 'The update did not work.', bad: true, actions: [{ name: 'Show why', run: () => view.go('settings', 'updates') }] });
    else if (u?.desktop && u.available) out.push({ id: 'update', text: `ORBIT ${u.version} is ready.`, actions: [{ name: 'Install', run: () => void this.install() }, { name: 'What is new', run: () => view.go('settings', 'updates') }] });
    return out;
  }
}
export const news = new News();
