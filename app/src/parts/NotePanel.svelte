<script lang="ts">
  // The dot that was tapped: what it is, how it begins, and what it is linked with.
  import { brain } from '../lib/brain/brain.svelte';
  import type { Node } from '../lib/brain/growth';
  import { plainNote, readNote } from '../lib/brains.svelte';
  import { chat } from '../lib/chat.svelte';
  import { placeOf } from '../lib/view.svelte';
  let { node, onopen }: { node: Node; onopen: () => void } = $props();

  const FIRST = 8, BEGINNING = 420;
  const place = $derived(placeOf(node.id));
  const near = $derived((brain.links.get(node.id) ?? []).map((id) => brain.nodes.get(id)).filter((n) => n !== undefined).sort((a, b) => (brain.links.get(b.id)?.length ?? 0) - (brain.links.get(a.id)?.length ?? 0)));
  let all = $state(false);
  let text = $state('');
  $effect(() => {
    const id = node.id;
    let gone = false;
    [text, all] = ['', false];
    if (/^notes:b\d+:/.test(id)) readNote(id.slice(6)).then((n) => {
      if (gone) return;
      let plain = (n.code ? n.text : plainNote(n.text).replace(/^#+\s+/gm, '').replace(/[*_`>]+/g, '').replace(/\n\s*\n/g, '\n')).trim();
      // Many notes begin with their own name, which already stands above.
      if (plain.startsWith(node.title)) plain = plain.slice(node.title.length).trim();
      text = plain.length > BEGINNING ? plain.slice(0, BEGINNING).replace(/\s+\S*$/, '') + ' …' : plain;
    }, () => { /* it can still be opened, and says there what is wrong */ });
    return () => { gone = true; };
  });
  function ask() {
    chat.draft = `About “${node.title}”: `;
    document.querySelector<HTMLTextAreaElement>('.ask textarea')?.focus();
  }
</script>

<h2>{node.title}</h2>
<p class="quiet where"><i style:background={brain.color(node.id)}></i>{brain.regions.get(node.group)?.name}, since {new Date(node.born + 'T12:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}</p>
{#if text}<p class="text">{text}</p>{/if}
<div class="row">{#if place}<button class="b" onclick={onopen}>{place[2]}</button>{/if}<button class="link" onclick={ask}>Ask about it</button></div>
{#if near.length}
  <h3>Linked with {near.length.toLocaleString('en-GB')}</h3>
  <ul>{#each all ? near.slice(0, 200) : near.slice(0, FIRST) as n (n.id)}<li><button onclick={() => brain.go(n.id)}><i style:background={brain.color(n.id)}></i><span>{n.title}</span></button></li>{/each}</ul>
  {#if near.length > FIRST && !all}<button class="link more" onclick={() => { all = true; }}>Show more</button>{/if}
{/if}

<style>
  h2 { font-size: 23px; line-height: 1.25; font-weight: 500; text-wrap: balance; padding-right: 40px; overflow-wrap: anywhere; }
  h3 { font-size: 15px; font-weight: 500; }
  .where { display: flex; align-items: center; gap: 10px; }
  .text { color: var(--soft); white-space: pre-line; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 9; line-clamp: 9; overflow: hidden; }
  i { flex: none; width: 9px; height: 9px; border-radius: 50%; }
  ul { list-style: none; margin: -8px 0 0; padding: 0; }
  li button { display: grid; grid-template-columns: 9px 1fr; gap: 12px; align-items: center; width: 100%; min-height: 38px; text-align: left; color: var(--soft); }
  li button:hover { color: var(--ink); }
  li span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .more { justify-self: start; }
  @media (max-width: 760px) { h2 { font-size: 20px; } li button { min-height: 44px; } }
</style>
