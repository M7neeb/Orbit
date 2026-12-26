<script lang="ts">
  import { onDestroy, tick as svelteTick, untrack } from 'svelte';
  import { iso, say } from '../lib/dates';
  import { notes } from '../lib/notes.svelte';
  import { plan, type Note } from '../lib/plan.svelte';
  import { view } from '../lib/view.svelte';
  import { bold, enter, mark, plain, shaped, tick, ticked, type Change } from '../lib/writing';
  import Icon from '../parts/Icon.svelte';
  import Sure from '../parts/Sure.svelte';
  import Text from '../parts/Text.svelte';
  import Work from '../parts/Work.svelte';

  let search = $state('');
  let project = $state('');
  let gone = $state(false);
  // A note with headings, lists or links opens to be read, plain text to be written on.
  const toRead = () => !!notes.draft && notes.draft.id !== null && notes.state !== 'Not saved' && shaped(notes.draft.body);
  let reading = $state(untrack(toRead));

  const name = (n: { title: string; body: string }) => n.title.trim() || plain(n.body).split('\n')[0].slice(0, 80) || 'New note';
  const rest = (n: Note) => {
    const body = plain(n.body);
    return (body.startsWith(name(n)) ? body.slice(name(n).length) : body).replace(/\s+/g, ' ').trim().slice(0, 120);
  };
  const count = (n: Note) => { const { done, all } = ticked(n.body); return all ? `${done} of ${all} done` : ''; };
  const words = $derived(search.toLowerCase().split(/\s+/).filter(Boolean));
  const found = $derived((plan.data?.notes ?? []).filter((n) => (!project || n.project_id === +project) && words.every((w) => `${n.title}\n${n.body}`.toLowerCase().includes(w))));

  $effect(() => { plan.data; untrack(() => notes.follow()); });
  // The address decides what is open, so the back button works.
  $effect(() => {
    const item = view.item, ready = plan.data !== null;
    if (ready) untrack(() => void go(item));
  });

  const at = () => (notes.draft ? (notes.draft.id === null ? 'new' : String(notes.draft.id)) : null);
  let step = 0;
  onDestroy(() => { step++; });
  async function go(item: string | null) {
    const mine = ++step;
    if (item === at()) return;
    // What is open is saved first; if that fails, it stays open.
    const safe = await notes.save();
    if (mine !== step || item === at()) return;
    if (!safe) return view.go('notes', at(), true);
    const note = item === 'new' || item === null ? item : (plan.data?.notes.find((n) => n.id === +item) ?? null);
    gone = item !== null && note === null;
    notes.show(note, project ? +project : null);
    reading = toRead();
    if (gone) view.go('notes', null, true);
  }
  async function remove() {
    const mine = view.item;
    if ((await notes.remove()) && view.screen === 'notes' && view.item === mine) view.go('notes', null, true);
  }
  let area = $state<HTMLTextAreaElement>();
  const focus = (box: HTMLElement) => untrack(() => { if (notes.draft?.id === null) box.focus(); });
  async function write() {
    reading = false;
    await svelteTick();
    area?.focus();
  }
  function page(e: MouseEvent) {
    if (!e.defaultPrevented && !(e.target as Element).closest('a, button, input') && !getSelection()?.toString()) void write();
  }
  function change(c: Change) {
    if (!area) return;
    area.focus();
    area.setSelectionRange(c.from, c.to);
    // The browser's own way of typing, so that Ctrl + Z takes it back.
    if (c.put !== area.value.slice(c.from, c.to) && !document.execCommand(c.put ? 'insertText' : 'delete', false, c.put)) {
      area.setRangeText(c.put, c.from, c.to);
      area.dispatchEvent(new InputEvent('input', { bubbles: true }));
    }
    area.setSelectionRange(c.start, c.end);
  }
  const on = (how: (text: string, start: number, end: number) => Change) => { if (area) change(how(area.value, area.selectionStart, area.selectionEnd)); };
  const buttons = [
    ['heading', 'Heading', () => on((t, a, b) => mark(t, a, b, 'heading'))], ['bold', 'Bold', () => on(bold)],
    ['points', 'List', () => on((t, a, b) => mark(t, a, b, 'list'))], ['tasks', 'Checklist', () => on((t, a, b) => mark(t, a, b, 'check'))],
  ] as const;
  function key(e: KeyboardEvent) {
    if (e.isComposing || !area) return;
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'b') { e.preventDefault(); on(bold); }
    if (e.key !== 'Enter' || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey || area.selectionStart !== area.selectionEnd) return;
    const next = enter(area.value, area.selectionStart);
    if (next) { e.preventDefault(); change(next); }
  }
</script>

<Work title="Notes" problem={notes.problem || plan.problem} onretry={() => (notes.problem ? notes.save() : plan.retry())} fixed>
  {#snippet tools()}<button class="tool" onclick={() => { gone = false; view.go('notes', 'new'); }}><Icon name="plus" />New note</button>{/snippet}

  <div class={['two', { open: notes.draft }]}>
    <div class="list">
      <input class="in" type="search" bind:value={search} placeholder="Search" aria-label="Search notes">
      {#if plan.projects.length}
        <select class="in" aria-label="Project" bind:value={project}><option value="">All projects</option>{#each plan.projects.filter((p) => !p.archived_at) as p (p.id)}<option value={String(p.id)}>{p.name}</option>{/each}</select>
      {/if}
      {#if notes.problem === '' && notes.news && !notes.draft}<p class="quiet" role="status">{notes.news}</p>{/if}
      {#if gone}<p class="quiet" role="status">That note does not exist any more.</p>{/if}
      <ul>
        {#each found as n (n.id)}
          <li><button aria-current={notes.draft?.id === n.id ? 'true' : undefined} onclick={() => view.go('notes', String(n.id))}>
            <b>{name(n)}</b><small>{[say(iso(new Date(n.updated_at)), plan.today), plan.project(n.project_id)?.name, count(n)].filter(Boolean).join(', ')}</small>{#if rest(n)}<span>{rest(n)}</span>{/if}
          </button></li>
        {/each}
      </ul>
      {#if !plan.data && !plan.problem}<p class="quiet wait">Loading</p>{/if}
      {#if plan.data && !found.length}<p class="quiet">{plan.data.notes.length ? 'No note has these words.' : 'No notes yet. What you write here also becomes part of the brain.'}</p>{/if}
    </div>

    <div class="paper">
      {#if notes.draft}
        <div class="bar">
          <button class="tool back" onclick={() => view.go('notes', null)}><Icon name="left" />All notes</button>
          <select class="in" aria-label="Project of this note" value={notes.draft.project_id === null ? '' : String(notes.draft.project_id)} onchange={(e) => { notes.draft!.project_id = e.currentTarget.value ? +e.currentTarget.value : null; notes.typed(); }}>
            <option value="">No project</option>{#each plan.projects.filter((p) => !p.archived_at || p.id === notes.draft?.project_id) as p (p.id)}<option value={String(p.id)}>{p.name}</option>{/each}
          </select>
          <small role="status" class={{ bad: notes.state === 'Not saved' }}>{notes.state}</small>
          {#key notes.draft.id}<Sure what="this note" onyes={remove} />{/key}
        </div>
        {#if notes.news}<p class="quiet" role="status">{notes.news}</p>{/if}
        <input class="title" bind:value={notes.draft.title} oninput={() => notes.typed()} maxlength="200" placeholder="Title" aria-label="Title">
        <div class="shape" role="toolbar" aria-label="Formatting">
          {#if !reading}{#each buttons as [icon, label, act] (icon)}<button class="icon" title={label} aria-label={label} onpointerdown={(e) => e.preventDefault()} onclick={act}><Icon name={icon} /></button>{/each}{/if}
          <span><button class="link" aria-pressed={!reading} onclick={write}>Write</button><button class="link" aria-pressed={reading} disabled={!notes.draft.body.trim()} onclick={() => { reading = true; }}>Read</button></span>
        </div>
        {#if reading}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (the Write button does the same) -->
          <div class="read" onclick={page}><Text text={notes.draft.body} ontick={(line) => { notes.draft!.body = tick(notes.draft!.body, line); notes.typed(); }} /></div>
        {:else}<textarea bind:this={area} bind:value={notes.draft.body} oninput={() => notes.typed()} onkeydown={key} maxlength="100000" placeholder="Write something" aria-label="Note" {@attach focus}></textarea>{/if}
      {:else}<p class="quiet pick">Pick a note, or start a new one.</p>{/if}
    </div>
  </div>
</Work>

<style>
  .tool { display: flex; align-items: center; gap: 9px; height: 44px; color: var(--mute); font-weight: 500; }
  .tool:hover { color: var(--ink); }
  .two { display: grid; grid-template-columns: 270px minmax(0, 1fr); gap: 36px; height: 100%; }
  .list { display: flex; flex-direction: column; gap: 10px; min-height: 0; }
  .list .in { flex: none; }
  ul { list-style: none; margin: 4px 0 0; padding: 0 8px 24px 0; overflow-y: auto; overscroll-behavior: contain; }
  li { border-bottom: 1px solid var(--line); }
  li button { display: grid; width: 100%; text-align: left; padding: 11px 0; color: var(--soft); }
  li b { font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  li button:hover b, li [aria-current] b { color: var(--ink); }
  li [aria-current] b { font-weight: 650; }
  li small, li span { font-size: 14px; color: var(--mute); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .paper { display: flex; flex-direction: column; min-height: 0; }
  .bar { display: flex; align-items: center; gap: 8px 20px; min-height: 44px; flex-wrap: wrap; }
  .bar .in { width: 180px; }
  .bar small { color: var(--mute); font-size: 14px; flex: 1; }
  .bar small.bad { color: var(--bad); }
  .back { display: none; }
  .title { font-size: 23px; font-weight: 500; line-height: 1.3; padding: 18px 0 10px; outline: 0; }
  textarea { flex: 1; min-height: 0; resize: none; outline: 0; font-size: 16px; line-height: 1.65; padding: 0 12px 24px 0; max-width: 72ch; }
  .shape { display: flex; align-items: center; min-height: 44px; margin: 0 0 10px -12px; }
  .shape .icon { display: grid; place-items: center; width: 44px; height: 44px; color: var(--mute); }
  .shape .icon:hover { color: var(--ink); }
  .shape span { display: flex; gap: 20px; margin-left: auto; }
  .shape .link { min-height: 44px; }
  .link[aria-pressed='true'] { text-decoration: underline; text-underline-offset: 8px; text-decoration-thickness: 1.5px; }
  .read { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 2px 12px 24px 3px; cursor: text; }
  .title:focus-visible, textarea:focus-visible { outline: 0; }
  .pick { margin: auto; }
  @media (max-width: 1100px) {
    .two { grid-template-columns: minmax(0, 1fr); }
    .paper { display: none; }
    .two.open .list { display: none; }
    .two.open .paper { display: flex; }
    .back { display: flex; }
  }
  @media (max-width: 760px) { ul { padding-right: 0; } .bar .in { width: 100%; order: 5; } .bar small { text-align: right; } }
</style>
