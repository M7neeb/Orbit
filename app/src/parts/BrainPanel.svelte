<script lang="ts">
  // The open brain: looking for something in it, what stands out, and what it is made of.
  import { api } from '../lib/api';
  import { brain } from '../lib/brain/brain.svelte';
  import type { Body, Node } from '../lib/brain/growth';
  import { colorOf } from '../lib/brain/looks';
  import { brains } from '../lib/brains.svelte';
  import { localDay } from '../lib/brain/growth';
  import Mind from './Mind.svelte';
  let { body }: { body: Body } = $props();

  const MOST = 40, WEEK = 7;
  const own = $derived(new Set((brain.data?.groups ?? []).filter((g) => g.body === body.id).map((g) => g.id)));
  const notes = $derived((brain.data?.nodes ?? []).filter((n) => own.has(n.group)));
  const weight = (n: Node) => brain.links.get(n.id)?.length ?? 0;
  const top = $derived([...notes].filter(weight).sort((a, b) => weight(b) - weight(a)).slice(0, 6));
  const loose = $derived(notes.filter((n) => !weight(n)));
  const fresh = $derived.by(() => { const from = localDay(new Date(Date.now() - WEEK * 86_400_000)); const found = notes.filter((n) => n.born >= from); return found.length < notes.length ? found : []; });
  const mind = $derived(brains.data?.minds.find((m) => `m${m.id}` === body.id));

  let words = $state('');
  let inText = $state.raw<string[]>([]);
  let lit = $state<'loose' | 'fresh' | null>(null);
  const hits = $derived.by(() => {
    const want = words.trim().toLowerCase();
    if (!want) return [];
    const parts = want.split(/\s+/), named = notes.filter((n) => { const title = n.title.toLowerCase(); return parts.every((w) => title.includes(w)); }).sort((a, b) => weight(b) - weight(a));
    const have = new Set(named.map((n) => n.id));
    return [...named, ...[...new Set(inText)].filter((id) => !have.has(id)).map((id) => brain.nodes.get(id)).filter((n) => n !== undefined)];
  });
  // The names are looked through here at once, the text of the notes a moment later by the server.
  $effect(() => {
    const want = words.trim();
    inText = [];
    if (want.length < 3) return;
    let gone = false;
    const timer = setTimeout(() => {
      api<{ notes: { id: string }[] }>(`/api/brains/search?mind=${body.id.slice(1)}&q=${encodeURIComponent(want)}`).then((d) => { if (!gone) inText = d.notes.map((n) => `notes:${n.id}`); }, () => { /* the names are still there */ });
    }, 250);
    return () => { gone = true; clearTimeout(timer); };
  });
  $effect(() => {
    const show = words.trim() ? hits : lit === 'loose' ? loose : lit === 'fresh' ? fresh : null;
    brain.scene?.find(show && show.map((n) => n.id));
    return () => brain.scene?.find(null);
  });
  /** Files of repos are not notes. */
  const word = $derived(mind && brains.folders(mind.id).every((f) => f.kind === 'repo') ? 'file' : 'note');
  const said = (n: number, one: string) => `${n.toLocaleString('en-GB')} ${one}${n === 1 ? '' : 's'}`;
</script>

{#snippet list(items: Node[])}
  <ul>{#each items as n (n.id)}<li><button onclick={() => brain.go(n.id)}><i style:background={brain.color(n.id)}></i><span>{n.title}</span><small>{weight(n) || ''}</small></button></li>{/each}</ul>
{/snippet}

<section class="brain-panel" aria-label={`Brain ${body.name}`}>
  <h2><i style:background={colorOf(body.color).css}></i>{body.name}</h2>
  <p class="quiet">{said(body.totals.notes, word)}, {said(body.totals.links, 'link')}</p>
  {#if notes.length}
    <input class="in" type="search" bind:value={words} aria-label={`Search in ${body.name}`} placeholder="Search in this brain" autocomplete="off" spellcheck="false">
    {#if words.trim()}
      <p class="quiet" role="status">{hits.length ? said(hits.length, word) : 'Nothing found'}</p>
      {@render list(hits.slice(0, MOST))}
    {:else}
      {#if top.length}<h3>Most links</h3>{@render list(top)}{/if}
      {#if loose.length || fresh.length}
        <div class="row">
          {#if fresh.length}<button class="link" aria-pressed={lit === 'fresh'} onclick={() => { lit = lit === 'fresh' ? null : 'fresh'; }}>{fresh.length.toLocaleString('en-GB')} new this week</button>{/if}
          {#if loose.length}<button class="link" aria-pressed={lit === 'loose'} onclick={() => { lit = lit === 'loose' ? null : 'loose'; }}>{loose.length.toLocaleString('en-GB')} without links</button>{/if}
        </div>
      {/if}
    {/if}
  {/if}
  {#if mind && !words.trim()}<Mind {mind} />{/if}
</section>

<style>
  .brain-panel { display: grid; gap: 10px; }
  h2 { font-size: 22px; font-weight: 500; line-height: 1.25; display: flex; align-items: center; gap: 12px; overflow-wrap: anywhere; }
  h3 { font-size: 15px; font-weight: 500; margin-top: 8px; }
  i { flex: none; width: 9px; height: 9px; border-radius: 50%; }
  ul { list-style: none; margin: 0; padding: 0; }
  li button { display: grid; grid-template-columns: 9px 1fr auto; gap: 12px; align-items: center; width: 100%; min-height: 38px; text-align: left; color: var(--soft); }
  li button:hover { color: var(--ink); }
  li span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  small { font-size: 13px; color: var(--mute); }
  .row [aria-pressed='true'] { text-decoration: underline; text-underline-offset: 6px; }
  @media (pointer: coarse) { li button { min-height: 44px; } }
</style>
