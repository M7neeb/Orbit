<script lang="ts">
  import { brain } from '../lib/brain/brain.svelte';
  import { colorOf } from '../lib/brain/looks';
  import { SHAPES } from '../lib/brain/shapes';
  import { brains } from '../lib/brains.svelte';
  import { chat } from '../lib/chat.svelte';
  import { placeOf, view } from '../lib/view.svelte';
  import { untrack } from 'svelte';
  import BrainPanel from '../parts/BrainPanel.svelte';
  import Composer from '../parts/Composer.svelte';
  import Icon from '../parts/Icon.svelte';
  import NewBrain from '../parts/NewBrain.svelte';
  import NotePanel from '../parts/NotePanel.svelte';
  import Today from '../parts/Today.svelte';
  import Turn from '../parts/Turn.svelte';
  let { answer = $bindable(false) }: { answer: boolean } = $props();
  /** How tall the message box is right now. With photos in it, it grows, and everything above has to make room. */
  let tall = $state(0);
  $effect(() => { if (tall) document.documentElement.style.setProperty('--ask', `${tall}px`); });

  let choosing = $state(false);
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const n = (x: number, one: string, many = one + 's') => `${x.toLocaleString('en-GB')} ${x === 1 ? one : many}`;
  const day = (iso: string, options: Intl.DateTimeFormatOptions) => new Date(iso + 'T12:00').toLocaleDateString('en-GB', options);

  const report = $derived(brain.report);
  const node = $derived(brain.node);
  // Where the thing behind a dot is shown.
  const place = $derived(node ? placeOf(node.id) : null);
  const question = $derived(chat.messages.findLast((m) => m.role === 'user') ?? null);
  const reply = $derived.by(() => {
    const last = chat.messages.findLast((m) => !m.summary);
    return (chat.live && !chat.live.compact) || last?.role !== 'assistant' ? null : last;
  });
  const empty = $derived(brain.data !== null && brain.data.totals.notes === 0);
  const when = $derived(!report || report.age >= 1 ? 'Today' : day(report.day, { day: 'numeric', month: 'short', year: 'numeric' }));

  const body = $derived(brain.body);
  /** A brain that was added has a panel of its own; next to ORBIT's own stands the day. */
  const added = $derived(brain.many && body !== null && body.id !== 'own' ? body : null);
  $effect(() => { untrack(() => void brains.follow()); });

  function close() {
    if (brain.making) brain.making = false;
    else if (node) brain.go(null);
    else if (answer) answer = false;
    else if (brain.open) brain.enter(null);
  }
  function enter(id: string | null) {
    answer = false;
    brain.enter(id);
  }
  function openChat(id: string) {
    brain.picked = null;
    brain.scene?.pick(null);
    void chat.show(id);
  }
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape' && !(e.target instanceof HTMLTextAreaElement)) close(); }} />

<div class="veil left"></div><div class="veil right"></div><div class="veil top"></div><div class="veil bottom"></div>
<nav class="brains" aria-label="Brains">
  {#if brain.many}
    <button class="link" aria-pressed={brain.open === null} onclick={() => enter(null)}>All</button>
    {#each brain.bodies as b (b.id)}<button class="link" aria-pressed={brain.open === b.id} onclick={() => enter(b.id)}><i style:background={colorOf(b.color).css}></i>{b.name}</button>{/each}
  {/if}
  <button class="link new" aria-pressed={brain.making} onclick={() => { answer = false; brain.go(null); brain.making = true; }}><Icon name="plus" />New brain</button>
</nav>
{#if body}
  <div class="shapes" onfocusout={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Element | null)) choosing = false; }} onkeydown={(e) => { if (e.key === 'Escape' && choosing) { e.stopPropagation(); choosing = false; } }} role="presentation">
    <button class="link now" aria-label={`Shape: ${SHAPES.find(([id]) => id === body.shape)?.[1]}`} aria-expanded={choosing} onclick={() => { choosing = !choosing; }}>{SHAPES.find(([id]) => id === body.shape)?.[1]}<Icon name="down" /></button>
    {#if choosing}<div class="list" role="group" aria-label="Shape">
      {#each SHAPES as [id, name] (id)}<button class="link" aria-pressed={body.shape === id} onclick={() => { void brain.look(body.id, { shape: id }); }}>{name}</button>{/each}
    </div>{/if}
  </div>
{/if}
{#if brain.away && !brain.making}<button class="link whole" onclick={() => { brain.picked = null; brain.scene?.reset(); }}>Show all of it</button>{/if}

{#if brain.making}
  <section class="panel" aria-label="New brain">
    <button class="close" aria-label="Close" onclick={close}><Icon name="close" /></button>
    <NewBrain />
  </section>
{:else if node}
  <section class="panel" aria-label="Selected">
    <button class="close" aria-label="Close" onclick={close}><Icon name="close" /></button>
    <NotePanel {node} onopen={() => { const [screen, item] = place!; close(); if (screen === 'chat') openChat(item); else view.go(screen, item); }} />
  </section>
{:else if answer && question}
  <section class="panel" aria-label="Answer">
    <button class="close" aria-label="Close" onclick={close}><Icon name="close" /></button>
    <Turn message={question} large />
    {#if chat.live && !chat.live.compact}<Turn live={chat.live} />{:else if reply}<Turn message={reply} last />{/if}
    {#if !chat.live}
      <div class="row"><button class="b" onclick={() => openChat(chat.id)}>Open chat</button><button class="link" onclick={() => { chat.fresh(); answer = false; }}>New chat</button></div>
    {/if}
  </section>
{/if}

{#if added && !brain.making && !node && !(answer && question)}
  <section class="panel brain-open" aria-label="Open brain"><BrainPanel body={added} /></section>
{/if}

{#if empty}
  <div class="empty"><i></i><h1>Nothing in here yet</h1><p>Every chat, note, task and project becomes a point of light. Ask something to make the first one.</p></div>
{:else if brain.noDrawing}
  <p class="empty">This device cannot draw the 3D view. Everything else works.</p>
{/if}
{#if brain.problem}<p class="trouble bad" role="alert">{brain.problem} <button class="link" onclick={() => brain.load()}>Try again</button></p>{/if}

{#if !node && !added && !brain.making && !(answer && question)}<Today />{/if}

{#if report && !empty}
  <div class={["time", { covered: answer || node || added || brain.making }]}>
    <div>
      <b>{when}</b>
      {#if !still}<button class="link" onclick={() => (report.playing ? brain.scene?.pause() : brain.scene?.play())}>{report.playing ? 'Pause' : report.age < 1 && report.age > 0 ? 'Continue' : 'Watch it grow'}</button>{/if}
    </div>
    <input type="range" min="0" max="1000" value={Math.round(report.age * 1000)} aria-label="Go back in time" aria-valuetext={when}
      oninput={(e) => { brain.scene?.pause(); brain.scene?.setAge(+e.currentTarget.value / 1000); }}>
    <p>{n(report.now.notes, 'item')}, {n(report.now.links, 'link')}, {n(report.now.parts, 'message or paragraph', 'messages and paragraphs')}</p>
  </div>
{/if}

<div class="ask" bind:offsetHeight={tall}><Composer onsend={() => { brain.picked = null; brain.scene?.pick(null); answer = true; }} /></div>

<style>
  .shapes, .brains, .whole, .panel, .time, .ask, .empty, .trouble { position: fixed; z-index: 2; }
  .shapes { right: 28px; top: calc(20px + var(--safe-top)); z-index: 4; }
  .shapes .now { display: flex; align-items: center; gap: 8px; margin-left: auto; color: var(--ink); }
  .shapes .now :global(svg) { width: 14px; height: 14px; }
  .shapes .list { position: absolute; right: 0; top: 100%; display: grid; min-width: 172px; padding: 6px 0; background: #000; border: 1px solid var(--edge); }
  .shapes .list button { text-align: left; }
  .shapes button, .brains button { height: 40px; padding: 0 12px; flex: none; }
  .brains { left: 252px; right: 420px; top: calc(20px + var(--safe-top)); display: flex; gap: 4px; overflow-x: auto; scrollbar-width: none; }
  .brains button { display: flex; align-items: center; gap: 8px; }
  /* However many brains there are, a new one is always within reach. */
  .brains .new { position: sticky; right: 0; padding: 0 16px 0 34px; margin-left: -18px; background: linear-gradient(90deg, transparent, rgba(0, 0, 0, .94) 28px); }
  .brains i { width: 9px; height: 9px; border-radius: 50%; }
  .brains :global(svg) { width: 16px; height: 16px; }
  .whole { left: 264px; top: calc(62px + var(--safe-top)); text-decoration: underline; text-underline-offset: 5px; text-decoration-color: var(--edge); }
  /* The menu and the panels stay readable when dots run underneath them. */
  .veil { position: fixed; z-index: 1; top: 0; bottom: 0; pointer-events: none; }
  .veil.left { left: 0; width: 330px; background: linear-gradient(90deg, rgba(0, 0, 0, .9) 50%, transparent); }
  .veil.top { left: 0; right: 0; bottom: auto; height: 96px; background: linear-gradient(rgba(0, 0, 0, .86) 40%, transparent); }
  .veil.bottom { display: none; }
  .veil.right { right: 0; width: 420px; background: linear-gradient(270deg, rgba(0, 0, 0, .86) 45%, transparent); }
  .shapes [aria-pressed='true'], .brains [aria-pressed='true'] { text-decoration: underline; text-underline-offset: 8px; text-decoration-thickness: 1.5px; }
  .panel { right: 36px; top: 84px; width: 420px; max-height: calc(100vh - 250px); overflow: auto; display: grid; grid-auto-rows: max-content; gap: 18px; padding: 4px 8px 12px 0; background: rgba(0, 0, 0, .72); box-shadow: 0 2px 34px 26px rgba(0, 0, 0, .72); animation: in .45s var(--ease); }
  @keyframes in { from { opacity: 0; transform: translateY(10px); } }
  .panel.brain-open { width: 340px; }
  .panel :global(.mine) { padding-right: 40px; }
  .row { display: flex; gap: 18px; align-items: center; }
  .close { position: absolute; right: 0; top: 0; width: 40px; height: 40px; display: grid; place-items: center; color: var(--mute); z-index: 1; }
  .close:hover { color: var(--ink); }
  .time { right: 28px; bottom: 22px; width: 264px; }
  .time div { display: flex; justify-content: space-between; align-items: center; }
  .time b { font-weight: 500; }
  .time p { font-size: 13px; color: var(--soft); }
  .ask { left: 50%; bottom: 26px; width: min(620px, calc(100vw - 720px)); min-width: 440px; transform: translateX(-50%); }
  .empty { left: 50%; top: 44%; transform: translate(-40%, -50%); text-align: center; width: min(360px, 80vw); }
  .empty i { display: block; width: 9px; height: 9px; margin: 0 auto 26px; border-radius: 50%; background: #fff; box-shadow: 0 0 22px 5px rgba(140, 180, 255, .55); }
  .empty h1 { font-size: 20px; font-weight: 500; margin-bottom: 8px; }
  .empty p { color: var(--soft); text-wrap: balance; }
  .trouble { left: 50%; top: 26px; transform: translateX(-50%); }
  input[type='range'] { appearance: none; -webkit-appearance: none; width: 100%; height: 28px; cursor: pointer; }
  input[type='range']::-webkit-slider-runnable-track { height: 2px; background: var(--edge); }
  input[type='range']::-moz-range-track { height: 2px; background: var(--edge); }
  input[type='range']::-webkit-slider-thumb { -webkit-appearance: none; width: 16px; height: 16px; border-radius: 50%; background: #fff; margin-top: -7px; }
  input[type='range']::-moz-range-thumb { width: 16px; height: 16px; border: 0; border-radius: 50%; background: #fff; }
  @media (max-width: 1180px) {
    .panel { width: 340px; right: 20px; max-height: calc(100vh - 132px - var(--ask)); }
    .ask { left: 252px; right: 20px; width: auto; min-width: 0; transform: none; }
    .time { bottom: auto; top: 66px; right: 20px; }
    .time.covered { display: none; }
    .panel.brain-open { width: 300px; }
    .brains { right: 350px; }
  }
  @media (max-width: 760px) {
    .veil.left, .veil.right { display: none; }
    .veil.top { height: calc(132px + var(--safe-top)); }
    /* Under the picture everything is text. */
    .veil.bottom { display: block; left: 0; right: 0; top: 38%; background: linear-gradient(transparent, rgba(0, 0, 0, .9) 64px); }
    .brains { left: 6px; right: 0; top: calc(50px + var(--safe-top)); gap: 0; }
    .brains button:not(.new) { padding: 0 10px; }
    .brains button { height: 44px; font-size: 14px; }
    .whole { left: auto; right: 16px; top: calc(94px + var(--safe-top)); min-height: 44px; font-size: 14px; }
    .panel.brain-open { width: auto; }
    .shapes { right: 6px; top: calc(4px + var(--safe-top)); }
    .shapes button { height: 44px; }
    .panel { left: 16px; right: 16px; width: auto; top: calc(44vh + 8px); bottom: calc(var(--bar) + var(--safe-bottom) + 22px + var(--ask) + var(--keys)); max-height: none; padding: 0; background: none; box-shadow: none; align-content: start; }
    .ask { left: 16px; right: 16px; bottom: calc(var(--bar) + var(--safe-bottom) + 12px); }
    :global(.typing) .ask { bottom: calc(var(--keys) + 10px); }
    :global(.typing) .time { display: none; }
    .time { left: 16px; right: 16px; width: auto; top: calc(46vh + 52px); }
    /* Your day needs the room more than the numbers do. */
    .time p { display: none; }
    .empty { top: 30vh; transform: translate(-50%, -50%); }
  }
</style>
