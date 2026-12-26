import { api, ApiError } from './api';
import type { Ask, Draft } from './chat.svelte';
import { Trouble } from './trouble.svelte';

export type Mail = { id: number; account: string; from_name: string; from_addr: string; subject: string; snippet: string; date: string; seen: boolean; bulk: boolean; attachments: string[] };
export type FullMail = Mail & { text: string; to: string[] };
export type Account = { id: string; kind: string; name: string; address: string; problem: string | null };
export type Writing = { to: string; subject: string; text: string; reply_to: number | null; account: string | null; sending?: string };
type Question = Ask & { draft: Draft };

const KEY = 'orbit.mail.draft';
const says = (error: unknown) => (error instanceof Error ? error.message : String(error));
const kept = (): Writing | null => {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? 'null');
  } catch {
    return null;
  }
};
/** A name with a comma or a bracket in it needs quotes in front of the address. */
const label = (name: string, addr: string) => (!name ? addr : /[,;:<>@()[\]"\\]/.test(name) ? `"${name.replace(/[\\"]/g, (c) => '\\' + c)}" <${addr}>` : `${name} <${addr}>`);

class Inbox extends Trouble {
  mails = $state.raw<Mail[] | null>(null);
  accounts = $state.raw<Account[]>([]);
  words = $state('');
  account = $state<string | null>(null);
  open = $state.raw<FullMail | null>(null);
  /** What is being written. It is kept on this device until it is sent or thrown away. */
  writing = $state<Writing | null>(kept());
  /** The finished mail, before it goes out. */
  question = $state.raw<Question | null>(null);
  sent = $state('');
  busy = $state(false);
  fetching = $state(false);
  private asked = 0;
  private wanted = 0;

  /** Something was typed that must not be replaced without asking. */
  get full(): boolean {
    const w = this.writing;
    return !!w && !!(w.text.trim() || (w.reply_to === null && (w.to.trim() || w.subject.trim())));
  }

  async load(): Promise<void> {
    const mine = ++this.asked;
    try {
      const found = await api<{ mails: Mail[]; accounts: Account[] }>(`/api/mail?q=${encodeURIComponent(this.words.trim())}${this.account ? `&account=${encodeURIComponent(this.account)}` : ''}`);
      if (mine !== this.asked) return;
      this.mails = found.mails;
      this.accounts = found.accounts;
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

  /** Asks the mail providers for new mail. */
  async fetch(): Promise<void> {
    if (this.fetching) return;
    this.fetching = true;
    try {
      await api('/api/mail/refresh', {});
    } catch (error) {
      this.unread = says(error);
      return;
    } finally {
      this.fetching = false;
    }
    await this.load();
  }

  async read(id: number | null): Promise<boolean> {
    const mine = ++this.wanted;
    if (id === null) {
      this.open = null;
      return true;
    }
    if (this.open?.id === id) return true;
    this.open = null;
    this.problem = '';
    try {
      const mail = await api<FullMail>(`/api/mail/${id}`);
      if (mine !== this.wanted) return true;
      this.open = mail;
      this.mails = this.mails?.map((m) => (m.id === id ? { ...m, seen: true } : m)) ?? null;
      return true;
    } catch (error) {
      if (mine === this.wanted) this.problem = says(error);
      return false;
    }
  }

  write(start: Partial<Writing> = {}): void {
    if (this.busy) return;
    this.dropQuestion();
    this.writing = { to: '', subject: '', text: '', reply_to: null, account: null, ...start };
    this.sent = this.problem = '';
    this.keep();
  }
  answer(m: FullMail): void {
    this.write({ to: label(m.from_name, m.from_addr), subject: /^\s*(re|aw)\s*:/i.test(m.subject) ? m.subject : `Re: ${m.subject}`, reply_to: m.id, account: m.account });
  }
  keep(): void {
    try {
      if (this.writing) localStorage.setItem(KEY, JSON.stringify(this.writing));
      else localStorage.removeItem(KEY);
    } catch { /* private mode: the draft lives as long as the page */ }
  }
  discard(): void {
    this.dropQuestion();
    this.writing = null;
    this.problem = '';
    this.keep();
  }

  /** The mail as it would go out; nothing is sent yet. */
  async check(): Promise<void> {
    const w = this.writing;
    if (!w || this.busy) return;
    this.busy = true;
    try {
      const { ask } = await api<{ ask: Question }>('/api/mail/draft', { to: w.to.trim(), subject: w.subject.trim(), text: w.text.trim(), reply_to: w.reply_to, account: w.account });
      this.question = ask;
      this.problem = '';
    } catch (error) {
      this.problem = says(error);
    }
    this.busy = false;
  }
  /** Sends it. True once it is out. */
  async send(): Promise<boolean> {
    const question = this.question;
    if (!question || !this.writing || this.busy) return false;
    this.busy = true;
    // Kept with the text, so that a page that never hears the answer can ask what became of it.
    this.writing.sending = question.id;
    this.keep();
    try {
      const done = await api<{ response: string; ask?: Question }>('/api/ask', { id: question.id, yes: true });
      if (done.ask) {
        // It did not go out. The server asks again with the same mail.
        this.question = done.ask;
        this.unlock();
        this.problem = done.response.split('\n')[0];
        return false;
      }
      this.done(done.response);
      return true;
    } catch (error) {
      this.problem = says(error);
      if (error instanceof ApiError && [403, 410].includes(error.status)) {
        this.question = null;
        this.unlock();
      }
    } finally {
      this.busy = false;
    }
    return this.writing?.sending ? this.settle() : false;
  }
  /** Finds out what became of a mail whose answer was lost. True when it did go out. */
  async settle(): Promise<boolean> {
    const w = this.writing;
    if (!w?.sending || this.busy) return false;
    this.busy = true;
    try {
      for (;;) {
        const { state } = await api<{ state: string }>(`/api/mail/draft/${w.sending}`);
        if (state === 'sending') { await new Promise((next) => setTimeout(next, 1500)); continue; }
        if (state === 'sent') { this.done(`Sent to ${w.to}.`); return true; }
        if (state === 'open' && this.question) this.problem = 'It did not go out. Try again.';
        else {
          this.question = null;
          this.problem = state === 'unknown' ? 'ORBIT stopped while sending this mail. Look in your sent mails before you send it again.' : 'This mail did not go out. Your text is still here.';
        }
        this.unlock();
        return false;
      }
    } catch (error) {
      this.problem = says(error);
      return false;
    } finally {
      this.busy = false;
    }
  }
  private unlock(): void {
    if (this.writing) delete this.writing.sending;
    this.keep();
  }
  private done(text: string): void {
    this.question = this.writing = null;
    this.keep();
    [this.sent, this.problem] = [text, ''];
  }
  /** Back to the text. The question is closed, so the old version cannot go out next to the new one. */
  dropQuestion(): void {
    if (this.question) void api('/api/ask', { id: this.question.id, yes: false }).catch(() => {});
    this.question = null;
  }
}
export const inbox = new Inbox();
