<script lang="ts">
  import { tick, untrack } from 'svelte';
  import { chat, type Conversation } from '../lib/chat.svelte';
  import { shortName } from '../lib/names';
  import { iso, since } from '../lib/dates';
  import { view } from '../lib/view.svelte';
  import Composer from '../parts/Composer.svelte';
  import Icon from '../parts/Icon.svelte';
  import Turn from '../parts/Turn.svelte';

  const roomy = matchMedia('(min-width: 1500px)');
  /** With room for it the list stands beside the chat, until it is closed. */
  let beside = $state(roomy.matches);
  const kept = () => { try { return localStorage.getItem('orbit.chats') !== 'closed'; } catch { return true; } };
  let list = $state(roomy.matches && kept());
  $effect(() => {
    const change = () => { beside = roomy.matches; list = beside && kept(); };
    roomy.addEventListener('change', change);
    return () => roomy.removeEventListener('change', change);
  });
  function toggle() {
    list = !list;
    deleting = renaming = acting = null;
    search = '';
    if (beside) try { localStorage.setItem('orbit.chats', list ? 'open' : 'closed'); } catch { /* then it opens again next time */ }
  }
  const shut = () => { if (!beside) list = false; };
  const STARTS = ['What is on my mind lately? Look through my notes.', 'What do I have to do this week?', 'Explain the photo I am sending you.'];
  let renaming = $state<string | null>(null);
  let name = $state('');
  let deleting = $state<string | null>(null);
  /** On a touch screen: the chat whose buttons are shown. */
  let acting = $state<string | null>(null);
  let search = $state('');
  const words = $derived(search.toLowerCase().split(/\s+/).filter(Boolean));
  const groups = $derived.by(() => {
    const today = iso(new Date()), out: { name: string; chats: Conversation[] }[] = [];
    for (const c of chat.conversations) {
      if (!words.every((w) => c.title.toLowerCase().includes(w))) continue;
      const name = since(iso(new Date(c.updated_at)), today);
      if (out.at(-1)?.name === name) out.at(-1)!.chats.push(c);
      else out.push({ name, chats: [c] });
    }
    return out;
  });
  let thread = $state<HTMLElement>();
  let stick = $state(true);

  $effect(() => {
    chat.messages; chat.live?.text; chat.live?.thinking;
    if (stick && thread) void tick().then(() => { if (thread) thread.scrollTop = thread.scrollHeight; });
  });
  $effect(() => { chat.id; stick = true; });

  const bottom = () => { if (thread) stick = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 60; };
  function toEnd() {
    stick = true;
    if (thread) thread.scrollTop = thread.scrollHeight;
  }
  async function open(c: Conversation) {
    shut();
    await chat.show(c.id);
  }
  function fresh() {
    shut();
    chat.fresh();
    view.go('chat', null);
  }
  function rename(c: Conversation) {
    renaming = c.id;
    name = c.title;
    deleting = acting = null;
  }
  async function saved(e: SubmitEvent, c: Conversation) {
    e.preventDefault();
    renaming = null;
    if (name.trim() && name.trim() !== c.title) await chat.rename(c.id, name);
  }
  const when = (iso: string) => {
    const d = new Date(iso), today = new Date();
    return d.toDateString() === today.toDateString() ? d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  };
  const focus = (input: HTMLInputElement) => untrack(() => { input.focus(); input.select(); });
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape') { if (renaming) renaming = null; else shut(); } }} />

<section class={["chat", { both: beside && list }]} aria-label="Chat">
  <header>
    <button class="tool" aria-expanded={list} onclick={toggle}><Icon name={list ? 'close' : 'list'} />Chats</button>
    <h1 title={chat.title}>{chat.title}</h1>
    <button class="tool" onclick={fresh}><Icon name="plus" />New</button>
  </header>

  {#if list}
    <div class="list">
      {#if chat.conversations.length}
        <input class="in" type="search" bind:value={search} placeholder="Search chats" aria-label="Search chats">
        {#each groups as g (g.name)}
        <h2>{g.name}</h2>
        <ul>{#each g.chats as c (c.id)}
          <li class={{ now: c.id === chat.id, acting: acting === c.id }}>
            {#if renaming === c.id}
              <form onsubmit={(e) => saved(e, c)}><input bind:value={name} {@attach focus} maxlength="120" aria-label="Name of the chat"><button class="link">Save</button></form>
            {:else if deleting === c.id}
              <span class="sure">Delete this chat for good?</span>
              <button class="link bad" onclick={() => { deleting = null; void chat.remove(c.id); }}>Delete</button><button class="link" onclick={() => { deleting = null; }}>Keep</button>
            {:else}
              <button class="name" onclick={() => open(c)} aria-current={c.id === chat.id}>{c.title}</button>
              <small>{c.running ? 'answering' : when(c.updated_at)}</small>
              <span class="acts"><button class="link" aria-label={`Rename ${c.title}`} onclick={() => rename(c)}>Rename</button><button class="link" aria-label={`Delete ${c.title}`} onclick={() => { deleting = c.id; acting = null; }}>Delete</button></span>
              <button class="link acts-more" aria-label={`More for ${c.title}`} aria-expanded={acting === c.id} onclick={() => { acting = acting === c.id ? null : c.id; }}><Icon name="more" /></button>
            {/if}
          </li>
        {/each}</ul>
        {:else}<p class="quiet none">No chat has these words.</p>
        {/each}
      {:else}<p class="quiet">No chats yet.</p>{/if}
    </div>
  {/if}
  {#if !list || beside}
    <div class="thread" bind:this={thread} onscroll={bottom}>
      {#each chat.messages as m, i (m.id || 'new')}<Turn message={m} last={i === chat.messages.length - 1} />{/each}
      {#if chat.live && !chat.live.compact}<Turn live={chat.live} />{/if}
      {#if !chat.messages.length && !chat.live}
        <p class="quiet">{chat.loading || chat.model === undefined ? 'Loading' : chat.pick || chat.model ? `You are talking to ${shortName(chat.pick?.name ?? chat.model!)}.` : 'No model is chosen yet.'}{#if !chat.loading && chat.model === null}{' '}<button class="link" onclick={() => view.go('settings', 'model')}>Pick one in the settings</button>{/if}</p>
        {#if !chat.loading && chat.model && !chat.draft}<ul class="starts" aria-label="Ideas">{#each STARTS as s (s)}<li><button onclick={() => { chat.draft = s; document.querySelector<HTMLTextAreaElement>('.composer textarea')?.focus(); }}>{s}</button></li>{/each}</ul>{/if}
      {/if}
    </div>
    {#if !stick}<button class="end" onclick={toEnd}><Icon name="down" />Newest</button>{/if}
  {/if}
  <Composer onsend={() => { shut(); stick = true; }} />
</section>

<style>
  .chat { position: fixed; z-index: 2; right: 0; top: 0; bottom: 0; width: clamp(420px, 54vw, 780px); padding: calc(20px + var(--safe-top)) 32px 26px; display: grid; grid-template-rows: auto minmax(0, 1fr) auto; gap: 16px; background: linear-gradient(90deg, transparent, rgba(0, 0, 0, .86) 40px); }
  .chat > :global(.composer) { grid-row: 3; }
  header { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 16px; }
  h1 { font-size: 16px; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-align: center; }
  .tool { display: flex; align-items: center; gap: 9px; height: 44px; color: var(--mute); font-weight: 500; }
  .tool:hover, .tool[aria-expanded='true'] { color: var(--ink); }
  .thread, .list { grid-row: 2; overflow-y: auto; overscroll-behavior: contain; }
  .thread { display: flex; flex-direction: column; gap: 26px; padding: 8px 12px 8px 0; }
  .thread > :global(.answer + .mine) { margin-top: 14px; }
  .thread > .quiet { margin: auto 0 0; }
  .thread > .quiet:last-child { margin: auto 0; }
  .starts { margin-bottom: auto; }
  .starts li, .starts li:last-child { min-height: 0; border: 0; }
  .starts button { min-height: 40px; text-align: left; color: var(--soft); }
  .starts button:hover { color: var(--ink); text-decoration: underline; text-underline-offset: 5px; }
  .both { background: linear-gradient(90deg, transparent, rgba(0, 0, 0, .94) 34px); grid-template-columns: 270px minmax(0, 1fr); column-gap: 34px; width: min(1240px, calc(100vw - var(--side) - 40px)); }
  .both header { grid-column: 1 / -1; }
  .both .list { grid-column: 1; grid-row: 2 / 4; padding-right: 14px; border-right: 1px solid var(--line); }
  .both .thread, .both .end { grid-column: 2; }
  .both > :global(.composer) { grid-column: 2; }
  .end { position: relative; grid-row: 2; justify-self: end; align-self: end; margin: 0 14px 8px 0; display: flex; gap: 8px; align-items: center; height: 40px; padding: 0 14px; background: #000; border: 1px solid var(--edge); font-size: 14px; }
  .list { padding-right: 12px; }
  h2 { font-size: 14px; font-weight: 500; color: var(--mute); margin: 24px 0 4px; }
  .none { margin-top: 20px; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { position: relative; display: flex; align-items: center; gap: 16px; min-height: 48px; border-top: 1px solid var(--line); }
  li:last-child { border-bottom: 1px solid var(--line); }
  /* They lie over the time, so a row does not move under the mouse. */
  .acts { top: 1px; bottom: 1px; }
  .acting small { display: none; }
  li .name, .sure { flex: 1; text-align: left; min-height: 48px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--soft); }
  .sure { line-height: 48px; }
  li .name:hover, .now .name { color: var(--ink); }
  .now .name { font-weight: 600; }
  li small { color: var(--mute); font-size: 14px; }
  li .link { font-size: 14px; min-height: 44px; }
  li form { flex: 1; display: flex; gap: 16px; }
  li input { flex: 1; height: 40px; font-size: 16px; border-bottom: 1px solid #fff; outline: 0; }
  .link.bad { color: var(--bad); }
  @media (max-width: 760px) {
    .chat { left: 0; width: auto; padding: calc(4px + var(--safe-top)) 16px 0; bottom: calc(var(--bar) + var(--safe-bottom) + 12px); background: rgba(0, 0, 0, .84); gap: 8px; }
    :global(.typing) .chat { bottom: calc(var(--keys) + 10px); }
    .thread, .list { padding-right: 0; }
    .end { margin-right: 0; }
  }
</style>
