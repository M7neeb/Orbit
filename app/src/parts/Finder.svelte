<script lang="ts">
  // Search over everything ORBIT holds. Ctrl + K opens it.
  import { untrack } from 'svelte';
  import { api } from '../lib/api';
  import { chat } from '../lib/chat.svelte';
  import { say } from '../lib/dates';
  import type { Mail } from '../lib/mail.svelte';
  import type { Data } from '../lib/plan.svelte';
  import { view, type Screen } from '../lib/view.svelte';
  import { plain } from '../lib/writing';
  import { PARTS } from '../screens/Settings.svelte';
  import type { IconName } from './Icon.svelte';

  type Hit = { id: string; text: string; what: string; more?: string; run: () => void };
  let { menu, onclose }: { menu: [Screen, string, IconName][]; onclose: () => void } = $props();
  let typed = $state('');
  let at = $state(0);
  let far = $state.raw<{ q: string; hits: Hit[] }>({ q: '', hits: [] });
  let problem = $state('');
  /** Everything planned and written, also what is long over. */
  let plan = $state.raw<Data | null>(null);
  const FEW = 6, MOST = 14;

  $effect(() => { untrack(() => { void api<Data>('/api/plan?since=2000-01-01').then((data) => { plan = data; }).catch((error) => { problem = error instanceof Error ? error.message : String(error); }); }); });
  const q = $derived(typed.trim());
  const words = $derived(q.toLowerCase().split(/\s+/).filter(Boolean));
  const has = (text: string) => words.every((w) => text.toLowerCase().includes(w));
  /** Words that begin with what was typed come before words that only contain it. */
  const starts = (text: string) => words.every((w) => (' ' + text.toLowerCase()).includes(' ' + w));

  const near = $derived.by((): Hit[] => {
    const places: Hit[] = [
      ...menu.map(([id, name]) => ({ id, text: name, what: 'Screen', run: () => view.go(id) })),
      ...PARTS.map((p) => ({ id: `set:${p.id}`, text: p.name, what: 'Setting', run: () => view.go('settings', p.id) })),
    ];
    if (!words.length) return [...chat.conversations.slice(0, FEW).map((c) => ({ id: `chats:${c.id}`, text: c.title, what: 'Chat', run: () => void chat.show(c.id) })), ...places.slice(0, menu.length)];
    const things: Hit[] = [
      ...chat.conversations.filter((c) => has(c.title)).map((c) => ({ id: `chats:${c.id}`, text: c.title, what: 'Chat', run: () => void chat.show(c.id) })),
      ...(plan?.projects ?? []).filter((p) => has(p.name)).map((p) => ({ id: `projects:${p.id}`, text: p.name, what: 'Project', run: () => view.go('tasks', `p${p.id}`) })),
      ...(plan?.notes ?? []).filter((n) => has(`${n.title} ${n.body}`)).map((n) => ({ id: `notes:${n.id}`, text: n.title || plain(n.body).slice(0, 80), what: 'Note', run: () => view.go('notes', String(n.id)) })),
      ...(plan?.tasks ?? []).filter((t) => has(t.title)).map((t) => ({ id: `tasks:${t.id}`, text: t.title, more: t.done_at ? 'Done' : undefined, what: 'Task', run: () => view.go('tasks', String(t.id)) })),
      ...(plan?.events ?? []).filter((e) => has(`${e.title} ${e.place}`)).map((e) => ({ id: `events:${e.id}`, text: e.title, more: [say(e.date, plan!.today), e.time, e.place].filter(Boolean).join(', '), what: 'Appointment', run: () => view.go('calendar', `e${e.id}`) })),
    ];
    return [...places.filter((p) => has(p.text)), ...things.sort((a, b) => +starts(b.text) - +starts(a.text))].slice(0, MOST);
  });
  $effect(() => {
    const wanted = q;
    problem = '';
    if (wanted.length < 2) return;
    let gone = false;
    const timer = setTimeout(async () => {
      // Each of them may fail alone, for example mail without an account.
      const [said, mail, read] = await Promise.allSettled([
        api<{ memories: { id: number; text: string }[]; messages: { conversation_id: string; content: string }[] }>(`/api/memory/search?q=${encodeURIComponent(wanted)}`),
        api<{ mails: Mail[] }>(`/api/mail?q=${encodeURIComponent(wanted)}`),
        api<{ notes: { id: string; title: string; brain: string; text: string }[] }>(`/api/brains/search?q=${encodeURIComponent(wanted)}`),
      ]);
      if (gone) return;
      const hits: Hit[] = [], seen: string[] = [];
      if (said.status === 'fulfilled') hits.push(...said.value.memories.slice(0, FEW).map((m) => ({ id: `facts:${m.id}`, text: m.text, what: 'Memory', run: () => view.go('memory', String(m.id)) })));
      if (said.status === 'fulfilled') for (const m of said.value.messages) {
        if (seen.includes(m.conversation_id) || seen.length >= FEW) continue;
        seen.push(m.conversation_id);
        hits.push({ id: `chats:${m.conversation_id}`, text: chat.conversations.find((c) => c.id === m.conversation_id)?.title ?? 'Chat', more: m.content.slice(0, 160), what: 'Chat', run: () => void chat.show(m.conversation_id) });
      }
      if (read.status === 'fulfilled') hits.push(...read.value.notes.filter((h, i, all) => all.findIndex((o) => o.id === h.id) === i).slice(0, FEW).map((h) => ({ id: `notes:${h.id}`, text: h.title, more: h.text.slice(0, 160), what: h.brain, run: () => view.go('memory', h.id) })));
      if (mail.status === 'fulfilled') hits.push(...mail.value.mails.slice(0, FEW).map((m) => ({ id: `mail:${m.id}`, text: m.subject || 'No subject', more: m.from_name || m.from_addr, what: 'Mail', run: () => view.go('mail', String(m.id)) })));
      if (said.status === 'rejected' && mail.status === 'rejected') problem = said.reason instanceof Error ? said.reason.message : String(said.reason);
      far = { q: wanted, hits };
    }, 250);
    return () => { gone = true; clearTimeout(timer); };
  });
  const hits = $derived.by((): Hit[] => {
    const all = [...near, ...(far.q === q ? far.hits.filter((f) => !near.some((n) => n.id === f.id)) : [])];
    if (q) all.push({ id: 'ask', text: `Ask ORBIT “${q}”`, what: 'New chat', run: () => { chat.fresh(); view.go('chat'); void chat.send(q); } });
    return all;
  });
  $effect(() => { q; at = 0; });
  const waiting = $derived(q.length >= 2 && far.q !== q);
  /** A question is only sent once it is clear that nothing was found, never while the search still runs. */
  const now = $derived(waiting && at === 0 && hits[0]?.id === 'ask' ? -1 : Math.min(at, hits.length - 1));

  function pick(hit: Hit | undefined) {
    if (!hit) return;
    onclose();
    hit.run();
  }
  function key(e: KeyboardEvent) {
    if (e.isComposing) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (hits.length) at = (now + (e.key === 'ArrowDown' ? 1 : -1) + hits.length) % hits.length;
    } else if (e.key === 'Enter') {
      e.preventDefault();
      pick(hits[now]);
    } else if (e.key === 'Escape') {
      // The field would only empty itself.
      e.preventDefault();
      e.stopPropagation();
      onclose();
    }
  }
  const show = (box: HTMLDialogElement) => untrack(() => box.showModal());
  const keep = (i: number) => (row: HTMLElement) => { if (i === now) row.scrollIntoView({ block: 'nearest' }); };
</script>

<dialog aria-label="Search" {@attach show} onclose={onclose} onclick={(e) => { if (e.target === e.currentTarget) onclose(); }}>
  <div>
    <header><input type="search" bind:value={typed} onkeydown={key} placeholder="Search everything" aria-label="Search everything" maxlength="300" role="combobox" aria-expanded="true" aria-controls="hits" aria-activedescendant={now >= 0 ? `hit${now}` : undefined} autocomplete="off" autocapitalize="off" spellcheck="false"><button class="link" onclick={onclose}>Close</button></header>
    <ul id="hits" role="listbox" aria-label="Found">
      {#each hits as h, i (h.id)}
        <li id={`hit${i}`} role="option" aria-selected={i === now} {@attach keep(i)}><button tabindex="-1" onclick={() => pick(h)} onpointermove={() => { at = i; }}><span><b>{h.text}</b>{#if h.more}<small>{h.more}</small>{/if}</span><em>{h.what}</em></button></li>
      {/each}
    </ul>
    {#if problem}<p class="bad" role="alert">{problem}</p>{/if}
  </div>
</dialog>

<style>
  dialog { width: min(640px, calc(100vw - 48px)); max-width: none; max-height: none; margin: 12vh auto 0; padding: 0; border: 1px solid var(--edge); background: #000; color: var(--ink); }
  dialog::backdrop { background: rgba(0, 0, 0, .68); }
  header { display: flex; align-items: center; gap: 16px; padding: 0 18px; border-bottom: 1px solid var(--line); }
  input { flex: 1; height: 58px; font-size: 18px; outline: 0; appearance: none; }
  input::-webkit-search-cancel-button { display: none; }
  input:focus-visible { outline: 0; }
  ul { list-style: none; margin: 0; padding: 6px 0; max-height: min(56vh, 520px); overflow-y: auto; overscroll-behavior: contain; }
  li button { display: flex; justify-content: space-between; align-items: center; gap: 20px; width: 100%; min-height: 44px; padding: 7px 18px; text-align: left; color: var(--soft); }
  [aria-selected='true'] button { background: #1a1e22; color: var(--ink); }
  li span { display: grid; }
  b { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  small { color: var(--mute); font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  em { flex: none; font-style: normal; font-size: 14px; color: var(--mute); }
  p { padding: 10px 18px; }
  .link { min-height: 44px; }
  @media (max-width: 760px) {
    dialog { width: 100vw; margin: 0; border: 0; height: 100%; padding-top: var(--safe-top); }
    ul { max-height: calc(100dvh - 60px - var(--safe-top) - var(--keys)); }
  }
</style>
