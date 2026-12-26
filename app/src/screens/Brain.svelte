<script lang="ts">
  import { brain } from '../lib/brain/brain.svelte';
  import { lookOf } from '../lib/brain/scene';
  import type { ShapeName } from '../lib/brain/shapes';
  import { chat } from '../lib/chat.svelte';
  import { view, type Screen } from '../lib/view.svelte';
  import Composer from '../parts/Composer.svelte';
  import Icon from '../parts/Icon.svelte';
  import Turn from '../parts/Turn.svelte';
  let { answer = $bindable(false) }: { answer: boolean } = $props();

  const shapes: [ShapeName, string][] = [['brain', 'Brain'], ['planet', 'Planet'], ['galaxy', 'Galaxy'], ['hole', 'Black hole']];
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const n = (x: number, one: string, many = one + 's') => `${x.toLocaleString('en-GB')} ${x === 1 ? one : many}`;
  const day = (iso: string, options: Intl.DateTimeFormatOptions) => new Date(iso + 'T12:00').toLocaleDateString('en-GB', options);

  const report = $derived(brain.report);
  const node = $derived(brain.node);
  // Where the thing behind a dot is shown.
  const place = $derived.by((): [Screen, string, string] | null => {
    const [group, key] = node?.id.split(/:(.*)/) ?? [];
    if (group === 'notes') return ['notes', key, 'Open note'];
    if (group === 'facts') return ['memory', key, 'Open in Memory'];
    if (group === 'projects') return ['tasks', 'p' + key, 'Show its tasks'];
    if (group === 'plans') return key[0] === 't' ? ['tasks', key.slice(1), 'Open task'] : ['calendar', key, 'Open appointment'];
    return null;
  });
  const question = $derived(chat.messages.findLast((m) => m.role === 'user') ?? null);
  const reply = $derived(chat.live ? null : chat.messages.at(-1)?.role === 'assistant' ? chat.messages.at(-1)! : null);
  const empty = $derived(brain.data !== null && brain.data.totals.notes === 0);
  const when = $derived(!report || report.age >= 1 ? 'Today' : day(report.day, { day: 'numeric', month: 'short', year: 'numeric' }));

  function close() {
    if (node) { brain.picked = null; brain.scene?.pick(null); } else answer = false;
  }
  async function openChat(id: string) {
    brain.picked = null;
    brain.scene?.pick(null);
    view.go('chat', id);
    if (id !== chat.id) await chat.open(id);
  }
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape' && !(e.target instanceof HTMLTextAreaElement)) close(); }} />

<div class="shapes" role="group" aria-label="Shape">
  {#each shapes as [id, name] (id)}<button class="link" aria-pressed={brain.shape === id} onclick={() => { brain.shape = id; }}>{name}</button>{/each}
</div>

{#if node}
  <section class="panel" aria-label="Selected">
    <button class="close" aria-label="Close" onclick={close}><Icon name="close" /></button>
    <h2>{node.title}</h2>
    <p class="quiet"><i style:background={lookOf(node.group).css}></i>{brain.data?.groups.find((g) => g.id === node.group)?.name}, since {day(node.born, { day: 'numeric', month: 'long', year: 'numeric' })}</p>
    {#if node.group === 'chats'}<button class="b" onclick={() => openChat(node.id.slice(6))}>Open chat</button>
    {:else if place}<button class="b" onclick={() => { const [screen, item] = place; close(); view.go(screen, item); }}>{place[2]}</button>{/if}
  </section>
{:else if answer && question}
  <section class="panel" aria-label="Answer">
    <button class="close" aria-label="Close" onclick={close}><Icon name="close" /></button>
    <Turn message={question} large />
    {#if chat.live}<Turn live={chat.live} />{:else if reply}<Turn message={reply} last />{/if}
    {#if !chat.live}
      <div class="row"><button class="b" onclick={() => openChat(chat.id)}>Open chat</button><button class="link" onclick={() => { chat.fresh(); answer = false; }}>New chat</button></div>
    {/if}
  </section>
{/if}

{#if empty}
  <div class="empty"><i></i><h1>Nothing in here yet</h1><p>Every chat, note, task and project becomes a point of light. Ask something to make the first one.</p></div>
{:else if brain.noDrawing}
  <p class="empty">This device cannot draw the 3D view. Everything else works.</p>
{/if}
{#if brain.problem}<p class="trouble bad" role="alert">{brain.problem} <button class="link" onclick={() => brain.load()}>Try again</button></p>{/if}

{#if report && !empty}
  <div class={["time", { covered: answer || node }]}>
    <div>
      <b>{when}</b>
      {#if !still}<button class="link" onclick={() => (report.playing ? brain.scene?.pause() : brain.scene?.play())}>{report.playing ? 'Pause' : report.age < 1 && report.age > 0 ? 'Continue' : 'Watch it grow'}</button>{/if}
    </div>
    <input type="range" min="0" max="1000" value={Math.round(report.age * 1000)} aria-label="Go back in time" aria-valuetext={when}
      oninput={(e) => { brain.scene?.pause(); brain.scene?.setAge(+e.currentTarget.value / 1000); }}>
    <p>{n(report.now.notes, 'item')}, {n(report.now.links, 'link')}, {n(report.now.parts, 'message or paragraph', 'messages and paragraphs')}</p>
  </div>
{/if}

<div class="ask"><Composer onsend={() => { brain.picked = null; brain.scene?.pick(null); answer = true; }} /></div>

<style>
  .shapes, .panel, .time, .ask, .empty, .trouble { position: fixed; z-index: 2; }
  .shapes { right: 28px; top: calc(20px + var(--safe-top)); display: flex; gap: 4px; }
  .shapes button { height: 40px; padding: 0 12px; }
  .shapes [aria-pressed='true'] { text-decoration: underline; text-underline-offset: 8px; text-decoration-thickness: 1.5px; }
  .panel { right: 36px; top: 84px; width: 420px; max-height: calc(100vh - 250px); overflow: auto; display: grid; gap: 18px; padding: 4px 8px 12px 0; background: rgba(0, 0, 0, .72); box-shadow: 0 2px 34px 26px rgba(0, 0, 0, .72); animation: in .45s var(--ease); }
  @keyframes in { from { opacity: 0; transform: translateY(10px); } }
  .panel h2 { font-size: 23px; line-height: 1.25; font-weight: 500; text-wrap: balance; padding-right: 40px; overflow-wrap: anywhere; }
  .panel .quiet { display: flex; align-items: center; gap: 10px; }
  .panel .quiet i { width: 9px; height: 9px; border-radius: 50%; }
  .panel .b { justify-self: start; }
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
    .panel { width: 340px; right: 20px; max-height: calc(100vh - 250px); }
    .ask { left: 252px; right: 20px; width: auto; min-width: 0; transform: none; }
    .time { bottom: auto; top: 66px; right: 20px; }
    .time.covered { display: none; }
  }
  @media (max-width: 760px) {
    .shapes { right: 6px; top: calc(8px + var(--safe-top)); gap: 0; }
    .shapes button { padding: 0 8px; font-size: 14px; height: 44px; }
    .panel { left: 16px; right: 16px; width: auto; top: calc(44vh + 8px); bottom: calc(var(--bar) + var(--safe-bottom) + 84px + var(--keys)); max-height: none; padding: 0; background: none; box-shadow: none; align-content: start; }
    .panel:has(~ .ask :global(.meter)) { bottom: calc(var(--bar) + var(--safe-bottom) + 140px + var(--keys)); }
    .panel h2 { font-size: 20px; }
    .ask { left: 16px; right: 16px; bottom: calc(var(--bar) + var(--safe-bottom) + 12px); }
    :global(.typing) .ask { bottom: calc(var(--keys) + 10px); }
    :global(.typing) .time { display: none; }
    .time { left: 16px; right: 16px; width: auto; top: calc(46vh + 52px); }
    .empty { top: 30vh; transform: translate(-50%, -50%); }
  }
</style>
