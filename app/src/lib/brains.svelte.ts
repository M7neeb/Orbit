import { api } from './api';
import { Setting } from './setting.svelte';

export type Brain = { id: number; name: string; kind: 'vault' | 'folder' | 'repo'; path: string | null; files: number; offline: boolean; auto: boolean; problem: string | null; reading: { done: number; total: number } | null };
export type Sees = { own: boolean; brains: number[] };
type Known = { brains: Brain[]; usual: Sees; online: boolean; vaults: { name: string; path: string }[] };

/** The brains and repos that are connected. */
export const brains = new Setting<Known>('/api/brains');
export const KINDS = { vault: 'Obsidian vault', folder: 'Folder with notes', repo: 'Repo' };
export const count = (b: Brain) => (b.reading ? `reading ${b.reading.done} of ${b.reading.total} files` : `${b.files.toLocaleString('en-GB')} ${b.files === 1 ? 'file' : 'files'}`);

/** "your memory, Mind and game" */
export function named(sees: Sees, all: Brain[]): string {
  const names = [...(sees.own ? ['your memory'] : []), ...all.filter((b) => sees.brains.includes(b.id)).map((b) => b.name)];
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
