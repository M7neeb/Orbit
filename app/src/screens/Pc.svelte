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

  type Control = { enabled: boolean; remote: boolean; full: boolean };
  type Entry = { at: string; origin: string; text: string; result: string; undo: number | null };
  const control = new Setting<Control>('/api/settings/pc');
  const log = new Setting<{ entries: Entry[] }>('/api/pc/log');
  const folders = new Setting<{ folders: string[] }>('/api/pc/folders');
  const phones = new Setting<{ devices: { id: number; name: string }[] }>('/api/phone');
  const TRY = ['Take a screenshot', 'Open Spotify', 'Turn the volume down to 20', 'Find the file “report”', 'Tidy up my Downloads folder', 'Which windows are open?', 'How full are my drives?', 'Shut the PC down'];
  const RESULTS: Record<string, string> = { done: 'Done', failed: 'Did not work', refused: 'Not allowed', cancelled: 'Called off', asked: 'Asked you first', started: 'Running' };
  let all = $state(false);

  $effect(() => {
    if (device.remote !== false) return;
    untrack(() => { void control.load(); void log.load(); void phones.load(); void folders.load(); });
    const timer = setInterval(() => { if (!document.hidden) void log.load(); }, 5000);
    return () => clearInterval(timer);
  });
  const who = (origin: string) => (origin === 'pc' ? '' : origin === 'telegram' ? 'Telegram' : phones.data?.devices.find((d) => `phone:${d.id}` === origin)?.name ?? 'a phone');
  const set = (change: Partial<Control>) => control.change('/api/settings/pc', { ...control.data!, ...change }, { whole: true });
  let folder = $state('');
  async function allow(e: SubmitEvent) {
    e.preventDefault();
    if (folder.trim() && (await folders.change('/api/pc/folders', { path: folder.trim() }, { whole: true }))) folder = '';
  }
  const undo = (change: number) => log.change('/api/pc/undo', { id: change }, { note: 'Undone.' });
  function use(text: string) {
    // Into the box, not straight to the PC: it can still be changed there, and what was typed stays.
    chat.draft = chat.draft.trim() && !TRY.includes(chat.draft) ? `${chat.draft.trimEnd()}\n${text}` : text;
    view.go('chat', chat.messages.length ? chat.id : null);
  }
  const shown = $derived((log.data?.entries ?? []).slice(0, all ? 100 : 12));
</script>

<Work title="PC" problem={control.problem || log.problem || folders.problem} onretry={() => { void control.retry(); void log.retry(); void folders.retry(); }}>
  <div class="page">
    <section>
      <h2>Tell ORBIT what to do</h2>
      <p class="quiet">It opens programs and websites, works with your files, runs commands and uses other programs for you. {control.data?.full ? 'It has full access and does not ask first.' : 'Before it runs a command, presses a button in a program, closes or installs something or shuts the PC down, it asks you.'} It never touches Windows’ own folders and never fills in passwords.</p>
      <ul class="try">{#each TRY as t (t)}<li><button onclick={() => use(t)}>{t}</button></li>{/each}</ul>
    </section>
    {#if device.remote === null || (device.remote === false && control.waiting)}<p class="quiet wait">Loading</p>
    {:else if device.remote}<p class="quiet">What ORBIT did, and whether it may, is kept at the PC.</p>
    {:else}
      {#if control.data}
        <div>
          <Switch label="Control this PC" on={control.data.enabled} off={control.busy} onset={(enabled) => set({ enabled })} />
          <Switch label="Also from your phone and Telegram" on={control.data.remote} off={control.busy || !control.data.enabled} onset={(remote) => set({ remote })} />
          <Switch label="Full access without asking" what="ORBIT runs commands, uses programs, installs, closes and deletes by itself, in every folder. Only file changes can be undone, so a mistake can cost you something. If it has just read a website, a mail or a browser window, it still asks." on={control.data.full} off={control.busy || !control.data.enabled} onset={(full) => set({ full })} />
        </div>
      {/if}
      {#if folders.data}
        <section>
          <h2>Folders</h2>
          <p class="quiet">{control.data?.full ? 'With full access ORBIT works in every folder. In these it looks first.' : 'In these folders ORBIT reads and changes text files, and moves and renames things, without asking each time.'} Every change can be undone below.</p>
          {#if folders.data.folders.length}<ul class="folders">{#each folders.data.folders as f (f)}<li><span>{f}</span><button class="link" disabled={folders.busy} aria-label={`Remove ${f}`} onclick={() => folders.change(`/api/pc/folders?path=${encodeURIComponent(f)}`, undefined, { method: 'DELETE', whole: true })}>Remove</button></li>{/each}</ul>{/if}
          <form class="quick" onsubmit={allow}><input class="in" bind:value={folder} aria-label="Folder to allow" placeholder="C:\Users\Name\Documents" autocomplete="off" spellcheck="false"><button class="b" disabled={folders.busy || !folder.trim()}>Allow</button></form>
        </section>
      {/if}
      <section>
        <h2>What it did</h2>
        {#if log.note}<p role="status">{log.note}</p>{/if}
        {#if log.waiting}<p class="quiet wait">Loading</p>{/if}
        {#if log.data}
          <ul class="log">
            {#each shown as e, i (i)}<li><span>{e.text}</span><small class={{ bad: e.result === 'failed' }}>{RESULTS[e.result] ?? e.result}{who(e.origin) ? `, from ${who(e.origin)}` : ''}{#if e.undo}<button class="link" disabled={log.busy} aria-label={`Undo ${e.text}`} onclick={() => undo(e.undo!)}>Undo</button>{/if}</small><time datetime={e.at}>{day(iso(new Date(e.at)), plan.today)}, {new Date(e.at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}</time></li>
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
  @media (max-width: 560px) {
    .try { display: flex; flex-wrap: wrap; gap: 0 22px; }
    .try button { width: auto; min-height: 44px; border: 0; text-decoration: underline; text-decoration-color: var(--edge); text-underline-offset: 5px; text-decoration-thickness: 1px; }
  }
  .log li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 20px; padding: 10px 0; border-bottom: 1px solid var(--line); }
  .folders li { display: flex; justify-content: space-between; align-items: center; gap: 20px; min-height: 48px; padding: 8px 0; border-bottom: 1px solid var(--line); }
  .folders button { flex: none; }
  .folders span { min-width: 0; overflow-wrap: anywhere; }
  .log small button { margin-left: 14px; }
  .log span { overflow-wrap: anywhere; }
  .log small { grid-row: 2; font-size: 14px; color: var(--mute); }
  .log small.bad { color: var(--bad); }
  time { color: var(--mute); font-size: 14px; }
</style>
