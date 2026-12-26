<script lang="ts">
  import { untrack } from 'svelte';
  import { chat } from '../lib/chat.svelte';
  import { say as day, iso } from '../lib/dates';
  import { device } from '../lib/device.svelte';
  import { plan } from '../lib/plan.svelte';
  import { Setting } from '../lib/setting.svelte';
  import { view } from '../lib/view.svelte';
  import Switch from '../parts/Switch.svelte';
  import Work from '../parts/Work.svelte';

  type Control = { enabled: boolean; remote: boolean };
  type Entry = { at: string; origin: string; text: string; result: string };
  const control = new Setting<Control>('/api/settings/pc');
  const log = new Setting<{ entries: Entry[] }>('/api/pc/log');
  const phones = new Setting<{ devices: { id: number; name: string }[] }>('/api/phone');
  const TRY = ['Take a screenshot', 'Open Spotify', 'Turn the volume down to 20', 'Find the file “report”', 'Close Discord', 'Shut the PC down'];
  const RESULTS: Record<string, string> = { done: 'Done', failed: 'Did not work', refused: 'Not allowed', cancelled: 'Called off', asked: 'Asked you first', started: 'Running' };
  let all = $state(false);

  $effect(() => {
    if (device.remote !== false) return;
    untrack(() => { void control.load(); void log.load(); void phones.load(); });
    const timer = setInterval(() => { if (!document.hidden) void log.load(); }, 5000);
    return () => clearInterval(timer);
  });
  const who = (origin: string) => (origin === 'pc' ? '' : origin === 'telegram' ? 'Telegram' : phones.data?.devices.find((d) => `phone:${d.id}` === origin)?.name ?? 'a phone');
  const set = (change: Partial<Control>) => control.change('/api/settings/pc', { ...control.data!, ...change }, { whole: true });
  function use(text: string) {
    // Into the box, not straight to the PC: it can still be changed there, and what was typed stays.
    chat.draft = chat.draft.trim() && !TRY.includes(chat.draft) ? `${chat.draft.trimEnd()}\n${text}` : text;
    view.go('chat', chat.messages.length ? chat.id : null);
  }
  const shown = $derived((log.data?.entries ?? []).slice(0, all ? 100 : 12));
</script>

<Work title="PC" problem={control.problem || log.problem} onretry={() => { void control.retry(); void log.retry(); }}>
  <div class="page">
    <section>
      <h2>Tell ORBIT what to do</h2>
      <p class="quiet">It opens programs, websites and files, plays music, takes screenshots and installs things. Before it closes a program, installs something or shuts the PC down, it asks you. It never touches Windows’ own folders.</p>
      <ul class="try">{#each TRY as t (t)}<li><button onclick={() => use(t)}>{t}</button></li>{/each}</ul>
    </section>
    {#if device.remote === null || (device.remote === false && control.waiting)}<p class="quiet">Loading</p>
    {:else if device.remote}<p class="quiet">What ORBIT did, and whether it may, is kept at the PC.</p>
    {:else}
      {#if control.data}
        <div>
          <Switch label="Control this PC" on={control.data.enabled} off={control.busy} onset={(enabled) => set({ enabled })} />
          <Switch label="Also from your phone and Telegram" on={control.data.remote} off={control.busy || !control.data.enabled} onset={(remote) => set({ remote })} />
        </div>
      {/if}
      <section>
        <h2>What it did</h2>
        {#if log.waiting}<p class="quiet">Loading</p>{/if}
        {#if log.data}
          <ul class="log">
            {#each shown as e, i (i)}<li><span>{e.text}</span><small class={{ bad: e.result === 'failed' }}>{RESULTS[e.result] ?? e.result}{who(e.origin) ? `, from ${who(e.origin)}` : ''}</small><time datetime={e.at}>{day(iso(new Date(e.at)), plan.today)}, {new Date(e.at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}</time></li>
            {:else}<li class="quiet">Nothing yet.</li>{/each}
          </ul>
          {#if log.data.entries.length > 12}<button class="link" onclick={() => { all = !all; }}>{all ? 'Show fewer' : `Show all ${log.data.entries.length}`}</button>{/if}
        {/if}
      </section>
    {/if}
  </div>
</Work>

<style>
  .page { display: grid; gap: 34px; max-width: 760px; }
  section { display: grid; gap: 10px; justify-items: start; }
  h2 { font-size: 16px; font-weight: 500; }
  section > .quiet { max-width: 68ch; }
  ul { list-style: none; margin: 0; padding: 0; width: 100%; }
  .try { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 0 32px; margin-top: 6px; }
  .try button { width: 100%; min-height: 46px; text-align: left; border-bottom: 1px solid var(--line); color: var(--soft); font-weight: 500; }
  .try button:hover { color: var(--ink); border-color: var(--mute); }
  .log li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 20px; padding: 10px 0; border-bottom: 1px solid var(--line); }
  .log span { overflow-wrap: anywhere; }
  .log small { grid-row: 2; font-size: 14px; color: var(--mute); }
  .log small.bad { color: var(--bad); }
  time { color: var(--mute); font-size: 14px; }
</style>
