<script lang="ts">
  import { untrack } from 'svelte';
  import { api } from '../lib/api';
  import { brain } from '../lib/brain/brain.svelte';
  import { chat } from '../lib/chat.svelte';
  import { iso, say as day } from '../lib/dates';
  import { plan } from '../lib/plan.svelte';
  import { Setting } from '../lib/setting.svelte';
  import { view } from '../lib/view.svelte';
  import Icon from '../parts/Icon.svelte';
  import Sure from '../parts/Sure.svelte';
  import Brains from '../parts/Brains.svelte';
  import NoteView from '../parts/NoteView.svelte';
  import Work from '../parts/Work.svelte';

  type Fact = { id: number; text: string; source: string; conversation_id: string | null; updated_at: string };
  type Hit = { id: string; title: string; brain: string; text: string };
  type Found = { mode: 'meaning' | 'words' | 'none'; memories: Fact[]; messages: { conversation_id: string; role: 'user' | 'assistant'; content: string; created_at: string }[] };
  const memory = new Setting<{ memories: Fact[]; auto: boolean; meaning_search: boolean; messages_hidden: number }>('/api/memory');
  let search = $state('');
  let found = $state.raw<Found | null>(null);
  let notes = $state.raw<Hit[]>([]);
  let searching = $state('');
  let text = $state('');
  /** Goes up when the same words have to be looked up again. */
  let again = $state(0);
  let editing = $state<number | null>(null);
  let edited = $state('');
  /** On a touch screen: the fact whose buttons are shown. */
  let acting = $state<number | null>(null);

  $effect(() => { chat.changed; untrack(() => void memory.load()); });
  $effect(() => {
    const q = search.trim();
    again;
    if (!q) { [found, searching, notes] = [null, '', []]; return; }
    let gone = false;
    const timer = setTimeout(async () => {
      try {
        const [answer, read] = await Promise.all([api<Found>(`/api/memory/search?q=${encodeURIComponent(q)}`), api<{ notes: Hit[] }>(`/api/brains/search?q=${encodeURIComponent(q)}`)]);
        if (!gone) [found, searching, notes] = [answer, '', read.notes];
      } catch (error) {
        if (!gone) [found, searching] = [null, error instanceof Error ? error.message : String(error)];
      }
    }, 300);
    return () => { gone = true; clearTimeout(timer); };
  });
  const open = $derived(view.item === null ? null : memory.data?.memories.find((f) => String(f.id) === view.item) ?? null);
  /** A note of a connected brain, such as b3:Trip.md. */
  const note = $derived(view.item !== null && /^b\d+:/.test(view.item) ? view.item : null);
  // The address may name a fact learned since the list was read, or one that is gone.
  let looked = '';
  $effect(() => {
    const item = view.item;
    if (!memory.data || item === null || open || note) return;
    untrack(() => {
      if (looked === item) return view.go('memory', null, true);
      looked = item;
      void memory.load();
    });
  });

  const when = (at: string) => day(iso(new Date(at)), plan.today);
  const change = async (...what: Parameters<typeof memory.change>) => {
    const done = await memory.change(...what);
    if (done) { void brain.load(); again++; }
    return done;
  };
  async function add(e: SubmitEvent) {
    e.preventDefault();
    if (await change('/api/memory', { text: text.trim() })) text = '';
  }
  async function save(e: SubmitEvent, f: Fact) {
    e.preventDefault();
    if (edited.trim() === f.text || (await change(`/api/memory/${f.id}`, { text: edited.trim() }, { method: 'PUT' }))) editing = null;
  }
  const reveal = (id: number) => (row: HTMLElement) => { if (open?.id === id) row.scrollIntoView({ block: 'center' }); };
  const focus = (box: HTMLInputElement) => untrack(() => box.focus());
</script>

{#snippet fact(f: Fact)}
  <li class={{ here: open?.id === f.id, acting: acting === f.id, fact: editing !== f.id }} {@attach reveal(f.id)}>
    {#if editing === f.id}
      <form class="quick" onsubmit={(e) => save(e, f)}><input class="in" bind:value={edited} onkeydown={(e) => { if (e.key === 'Escape') editing = null; }} required minlength="2" maxlength="500" aria-label="This fact" {@attach focus}><button class="b" disabled={memory.busy}>Save</button></form>
    {:else}
      <div><p>{f.text}</p><small>{when(f.updated_at)}, {f.source === 'user' ? 'from you' : 'from a chat'}</small></div>
      <button class="link acts-more" aria-label={`More for ${f.text}`} aria-expanded={acting === f.id} onclick={() => { acting = acting === f.id ? null : f.id; }}><Icon name="more" /></button>
      <span class="acts">{#if f.conversation_id}<button class="link" onclick={() => chat.show(f.conversation_id!)}>Open chat</button>{/if}<button class="link" aria-label={`Change ${f.text}`} onclick={() => { [editing, edited, acting] = [f.id, f.text, null]; }}>Change</button><Sure what={f.text} ask="Forget this?" yes="Forget" word="Forget" off={memory.busy} onyes={() => change(`/api/memory/${f.id}`, undefined, { method: 'DELETE' })} /></span>
    {/if}
  </li>
{/snippet}

<Work title="Memory" problem={memory.problem || searching} onretry={() => { searching = ''; again++; void memory.retry(); }}>
  {#snippet tools()}<button class="link" onclick={() => view.go('settings', 'memory')}>Settings</button>{/snippet}
  {#if note}
    <div class="page"><button class="link back" onclick={() => view.back()}>Back</button><NoteView id={note} /></div>
  {:else}
  <div class="page">
    <input class="in" type="search" bind:value={search} placeholder="Search facts, old chats and notes" aria-label="Search facts, old chats and notes" maxlength="300">
    {#if search.trim()}
      {#if !found}<p class="quiet">{searching ? '' : 'Searching'}</p>
      {:else}
        {#if found.memories.length}<section><h2>Facts</h2><ul>{#each found.memories as f (f.id)}{@render fact(memory.data?.memories.find((m) => m.id === f.id) ?? f)}{/each}</ul></section>{/if}
        {#if found.messages.length}<section><h2>From your chats</h2><ul>{#each found.messages as m, i (i)}<li><button class="said" onclick={() => chat.show(m.conversation_id)}><span>{m.content}</span><small>{when(m.created_at)}, {m.role === 'user' ? 'you' : 'ORBIT'}</small></button></li>{/each}</ul></section>{/if}
        {#if notes.length}<section><h2>From your notes and repos</h2><ul>{#each notes as h, i (i)}<li><button class="said" onclick={() => view.go('memory', h.id)}><b>{h.title}</b><span>{h.text}</span><small>{h.brain}</small></button></li>{/each}</ul></section>{/if}
        {#if !found.memories.length && !found.messages.length && !notes.length}<p class="quiet">Nothing found for “{search.trim()}”.{found.mode === 'words' ? ' ORBIT looked for the exact words only. Searching by meaning can be set up in the settings.' : ''}</p>{/if}
      {/if}
    {:else}
      <Brains />
      <h2>Facts about you</h2>
      <form class="quick" onsubmit={add}><input class="in" bind:value={text} required minlength="2" maxlength="500" placeholder="I am allergic to nuts" aria-label="Something ORBIT should remember" autocomplete="off"><button class="b" disabled={memory.busy || text.trim().length < 2}>Remember</button></form>
      {#if memory.waiting}<p class="quiet wait">Loading</p>{/if}
      {#if memory.data}
        {#if memory.data.messages_hidden}<p class="quiet">{memory.data.messages_hidden === 1 ? '1 chat message is' : `${memory.data.messages_hidden} chat messages are`} left out of its memory, because you asked ORBIT to forget them.</p>{/if}
        {#if memory.data.memories.length}<ul>{#each memory.data.memories as f (f.id)}{@render fact(f)}{/each}</ul>
        {:else}<p class="quiet">ORBIT has not noted anything about you yet. {memory.data.auto ? 'It learns from your chats, or you tell it something here.' : 'Learning from chats is switched off, so it only knows what you write here.'}</p>{/if}
      {/if}
    {/if}
  </div>
  {/if}
</Work>

<style>
  .back { justify-self: start; min-height: 44px; }
  .page { display: grid; gap: 18px; max-width: 760px; align-content: start; }
  section { display: grid; gap: 4px; }
  h2 { font-size: 16px; font-weight: 500; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { border-bottom: 1px solid var(--line); padding: 10px 0 2px; }
  li p, .said span { overflow-wrap: anywhere; }
  li.here p { font-weight: 600; }
  li.fact { position: relative; display: flex; flex-wrap: wrap; align-items: center; padding-bottom: 10px; }
  li.fact > div { flex: 1; min-width: 0; }
  li.fact > .acts { bottom: 2px; }
  li form { padding-bottom: 8px; }
  li .link { min-height: 44px; }
  small { font-size: 14px; color: var(--mute); }
  @media not ((hover: hover) and (pointer: fine)) { li.fact > .acts { flex-basis: 100%; } }
  .said { display: grid; gap: 2px; width: 100%; text-align: left; padding-bottom: 8px; color: var(--soft); }
  .said:hover { color: var(--ink); }
  .said span { display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
</style>
