import { api, ApiError } from './api';
import { plan, type Note } from './plan.svelte';
import { view } from './view.svelte';

type Text = { title: string; body: string; project_id: number | null };
/** `was` is the version this text started from; null for a note that is not saved yet. */
type Draft = Text & { id: number | null; key: string; was: (Text & { updated_at: string }) | null };
const PAUSE = 600, KEY = 'orbit.note.unsaved';
const newKey = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
const textOf = (n: Text): Text => ({ title: n.title, body: n.body, project_id: n.project_id });

/** The note that is open. It outlives the screen, and what is not saved yet also outlives the page. */
class Notes {
  draft = $state<Draft | null>(null);
  state = $state<'' | 'Saving' | 'Saved' | 'Not saved'>('');
  problem = $state('');
  /** Something he should know that is not an error. */
  news = $state('');
  private dirty = false;
  private timer = 0;
  private saving: Promise<boolean> | null = null;

  constructor() {
    try {
      const left = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Draft | null;
      if (left && typeof left.body === 'string') {
        [this.draft, this.dirty] = [left, true];
        void plan.load().then(() => this.save());
      }
    } catch { /* nothing to bring back */ }
    const now = () => { if (document.hidden) void this.save(); };
    document.addEventListener('visibilitychange', now);
    addEventListener('pagehide', () => void this.save());
  }

  private get worth(): boolean { return !!this.draft && (this.draft.id !== null || !!(this.draft.title.trim() || this.draft.body.trim())); }

  private keep(): void {
    try {
      if (this.dirty && this.worth) localStorage.setItem(KEY, JSON.stringify(this.draft));
      else localStorage.removeItem(KEY);
    } catch { /* full or private: the text is still on the page */ }
  }

  typed(): void {
    this.dirty = true;
    this.state = this.news = '';
    this.keep();
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => void this.save(), PAUSE);
  }

  /** Saves until nothing newer was typed; true when all of it is safe. */
  async save(): Promise<boolean> {
    for (;;) {
      clearTimeout(this.timer);
      if (!this.saving) {
        if (!this.dirty || !this.worth) return true;
        this.dirty = false;
        this.saving = this.send(this.draft!).finally(() => { this.saving = null; });
      }
      if (!(await this.saving)) return false;
    }
  }

  private async send(draft: Draft, address = draft.id === null ? 'new' : String(draft.id)): Promise<boolean> {
    this.state = 'Saving';
    try {
      const text = textOf(draft), first = draft.id === null, note = await this.write(draft);
      draft.id = note.id;
      if (view.screen === 'notes' && view.item === address) view.go('notes', String(note.id), true);
      this.settle(draft, text, note, first);
      plan.put(note);
    } catch (error) {
      if (error instanceof ApiError && draft.id !== null && (error.status === 409 || error.status === 404)) {
        this.news = error.status === 409 ? 'This note was changed on another device. What you wrote here is now a note of its own.' : 'This note was deleted on another device. What you wrote here is now a new note.';
        [draft.id, draft.was, draft.key] = [null, null, newKey()];
        return this.send(draft, address);
      }
      this.dirty = true;
      this.keep();
      this.state = 'Not saved';
      this.problem = error instanceof Error ? error.message : String(error);
      return false;
    }
    this.problem = '';
    if (!this.dirty) this.state = 'Saved';
    this.keep();
    plan.changed++;
    void plan.load();
    return true;
  }

  /** After saving `text` the server has `note`. A part that differs was changed elsewhere, or saved earlier by a page that is gone. */
  private settle(draft: Draft, text: Text, note: Note, first: boolean): void {
    const was = draft.was;
    draft.was = { ...textOf(note), updated_at: note.updated_at };
    if (note.title === text.title.trim()) draft.was.title = text.title;
    const other = (['title', 'body', 'project_id'] as const).filter((key) => draft.was![key] !== text[key]);
    if (!other.length) return;
    // This page wrote the first version too: the newer text only has to follow it.
    if (first) this.dirty = true;
    else if (other.some((key) => draft[key] !== text[key])) draft.was = was;
    else Object.assign(draft, Object.fromEntries(other.map((key) => [key, note[key]])));
  }

  private write(d: Draft): Promise<Note> {
    const { was } = d, body: Partial<Text> & { seen?: string; key?: string } = textOf(d);
    if (d.id === null) body.key = d.key;
    if (d.id !== null && was) {
      for (const key of ['title', 'body', 'project_id'] as const) if (body[key] === was[key]) delete body[key];
      body.seen = was.updated_at;
    }
    return api<Note>('/api/plan/notes' + (d.id === null ? '' : `/${d.id}`), body, d.id === null ? 'POST' : 'PUT', true);
  }

  /** Shows another note, or none. Only after `save()` said yes. */
  show(note: Note | null | 'new', project: number | null = null): void {
    this.draft = note === null ? null : note === 'new' ? { id: null, key: newKey(), title: '', body: '', project_id: project, was: null }
      : { id: note.id, key: '', ...textOf(note), was: { ...textOf(note), updated_at: note.updated_at } };
    this.dirty = false;
    this.state = this.problem = this.news = '';
  }

  async remove(): Promise<boolean> {
    const draft = this.draft;
    clearTimeout(this.timer);
    await this.saving;
    if (!draft) return true;
    if (draft.id !== null && (await plan.change('DELETE', `notes/${draft.id}`)) === null) {
      if (this.dirty) this.typed();
      return false;
    }
    if (this.draft === draft) this.show(null);
    this.keep();
    return true;
  }

  /** The chat or the phone may have changed the open note. Text that is being typed wins. */
  follow(): void {
    const draft = this.draft;
    if (!plan.data || !draft || draft.id === null || this.dirty || this.saving) return;
    const now = plan.data.notes.find((n) => n.id === draft.id);
    if (!now) this.show(null);
    else if (now.updated_at !== draft.was?.updated_at) Object.assign(draft, textOf(now), { was: { ...textOf(now), updated_at: now.updated_at } });
  }
}
export const notes = new Notes();
