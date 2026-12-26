<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import { brain } from './lib/brain/brain.svelte';
  import { news } from './lib/news.svelte';
  import { importOld } from './lib/old';
  import { sky } from './lib/weather.svelte';
  import { colorOf } from './lib/brain/looks';
  import type { Frame } from './lib/brain/scene';
  import { device } from './lib/device.svelte';
  import { chat } from './lib/chat.svelte';
  import { plan } from './lib/plan.svelte';
  import { push } from './lib/push.svelte';
  import { showsChat, view, type Screen } from './lib/view.svelte';
  import Field from './parts/Field.svelte';
  import Finder from './parts/Finder.svelte';
  import Icon, { type IconName } from './parts/Icon.svelte';
  import News from './parts/News.svelte';
  import Brain from './screens/Brain.svelte';
  import Calendar from './screens/Calendar.svelte';
  import Chat from './screens/Chat.svelte';
  import Mail from './screens/Mail.svelte';
  import Memory from './screens/Memory.svelte';
  import Notes from './screens/Notes.svelte';
  import Pc from './screens/Pc.svelte';
  import Settings from './screens/Settings.svelte';
  import Tasks from './screens/Tasks.svelte';
  import Web from './screens/Web.svelte';

  const menu: [Screen, string, IconName][] = [['brain', 'Brain', 'brain'], ['chat', 'Chat', 'chat'], ['calendar', 'Calendar', 'calendar'], ['tasks', 'Tasks', 'tasks'], ['notes', 'Notes', 'notes'], ['mail', 'Mail', 'mail'], ['web', 'Web', 'web'], ['memory', 'Memory', 'memory'], ['pc', 'PC', 'pc'], ['settings', 'Settings', 'settings']];
  // A phone has room for four; the others are behind "More".
  const FIRST = 4;
  // Half a minute is soon enough for what the phone or Telegram adds.
  const LOOK_AGAIN = 30_000;
  let width = $state(innerWidth), height = $state(innerHeight), keys = $state(0);
  let answer = $state(false);
  let more = $state(false);
  let finding = $state(false);
  /** Height of the messages, which stand on the menu bar of a phone. */
  let high = $state(0);
  /** No model has ever been chosen: the settings then begin with a welcome. */
  let first = $state(false);
  const small = $derived(width <= 760);
  const covered = $derived(answer || brain.picked !== null || brain.making);
  /** A brain that was added is open: its panel stands where the day does. */
  const added = $derived(brain.many && brain.open !== null && brain.open !== 'own');

  const place = $derived.by<Frame>(() => {
    if (small) return { x: 0, y: 0.52, far: 6.6, left: 8, right: width - 8, top: 100, bottom: view.screen === 'brain' ? height * 0.45 : 0 };
    if (view.screen !== 'brain') {
      const panel = view.screen === 'chat' ? Math.max(420, Math.min(780, width * 0.54)) : Math.max(520, Math.min(1240, width * 0.68));
      const right = width - panel, room = right - 232;
      return { x: (232 + right) / width - 1, y: 0.04, far: Math.max(3.75, (3.75 * 1.15 * height * 0.56) / Math.max(120, room)), left: 240, right, top: 60, bottom: height - 40, quiet: view.screen !== 'chat' };
    }
    const panel = covered ? (width <= 1180 ? 360 : 456) : 0;
    // Your day stands on the right. In a narrow window the brain moves into the room beside it.
    const beside = panel || (width <= 1180 ? (added ? 340 : 292) : added ? 390 : 0);
    return { x: beside ? (232 + width - beside) / width - 1 : 0.1, y: 0.06, far: width < 1100 ? 4.6 : 3.75, left: 240, right: width - (panel || (added ? 390 : 292)) - 20, top: 64, bottom: height - 160 };
  });
  const frame = $derived<Frame>({ ...place, behind: view.screen !== 'brain' });

  // The address remembers which chat is open.
  $effect(() => {
    const id = chat.messages.length ? chat.id : null;
    if (!chat.loading && showsChat(view.screen)) view.go(view.screen, id, true);
  });
  $effect(() => { chat.changed; plan.changed; void brain.load(); });
  $effect(() => {
    chat.changed;
    if (view.screen === 'chat') return;
    void untrack(() => plan.retry());
    const again = setInterval(() => { if (!document.hidden) void plan.load(); }, LOOK_AGAIN);
    return () => clearInterval(again);
  });

  $effect(() => { if (device.remote) return untrack(() => push.start()); });

  $effect(() => {
    if (first || chat.model !== null || device.remote !== false || view.screen !== 'brain' || view.start) return;
    first = true;
    view.go('settings', 'model', true);
  });
  $effect(() => { if (view.screen !== 'settings') first = first && chat.model === null; });

  onMount(() => {
    // A notification opens ORBIT with what it was about.
    const about = new URLSearchParams(location.search), reminder = about.get('reminder')?.match(/^(task|event):(\d+)$/), panel = about.get('panel');
    if (location.search) history.replaceState(history.state, '', location.pathname + location.hash);
    if (panel === 'mails') view.go('mail', null, true);
    if (panel === 'kalender') view.go('calendar', null, true);
    if (reminder) news.remind(reminder[1] as 'task' | 'event', +reminder[2]);
    void importOld().then(() => plan.load());
    sky.start();
    const quiet = news.start();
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
      if (view.screen !== 'chat') void plan.load();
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
      quiet();
    };
  });

  function go(screen: Screen) {
    more = finding = false;
    if (screen === view.screen && screen === 'brain') {
      answer = false;
      brain.picked = null;
      brain.scene?.pick(null);
    }
    // Tapped again, a screen goes back to its start.
    if (screen === view.screen && !showsChat(screen) && view.item === null) return;
    view.go(screen, showsChat(screen) && chat.messages.length ? chat.id : null);
  }
</script>

<svelte:window bind:innerWidth={width} bind:innerHeight={height} onkeydown={(e) => {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') { e.preventDefault(); more = false; finding = !finding; return; }
  const to = e.altKey && !e.ctrlKey && !e.metaKey && /^\d$/.test(e.key) ? menu[(+e.key + 9) % 10] : undefined;
  if (to) { e.preventDefault(); go(to[0]); }
}} />

<Field {frame} low={device.low} />
<div class={["shell", { typing: keys > 100, news: news.items.length }]} style:--keys="{keys}px" style:--news="{news.items.length ? high : 0}px">
  <aside>
    <div class="logo"><svg viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="5.5" fill="#fff" /><ellipse cx="14" cy="14" rx="14" ry="5" fill="none" stroke="#fff" stroke-width="1.4" transform="rotate(-28 14 14)" /></svg>ORBIT</div>
    {#if !small}<button class="find" onclick={() => { finding = true; }}><Icon name="search" /><span>Search</span><kbd>Ctrl K</kbd></button>{/if}
    <nav aria-label="Menu">
      {#each small ? menu.slice(0, FIRST) : menu as [id, name, icon] (id)}<button aria-current={view.screen === id ? 'page' : undefined} onclick={() => go(id)}><Icon name={icon} /><span>{name}</span></button>{/each}
      {#if small}<button aria-expanded={more} aria-current={!more && menu.slice(FIRST).some(([id]) => id === view.screen) ? 'page' : undefined} onclick={() => { more = !more; }}><Icon name="more" /><span>More</span></button>{/if}
    </nav>
    <News bind:high />
    {#if small && more}
      <div class="rest" role="group" aria-label="More"><button onclick={() => { more = false; finding = true; }}><Icon name="search" />Search</button>{#each menu.slice(FIRST) as [id, name, icon] (id)}<button aria-current={view.screen === id ? 'page' : undefined} onclick={() => go(id)}><Icon name={icon} />{name}</button>{/each}</div>
    {/if}
    {#if brain.data && brain.data.totals.notes}
      <div class={["held", { all: brain.many && !brain.open, working: view.screen !== 'brain', covered: covered || added }]}>
        {#if brain.many && !brain.open}
          <p>What ORBIT holds</p>
          {#each brain.bodies as b (b.id)}<button aria-label={`Open ${b.name}`} style:--c={colorOf(b.color).css} onclick={() => { brain.enter(b.id); view.go('brain', chat.messages.length ? chat.id : null); }}><i></i><span>{b.name}</span><em>{b.totals.notes.toLocaleString('en-GB')}</em></button>{/each}
        {:else}
        <p>{brain.many ? `In ${brain.body?.name}` : 'What ORBIT holds'}</p>
        {#each brain.data.groups as g, i (g.id)}
          {#if g.count && g.body === brain.body?.id}
            <button aria-pressed={!brain.hidden[g.id]} title="Show or hide in the picture" style:--c={brain.regions.get(g.id)?.css} onclick={() => { brain.hidden[g.id] = !brain.hidden[g.id]; }}>
              <i></i><span>{g.name}</span><em>{(brain.report?.now.per[i] ?? g.count).toLocaleString('en-GB')}</em>
            </button>
          {/if}
        {/each}
        {/if}
      </div>
    {/if}
  </aside>
  {#if view.screen === 'brain'}<Brain bind:answer />{:else if view.screen === 'chat'}<Chat />{:else if view.screen === 'calendar'}<Calendar />{:else if view.screen === 'tasks'}<Tasks />{:else if view.screen === 'notes'}<Notes />{:else if view.screen === 'mail'}<Mail />{:else if view.screen === 'web'}<Web />{:else if view.screen === 'memory'}<Memory />{:else if view.screen === 'pc'}<Pc />{:else}<Settings {first} />{/if}
  {#if finding}<Finder {menu} onclose={() => { finding = false; }} />{/if}
</div>

<style>
  aside { position: fixed; z-index: 3; left: 0; top: 0; bottom: 0; width: var(--side); padding: 26px 0 24px 28px; display: flex; flex-direction: column; pointer-events: none; }
  aside { overflow-y: auto; scrollbar-width: none; }
  aside > * { pointer-events: auto; flex: none; }
  .logo { display: flex; align-items: center; gap: 12px; font-size: 19px; font-weight: 600; letter-spacing: .02em; margin-bottom: 26px; }
  .logo svg { width: 28px; height: 28px; overflow: visible; }
  nav { display: flex; flex-direction: column; gap: 2px; margin-left: -12px; }
  nav button { display: flex; align-items: center; gap: 12px; height: 40px; padding: 0 12px; color: var(--mute); font-weight: 500; transition: color .15s; }
  nav button:hover, nav [aria-current] { color: var(--ink); }
  nav [aria-current] span { text-decoration: underline; text-underline-offset: 7px; text-decoration-thickness: 1.5px; }
  .find { display: flex; align-items: center; gap: 12px; height: 40px; margin: 0 0 2px; color: var(--mute); font-weight: 500; text-align: left; }
  .find:hover { color: var(--ink); }
  .find kbd { font: inherit; font-size: 13px; margin-left: auto; }
  .held { margin-top: auto; }
  .held p { margin-bottom: 6px; color: var(--mute); font-size: 14px; }
  .held button { display: grid; grid-template-columns: 12px 1fr auto; gap: 12px; align-items: center; width: 100%; height: 36px; text-align: left; font-weight: 500; transition: opacity .2s; }
  .held i { width: 10px; height: 10px; border-radius: 50%; background: var(--c); border: 2px solid var(--c); }
  .held em { font-style: normal; color: var(--mute); font-size: 14px; font-weight: 400; }
  .held [aria-pressed='false'] { opacity: .5; }
  .held [aria-pressed='false'] i { background: none; }
  @media (max-height: 820px) { .held { display: none; } }
  @media (max-height: 960px) { .news .held { display: none; } }
  @media (max-width: 760px) {
    aside { width: auto; right: 0; bottom: auto; padding: calc(16px + var(--safe-top)) 16px 0; }
    .logo { margin: 0; align-self: flex-start; }
    .shell:has(:global(.chat)) .logo, .shell:has(:global(.work)) .logo { display: none; }
    aside { overflow: visible; }
    .shell { --bar: calc(var(--nav) + var(--news)); }
    nav { position: fixed; left: 0; right: 0; bottom: 0; flex-direction: row; justify-content: space-around; margin: 0; background: #000; border-top: 1px solid var(--line); height: calc(var(--nav) + var(--safe-bottom)); padding-bottom: var(--safe-bottom); align-items: center; }
    nav button { flex-direction: column; justify-content: center; gap: 2px; height: 52px; min-width: 64px; font-size: 12px; padding: 4px 6px; }
    nav [aria-current] span { text-decoration: none; }
    .typing nav, .typing .rest { display: none; }
    .rest { position: fixed; z-index: 6; left: 0; right: 0; bottom: calc(var(--nav) + var(--safe-bottom)); background: #000; border-top: 1px solid var(--line); padding: 6px 16px; }
    .rest button { display: flex; align-items: center; gap: 14px; width: 100%; height: 50px; color: var(--soft); font-weight: 500; }
    .rest [aria-current] { color: var(--ink); }
    .held { position: fixed; left: 0; right: 0; top: 46vh; margin: 0; display: flex; overflow-x: auto; gap: 20px; padding: 0 16px; scrollbar-width: none; }
    /* The row at the top already says it. */
    .held.working, .held.covered, .held.all { display: none; }
    .held p, .held em { display: none; }
    .held button { width: auto; display: flex; gap: 8px; flex: none; height: 44px; }
  }
</style>
