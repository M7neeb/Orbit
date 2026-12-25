<script lang="ts">
  import { onMount } from 'svelte';
  import { brain } from './lib/brain/brain.svelte';
  import { lookOf, type Frame } from './lib/brain/scene';
  import { chat } from './lib/chat.svelte';
  import { view, type Screen } from './lib/view.svelte';
  import Field from './parts/Field.svelte';
  import Icon, { type IconName } from './parts/Icon.svelte';
  import Brain from './screens/Brain.svelte';
  import Chat from './screens/Chat.svelte';

  const menu: [Screen, string, IconName][] = [['brain', 'Brain', 'brain'], ['chat', 'Chat', 'chat']];
  let width = $state(innerWidth), height = $state(innerHeight), keys = $state(0);
  let answer = $state(false);
  const small = $derived(width <= 760);
  const covered = $derived(answer || brain.picked !== null);

  const frame = $derived.by<Frame>(() => {
    if (small) return { x: 0, y: 0.52, far: 6.6, left: 8, right: width - 8, top: 62, bottom: view.screen === 'chat' ? 0 : height * 0.45 };
    if (view.screen === 'chat') {
      const right = width - Math.max(420, Math.min(780, width * 0.54)), room = right - 232;
      return { x: (232 + right) / width - 1, y: 0.04, far: Math.max(3.75, (3.75 * 1.15 * height * 0.56) / Math.max(120, room)), left: 240, right, top: 60, bottom: height - 40 };
    }
    const panel = covered ? (width <= 1180 ? 360 : 456) : 0;
    return { x: panel ? (232 + width - panel) / width - 1 : 0.1, y: 0.06, far: width < 1100 ? 4.6 : 3.75, left: 240, right: width - panel - 20, top: 64, bottom: height - 160 };
  });

  // The address remembers which chat is open.
  $effect(() => {
    const id = chat.messages.length ? chat.id : null;
    if (!chat.loading) view.go(view.screen, id, true);
  });
  $effect(() => { chat.changed; void brain.load(); });

  onMount(() => {
    void chat.refresh();
    if (view.start) void chat.open(view.start);
    view.onBack = (id) => {
      if (id === (chat.messages.length ? chat.id : null)) return;
      if (id) void chat.open(id);
      else chat.fresh();
    };
    const shown = () => {
      if (document.hidden) return;
      void chat.refresh();
      void brain.load();
    };
    document.addEventListener('visibilitychange', shown);
    // The iPhone lays its keyboard over the page instead of making the page smaller.
    const seen = window.visualViewport, move = () => { if (seen) keys = Math.max(0, innerHeight - seen.height - seen.offsetTop); };
    seen?.addEventListener('resize', move);
    seen?.addEventListener('scroll', move);
    return () => {
      document.removeEventListener('visibilitychange', shown);
      seen?.removeEventListener('resize', move);
      seen?.removeEventListener('scroll', move);
    };
  });

  function go(screen: Screen) {
    if (screen === view.screen && screen === 'brain') {
      answer = false;
      brain.picked = null;
      brain.scene?.pick(null);
    }
    view.go(screen, chat.messages.length ? chat.id : null);
  }
</script>

<svelte:window bind:innerWidth={width} bind:innerHeight={height} />

<Field {frame} />
<div class={["shell", { typing: keys > 100 }]} style:--keys="{keys}px">
  <aside>
    <div class="logo"><svg viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="5.5" fill="#fff" /><ellipse cx="14" cy="14" rx="14" ry="5" fill="none" stroke="#fff" stroke-width="1.4" transform="rotate(-28 14 14)" /></svg>ORBIT</div>
    <nav aria-label="Menu">
      {#each menu as [id, name, icon] (id)}<button aria-current={view.screen === id ? 'page' : undefined} onclick={() => go(id)}><Icon name={icon} /><span>{name}</span></button>{/each}
    </nav>
    {#if brain.data && brain.data.totals.notes}
      <div class={["held", { chatting: view.screen === 'chat', covered }]}>
        <p>What ORBIT holds</p>
        {#each brain.data.groups as g, i (g.id)}
          {#if g.count}
            <button aria-pressed={!brain.hidden[g.id]} title="Show or hide in the picture" style:--c={lookOf(g.id).css} onclick={() => { brain.hidden[g.id] = !brain.hidden[g.id]; }}>
              <i></i><span>{g.name}</span><em>{(brain.report?.now.per[i] ?? g.count).toLocaleString('en-GB')}</em>
            </button>
          {/if}
        {/each}
      </div>
    {/if}
  </aside>
  {#if view.screen === 'brain'}<Brain bind:answer />{:else}<Chat />{/if}
</div>

<style>
  aside { position: fixed; z-index: 3; left: 0; top: 0; bottom: 0; width: var(--side); padding: 26px 0 24px 28px; display: flex; flex-direction: column; pointer-events: none; }
  aside > * { pointer-events: auto; }
  .logo { display: flex; align-items: center; gap: 12px; font-size: 19px; font-weight: 600; letter-spacing: .02em; margin-bottom: 26px; }
  .logo svg { width: 28px; height: 28px; overflow: visible; }
  nav { display: flex; flex-direction: column; gap: 2px; margin-left: -12px; }
  nav button { display: flex; align-items: center; gap: 12px; height: 40px; padding: 0 12px; color: var(--mute); font-weight: 500; transition: color .15s; }
  nav button:hover, nav [aria-current] { color: var(--ink); }
  nav [aria-current] span { text-decoration: underline; text-underline-offset: 7px; text-decoration-thickness: 1.5px; }
  .held { margin-top: auto; }
  .held p { margin-bottom: 6px; color: var(--mute); font-size: 14px; }
  .held button { display: grid; grid-template-columns: 12px 1fr auto; gap: 12px; align-items: center; width: 100%; height: 36px; text-align: left; font-weight: 500; transition: opacity .2s; }
  .held i { width: 10px; height: 10px; border-radius: 50%; background: var(--c); border: 2px solid var(--c); }
  .held em { font-style: normal; color: var(--mute); font-size: 14px; font-weight: 400; }
  .held [aria-pressed='false'] { opacity: .5; }
  .held [aria-pressed='false'] i { background: none; }
  @media (max-height: 560px) { .held { display: none; } }
  @media (max-width: 760px) {
    aside { width: auto; right: 0; bottom: auto; padding: calc(16px + var(--safe-top)) 16px 0; }
    .logo { margin: 0; }
    .shell:has(:global(.chat)) .logo { display: none; }
    nav { position: fixed; left: 0; right: 0; bottom: 0; flex-direction: row; justify-content: space-around; margin: 0; background: #000; border-top: 1px solid var(--line); height: calc(var(--bar) + var(--safe-bottom)); padding-bottom: var(--safe-bottom); align-items: center; }
    nav button { flex-direction: column; justify-content: center; gap: 2px; height: 52px; min-width: 72px; font-size: 12px; padding: 4px 10px; }
    nav [aria-current] span { text-decoration: none; }
    .typing nav, .chatting, .held.covered { display: none; }
    .held { position: fixed; left: 0; right: 0; top: 46vh; margin: 0; display: flex; overflow-x: auto; gap: 20px; padding: 0 16px; scrollbar-width: none; }
    .held.chatting, .held.covered { display: none; }
    .held p, .held em { display: none; }
    .held button { width: auto; display: flex; gap: 8px; flex: none; height: 44px; }
  }
</style>
