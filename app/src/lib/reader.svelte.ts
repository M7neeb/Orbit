import { api } from './api';
import { view } from './view.svelte';

export type Run = { text: string; href?: string };
export type Block = { t: 'h' | 'p' | 'li' | 'quote'; runs: Run[] } | { t: 'img'; src: string; alt: string };
export type Page = { url: string; title: string; blocks: Block[] };
export type Found = { query: string; results: { title: string; url: string; snippet: string }[] };
type Where = { url: string } | { q: string };
type Read = { title: string; url: string; at: string };

const KEY = 'orbit.read';
export const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
};
const recent = (): Read[] => {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
};

/** The reading view: the server sends a page as plain blocks of text, none of its own code. */
class Reader {
  page = $state.raw<Page | null>(null);
  found = $state.raw<Found | null>(null);
  problem = $state('');
  loading = $state(false);
  recent = $state.raw<Read[]>(recent());
  private cache = new Map<string, Page | Found>();
  private asked = 0;

  /** "example.org" is an address, "example org" is a search. */
  where(text: string): Where {
    const isUrl = /^https?:\/\//i.test(text) || (!/\s/.test(text) && /^[\w-]+(\.[\w-]+)+(:\d+)?(\/\S*)?$/.test(text));
    return isUrl ? { url: /^https?:/i.test(text) ? text : `https://${text}` } : { q: text };
  }
  /** Opens it as a step in the history, so back leads to where he was. */
  go(to: Where): void { view.go('web', 'url' in to ? `u:${to.url}` : `q:${to.q}`); }

  async show(item: string | null): Promise<void> {
    const mine = ++this.asked;
    this.problem = '';
    this.loading = false;
    const kind = item?.slice(0, 2), what = item?.slice(2) ?? '';
    if (!item || !what || (kind !== 'u:' && kind !== 'q:')) {
      this.page = this.found = null;
      return;
    }
    let data = this.cache.get(item);
    if (!data) {
      this.page = this.found = null;
      this.loading = true;
      try {
        data = await api<Page | Found>(kind === 'u:' ? `/api/browser/read?url=${encodeURIComponent(what)}` : `/api/browser/search?q=${encodeURIComponent(what)}`);
      } catch (error) {
        if (mine === this.asked) [this.problem, this.loading] = [error instanceof Error ? error.message : String(error), false];
        return;
      }
      // A slower, older answer must not replace a newer one.
      if (mine === this.asked || !this.cache.has(item)) this.cache.set(item, data);
      if (this.cache.size > 40) this.cache.delete(this.cache.keys().next().value!);
      if (mine !== this.asked) return;
      this.loading = false;
    }
    this.page = 'blocks' in data ? data : null;
    this.found = 'blocks' in data ? null : data;
    if (this.page) this.remember(this.page);
  }

  remember(page: { title: string; url: string }): void {
    this.recent = [{ title: page.title, url: page.url, at: new Date().toISOString() }, ...this.recent.filter((r) => r.url !== page.url)].slice(0, 20);
    try {
      localStorage.setItem(KEY, JSON.stringify(this.recent));
    } catch { /* private mode: only for as long as the page is open */ }
  }
}
export const reader = new Reader();
