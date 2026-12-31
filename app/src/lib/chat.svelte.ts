import { api, ApiError, lines } from './api';
import type { Sees } from './brains.svelte';
import { MOST, upload, type Sent } from './files';
import { reader } from './reader.svelte';
import { view } from './view.svelte';

export type Stats = { prompt_tokens: number; output_tokens: number; read_per_s: number | null; write_per_s: number | null; seconds: number; context: number; estimated: boolean; model?: string; cut_off?: boolean };
export type Used = { id: string; title: string };
export type Step = { id: number; tool: string; label: string; state: 'running' | 'done' | 'failed' | 'asked'; detail?: string; image?: string; undo?: number; diff?: string; added?: number; removed?: number; search?: string; files?: { name: string; folder: string }[] };
export type Draft = { from: string; to: string; subject: string; text: string; account?: string | null; reply_to?: number | null };
export type Ask = { id: string; kind: string; text?: string; draft?: Draft; goes_on?: boolean; always?: boolean; state: 'open' | 'answered' | 'gone' };
export type Source = { title: string; url: string };
type Work = { steps?: Step[]; asks?: Ask[]; sources?: Source[] };
export type Message = Work & { id: number; role: 'user' | 'assistant'; content: string; created_at?: string; status?: string; error?: string | null; stats?: Stats | null; thinking?: string | null; used?: Used[]; summary?: number; files?: Sent[] };
export type Pick = { id: string; name: string; online: boolean };
export type Conversation = { id: string; title: string; updated_at: string; running: boolean };
export type Phase = 'start' | 'searching' | 'waiting' | 'loading' | 'reading' | 'thinking' | 'writing' | 'working';
export type Live = Required<Work> & { phase: Phase; done: number; total: number; text: string; thinking: string; stats: Stats | null; used: Used[]; since: number; lost: boolean; stopping: boolean; compact: boolean };

type Event =
  | { type: 'start'; user_id: number; answer_id: number; question: string; files?: Sent[]; replaces: number | null; compact: boolean; elapsed: number }
  | { type: 'searching' | 'waiting' | 'loading' | 'ping' }
  | { type: 'reading'; done: number; total: number }
  | { type: 'thinking' | 'text'; text: string }
  | { type: 'used'; items: Used[] }
  | { type: 'step'; step: Step }
  | { type: 'ask'; ask: Ask }
  | { type: 'sources'; sources: Source[] }
  | { type: 'stats' | 'done'; stats: Stats }
  | { type: 'end'; status: string; error: string | null; kept_old: boolean };

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
const newId = () => 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
const says = (error: unknown) => (error instanceof Error ? error.message : String(error));

class Chat {
  id = $state(newId());
  messages = $state<Message[]>([]);
  conversations = $state<Conversation[]>([]);
  live = $state<Live | null>(null);
  /** Something went wrong that does not belong to one answer. */
  problem = $state('');
  /** What a command had to say. */
  note = $state('');
  loading = $state(false);
  /** Undefined until the PC has said it. */
  model = $state<string | null | undefined>(undefined);
  think = $state(false);
  draft = $state('');
  /** The message that is being changed. */
  editing = $state<number | null>(null);
  /** The brains ORBIT may look into in this chat. Null in a new chat where nothing was chosen. */
  sees = $state.raw<Sees | null>(null);
  choosing = $state(false);
  /** Whether this chat may use the internet. Null in a new chat where nothing was chosen. */
  web = $state<boolean | null>(null);
  webUsually = $state(true);
  /** The model of this chat. Null is the usual one. */
  pick = $state.raw<Pick | null>(null);
  /** The repo this chat works in. */
  project = $state<number | null>(null);
  /** Photos and files that go with the next message. */
  files = $state<Sent[]>([]);
  adding = $state(0);
  /** Written while ORBIT was still answering; it is sent right after. */
  next = $state<{ text: string; files: Sent[] } | null>(null);
  /** Goes up whenever ORBIT may hold something new. */
  changed = $state(0);
  private watcher: AbortController | null = null;
  private thinkChosen = false;
  /** A yes came while the answer was still being written. */
  private goesOn = false;
  private thinkUsually = false;
  private warmed = 0;
  /** Questions that were answered here. A list that was on its way at that moment still calls them open. */
  private decided = new Map<string, Ask['state']>();

  get title(): string { return this.conversations.find((c) => c.id === this.id)?.title ?? 'New chat'; }
  get lastAnswer(): Message | undefined { return this.messages.findLast((m) => m.role === 'assistant' && !m.summary); }

  async refresh(): Promise<void> {
    try {
      const found = await api<{ conversations: Conversation[]; model: string | null; think: boolean; web: boolean }>('/api/conversations');
      this.conversations = found.conversations;
      this.model = found.model;
      this.thinkUsually = found.think;
      this.webUsually = found.web;
      if (!this.thinkChosen) this.think = found.think;
    } catch (error) {
      this.problem = says(error);
    }
  }

  setThink(on: boolean): void {
    this.think = on;
    this.thinkChosen = true;
  }
  /** After a change in the settings. */
  useDefaults(): void {
    this.thinkChosen = false;
    void this.refresh();
  }

  setSees(sees: Sees): void {
    const id = this.id, before = this.sees;
    this.sees = sees;
    // A new chat takes it along with its first message.
    if (!this.messages.length && !this.live) return;
    api<Sees>('/api/chat/sees', { conversation_id: id, ...sees }).catch((error) => {
      if (this.id !== id) return;
      this.sees = before;
      this.problem = says(error);
    });
  }

  /** One choice of this chat. A new chat takes it along with its first message. */
  private async choose(path: string, body: object, back: () => void): Promise<void> {
    const id = this.id;
    if (!this.messages.length && !this.live) return;
    try {
      const got = await api<{ sees?: Sees }>(path, { conversation_id: id, ...body });
      if (this.id === id && got.sees) this.sees = got.sees;
    } catch (error) {
      if (this.id !== id) return;
      back();
      this.problem = says(error);
    }
  }
  setWeb(on: boolean): void {
    const before = this.web;
    this.web = on;
    void this.choose('/api/chat/web', { on }, () => { this.web = before; });
  }
  setModel(pick: Pick | null): void {
    const before = this.pick;
    this.pick = pick;
    void this.choose('/api/chat/model', { model: pick?.id ?? null }, () => { this.pick = before; });
  }
  setProject(project: number | null): void {
    const before = this.project;
    this.project = project;
    void this.choose('/api/chat/project', { project }, () => { this.project = before; });
  }

  async add(files: Iterable<File>): Promise<void> {
    const id = this.id;
    this.problem = '';
    for (const file of files) {
      if (this.files.length + this.adding >= MOST) { this.problem = `Not more than ${MOST} files fit in one message.`; return; }
      this.adding++;
      try {
        const sent = await upload(file);
        if (this.id === id) this.files = [...this.files, sent];
      } catch (error) {
        if (this.id === id) this.problem = says(error);
      }
      this.adding--;
    }
  }
  takeOut(number: string): void {
    this.files = this.files.filter((f) => f.id !== number);
    // One that belongs to a message being changed stays with it until that is sent.
    if (this.editing === null) api(`/api/chat/files/${encodeURIComponent(number)}`, undefined, 'DELETE').catch(() => {});
  }

  fresh(): void {
    this.leave();
    this.id = newId();
    this.messages = [];
    this.loading = false;
  }

  /** Opens a chat on the chat screen, from anywhere. */
  async show(id: string): Promise<void> {
    view.go('chat', id);
    if (id !== this.id) await this.open(id);
  }

  async open(id: string): Promise<void> {
    this.leave();
    this.id = id;
    this.messages = [];
    this.loading = true;
    // Begun on another device since the list was read.
    if (!this.conversations.some((c) => c.id === id)) void this.refresh();
    await this.sync(id);
    if (this.id === id) this.loading = false;
  }

  /** Looks away; the answer goes on. */
  private leave(): void {
    this.watcher?.abort();
    this.watcher = null;
    this.live = null;
    this.goesOn = false;
    this.editing = null;
    this.sees = this.web = this.project = this.pick = this.next = null;
    this.files = [];
    this.choosing = false;
    this.problem = this.note = '';
    // Chosen for one chat only.
    this.thinkChosen = false;
    this.think = this.thinkUsually;
  }

  private async sync(id: string): Promise<void> {
    try {
      const { messages, running, sees, web, project, model } = await api<{ messages: Message[]; running: boolean; sees: Sees; web: boolean; project: number | null; model: Pick | null }>(`/api/history?limit=200&conversation_id=${encodeURIComponent(id)}`);
      if (this.id !== id) return;
      for (const ask of messages.flatMap((m) => m.asks ?? [])) if (ask.state === 'open') ask.state = this.decided.get(ask.id) ?? 'open';
      this.messages = messages.filter((m) => m.status !== 'running');
      if (messages.length) [this.sees, this.web, this.project, this.pick] = [sees, web, project, model];
      if (running && !this.watcher) void this.watch(id, null);
    } catch (error) {
      if (this.id === id) this.problem = says(error);
    }
  }

  /** Sends what is typed, or `ready` from another screen; then the typed text stays as it is. */
  async send(ready?: string): Promise<void> {
    const text = (ready ?? this.draft).trim(), files = ready === undefined ? this.files : [];
    if (!text && !files.length || this.live) return;
    const edit = ready === undefined ? this.editing : null, before = this.messages;
    if (edit !== null) this.messages = before.slice(0, before.findIndex((m) => m.id === edit));
    this.messages = [...this.messages, { id: 0, role: 'user', content: text, files }];
    if (ready === undefined) [this.draft, this.editing, this.files] = ['', null, []];
    const refused = await this.watch(this.id, { message: text, think: this.think, ...(edit !== null && { edit_of: edit }), ...(files.length && { files: files.map((f) => f.id) }), ...(!before.length && { ...(this.sees && { sees: this.sees }), ...(this.web !== null && { web: this.web }), ...(this.project !== null && { project: this.project }), ...(this.pick && { model: this.pick.id }) }) });
    if (refused === null) return;
    // Nothing was sent: what was typed must not be lost.
    this.messages = before;
    if (!this.draft) [this.draft, this.editing] = [text, edit];
    if (!this.files.length) this.files = files;
  }

  /** Keeps what is typed until the answer is there. */
  later(): void {
    const text = this.draft.trim();
    if (!text && !this.files.length) return;
    this.next = { text: [this.next?.text, text].filter(Boolean).join('\n\n'), files: [...(this.next?.files ?? []), ...this.files] };
    this.draft = '';
    this.files = [];
  }
  /** Back into the message box, to change it. */
  recall(): void {
    if (!this.next) return;
    this.draft = [this.next.text, this.draft].filter(Boolean).join('\n\n');
    this.files = [...this.next.files, ...this.files];
    this.next = null;
  }

  /** Sums the chat up, so the model does not have to read all of it again. */
  async compact(keep = ''): Promise<void> {
    if (!this.live) await this.watch(this.id, { message: keep, compact: true });
  }

  async retry(id: number): Promise<void> {
    if (this.live) return;
    const before = this.messages;
    this.messages = before.filter((m) => m.id !== id);
    if ((await this.watch(this.id, { think: this.think, retry_of: id })) !== null) this.messages = before;
  }

  /** Somebody begins to type: the model can be loaded meanwhile. Nobody has to know when that fails. */
  warm(): void {
    if (this.live || Date.now() - this.warmed < 60_000) return;
    this.warmed = Date.now();
    api('/api/chat/warm', { conversation_id: this.id }).catch(() => {});
  }

  edit(message: Message): void {
    if (this.live) return;
    this.editing = message.id;
    this.draft = message.content;
    this.files = message.files ?? [];
  }

  cancelEdit(): void {
    this.editing = null;
    this.draft = '';
    this.files = [];
  }

  async stop(): Promise<void> {
    if (!this.live) return;
    this.live.stopping = true;
    try {
      await api('/api/chat/stop', { conversation_id: this.id });
    } catch (error) {
      this.problem = says(error);
      if (this.live) this.live.stopping = false;
    }
  }

  /** Yes or no to something ORBIT asked first. Returns what to offer next, such as stopping a planned shutdown. */
  async decide(ask: Ask, yes: boolean, always = false): Promise<{ taken: boolean; cancelPower: boolean; image: string }> {
    const id = this.id;
    let next = { taken: false, cancelPower: false, image: '' };
    this.problem = '';
    try {
      const done = await api<{ pc?: { cancel_power?: boolean; image?: string } }>(ask.kind === 'pc' ? '/api/pc/confirm' : '/api/ask', { id: ask.id, yes, ...(always && { always }) });
      next = { taken: true, cancelPower: done.pc?.cancel_power ?? false, image: done.pc?.image ?? '' };
      ask.state = 'answered';
    } catch (error) {
      this.problem = says(error);
      if (error instanceof ApiError && [403, 409, 410].includes(error.status)) ask.state = 'gone';
    }
    if (ask.state !== 'open') this.decided.set(ask.id, ask.state);
    if (this.id === id && !this.live) await this.sync(id);
    this.changed++;
    // The model asked for this to go on with, so it hears what came of it.
    if (yes && next.taken && ask.goes_on && this.id === id) {
      if (this.live) this.goesOn = true;
      else void this.send('Go on');
    }
    return next;
  }

  async rename(id: string, title: string): Promise<void> {
    try {
      await api(`/api/conversations/${encodeURIComponent(id)}`, { title }, 'PUT');
    } catch (error) {
      this.problem = says(error);
    }
    await this.refresh();
  }

  async remove(id: string): Promise<void> {
    try {
      await api(`/api/conversations/${encodeURIComponent(id)}`, undefined, 'DELETE');
      if (id === this.id) this.fresh();
      this.changed++;
    } catch (error) {
      this.problem = says(error);
    }
    await this.refresh();
  }

  /** Follows one answer to its end, also over a broken connection. Returns why ORBIT refused, or null. */
  private async watch(id: string, ask: object | null): Promise<string | null> {
    const control = new AbortController();
    this.watcher = control;
    this.problem = this.note = '';
    this.live = { phase: 'start', done: 0, total: 0, text: '', thinking: '', stats: null, used: [], steps: [], asks: [], sources: [], since: performance.now(), lost: false, stopping: false, compact: false };
    let begun = ask === null, pause = 500;
    for (;;) {
      try {
        const source = begun ? lines<Event>(`/api/chat/stream/${encodeURIComponent(id)}`, undefined, control.signal)
          : lines<Event>('/api/chat/stream', { conversation_id: id, ...ask }, control.signal);
        for await (const event of source) {
          if (control.signal.aborted) return null;
          begun = true;
          pause = 500;
          if (event.type === 'end') return await this.finish(id, control, event);
          this.take(event);
        }
      } catch (error) {
        if (control.signal.aborted) return null;
        const status = error instanceof ApiError ? error.status : 0;
        if (!begun && status) {
          this.live = null;
          this.watcher = null;
          return (this.problem = says(error));
        }
        if (begun && status === 404) return await this.finish(id, control, null);
        if (!begun) {
          // No connection. It may still have arrived, so look before giving the text back.
          const text = (ask as { message?: string }).message;
          const arrived = await api<{ running: boolean; messages: Message[] }>(`/api/history?limit=2&conversation_id=${encodeURIComponent(id)}`)
            .then((h) => h.running || (text !== undefined && h.messages.at(-2)?.content === text && h.messages.at(-1)?.role === 'assistant'), () => false);
          if (control.signal.aborted) return null;
          if (!arrived) {
            this.live = null;
            this.watcher = null;
            return (this.problem = says(error));
          }
          begun = true;
        }
      }
      if (this.live) this.live.lost = true;
      await wait(pause);
      if (control.signal.aborted) return null;
      pause = Math.min(8000, pause * 2);
    }
  }

  private take(event: Exclude<Event, { type: 'end' }>): void {
    const live = this.live;
    if (!live) return;
    live.lost = false;
    switch (event.type) {
      case 'start': {
        Object.assign(live, { phase: 'start', text: '', thinking: '', used: [], steps: [], asks: [], sources: [], stats: null, done: 0, total: 0, compact: event.compact, since: performance.now() - event.elapsed * 1000 });
        if (event.compact) break;
        const rest = this.messages.filter((m) => m.id !== event.replaces && m.id !== 0 && m.id < event.user_id);
        this.messages = [...rest, { id: event.user_id, role: 'user', content: event.question, files: event.files ?? [] }];
        void this.refresh();
        break;
      }
      case 'searching': case 'waiting': case 'loading': live.phase = event.type; break;
      case 'reading': Object.assign(live, { phase: 'reading', done: event.done, total: event.total }); break;
      case 'thinking': live.phase = 'thinking'; live.thinking += event.text; break;
      case 'text': live.phase = 'writing'; live.text += event.text; break;
      case 'used': live.used = event.items; break;
      case 'step':
        if (event.step.state === 'running') live.phase = 'working';
        live.steps[event.step.id] = event.step;
        break;
      case 'ask': live.asks.push(event.ask); break;
      case 'sources': live.sources = event.sources; for (const s of [...event.sources].reverse()) reader.remember(s); break;
      case 'stats': case 'done': live.stats = event.stats; break;
    }
  }

  private async finish(id: string, control: AbortController, end: Extract<Event, { type: 'end' }> | null): Promise<null> {
    const compact = this.live?.compact;
    this.watcher = null;
    await this.sync(id);
    if (control.signal.aborted || this.id !== id) return null;
    // The chat got long, and summing it up has begun.
    if (!this.watcher) this.live = null;
    if (end?.kept_old && end.status === 'failed') this.problem = `${compact ? 'The chat was not summed up.' : 'The old answer stays.'} ${end.error ?? ''}`.trim();
    this.changed++;
    await this.refresh();
    if (this.live || this.id !== id) return null;
    if (this.goesOn) {
      this.goesOn = false;
      void this.send('Go on');
    } else if (this.next) {
      // After a stop or an error it goes back into the box, so nothing is sent that no longer fits.
      const draft = this.draft, kept = this.files;
      this.draft = '';
      this.files = [];
      this.recall();
      if (end?.status === 'done') void this.send();
      if (draft) this.draft = [this.draft, draft].filter(Boolean).join('\n\n');
      if (kept.length) this.files = [...this.files, ...kept];
    }
    return null;
  }
}

export const chat = new Chat();
