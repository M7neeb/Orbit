import { api } from './api';
import { brain } from './brain/brain.svelte';
import { Setting } from './setting.svelte';

type Kind = 'vault' | 'folder' | 'repo';
/** A folder in a brain. */
export type Folder = { id: number; mind: number; name: string; kind: Kind; path: string | null; files: number; offline: boolean; auto: boolean; problem: string | null; reading: { done: number; total: number } | null };
export type Mind = { id: number; name: string; color: string; shape: string; auto: boolean; offline: boolean; edit: boolean; partly: boolean };
/** `brains` holds the numbers of the folders, so a chat can also see only a part of a brain. */
export type Sees = { own: boolean; brains: number[] };
export type Place = { name: string; path: string; kind: Kind };
type Known = { brains: Folder[]; minds: Mind[]; usual: Sees; online: boolean; vaults: { name: string; path: string }[] };

class Brains extends Setting<Known> {
  private again: ReturnType<typeof setTimeout> | undefined;
  constructor() { super('/api/brains'); }
  folders(mind: number): Folder[] { return this.data?.brains.filter((b) => b.mind === mind) ?? []; }

  /** Reads the list, and goes on while files are being read. Then the picture is drawn with what is new. */
  async follow(rounds = 1): Promise<void> {
    clearTimeout(this.again);
    await this.load();
    const reading = this.data?.brains.some((b) => b.reading);
    if (reading || rounds > 0) this.again = setTimeout(() => void this.follow(reading ? 1 : rounds - 1), 1500);
    else await brain.load();
  }
  async edit(path: string, body?: unknown, method?: string): Promise<boolean> {
    const done = await this.change(path, body, { method, whole: true });
    if (done) { void brain.load(); void this.follow(); }
    return done;
  }
}
export const brains = new Brains();
export const KINDS: Record<Kind, string> = { vault: 'Obsidian vault', folder: 'Folder with notes', repo: 'Repo' };
export const count = (b: Folder) => (b.reading ? (!b.reading.total ? 'reading' : `reading ${b.reading.done} of ${b.reading.total} files`) : `${b.files.toLocaleString('en-GB')} ${b.files === 1 ? 'file' : 'files'}`);

/** "your memory, Mind and game" */
export function named(sees: Sees, all: Folder[], minds: Mind[]): string {
  const names = sees.own ? ['your memory'] : [];
  for (const m of minds) {
    const own = all.filter((b) => b.mind === m.id), seen = own.filter((b) => sees.brains.includes(b.id));
    if (seen.length) names.push(seen.length === own.length ? m.name : seen.length === 1 ? seen[0].name : `a part of ${m.name}`);
  }
  if (!names.length) return 'only this chat';
  if (names.length > 3) return `${names.slice(0, 2).join(', ')} and ${names.length - 2} more`;
  return names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
}

export type Note = { title: string; brain: string; path: string; text: string; code: boolean };
/** `key` is what a dot of the brain is called: b3:Plans/Trip.md */
export const readNote = (key: string) => {
  const [, id, path] = /^b(\d+):([\s\S]+)$/.exec(key) ?? [];
  return api<Note>(`/api/brains/${id}/note?path=${encodeURIComponent(path ?? '')}`);
};
/** A note without what only Obsidian needs. */
export const plainNote = (text: string) => text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '').replace(/!?\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, name, said) => said ?? name);
