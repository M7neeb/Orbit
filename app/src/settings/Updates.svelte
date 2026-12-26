<script lang="ts">
  import { untrack } from 'svelte';
  import { Setting } from '../lib/setting.svelte';
  import Switch from '../parts/Switch.svelte';

  type Update = { current: string; available: boolean; version: string | null; notes: string | null; state: 'idle' | 'checking' | 'downloading' | 'installing' | 'failed'; progress: number | null; error: string | null; install_requested: boolean; desktop: boolean; auto_update: boolean; update_check: boolean };
  const update = new Setting<Update>('/api/update');
  $effect(() => {
    untrack(() => void update.load());
    const timer = setInterval(() => { if (!update.busy) void update.load(); }, 3000);
    return () => clearInterval(timer);
  });
  const set = (change: { auto_update?: boolean; update_check?: boolean }) => update.change('/api/settings/update', { auto_update: update.data!.auto_update, update_check: update.data!.update_check, ...change });
  const says = $derived.by(() => {
    const u = update.data;
    if (!u) return '';
    if (u.state === 'downloading') return `Downloading ${u.version ?? 'the update'}${u.progress === null ? '' : `, ${u.progress}%`}`;
    if (u.state === 'installing') return 'Installing. ORBIT starts again by itself.';
    if (u.state === 'checking') return 'Looking for updates';
    if (u.available) return `Version ${u.version} is ready.`;
    if (!u.update_check) return 'ORBIT does not look for updates.';
    return u.desktop ? 'This is the newest version.' : 'Updates come through the ORBIT app on the PC. It has not reported in yet.';
  });
</script>

{#if update.waiting}<p class="quiet wait">Loading</p>{/if}
{#if update.data}
  {const u = $derived(update.data)}
  <section>
    <h3>ORBIT {u.current}</h3>
    <p>{says}</p>
    {#if u.available && u.notes}<p class="notes">{u.notes}</p>{/if}
    {#if u.error}<p class="bad">{u.error}</p>{/if}
    {#if u.available && ['idle', 'failed'].includes(u.state)}<button class="b main" disabled={update.busy || u.install_requested} onclick={() => update.change('/api/update/install', {})}>{u.install_requested ? 'Starting' : 'Install now'}</button>{/if}
  </section>
  <Switch label="Look for updates" on={u.update_check} off={update.busy} onset={(update_check) => set({ update_check })} />
  <Switch label="Install them by itself" what="While you are not using the PC." on={u.auto_update} off={update.busy || !u.update_check} onset={(auto_update) => set({ auto_update })} />
{/if}
{#if update.problem}<p class="bad" role="alert">{update.problem}</p>{/if}

<style>
  .notes { white-space: pre-wrap; overflow-wrap: anywhere; color: var(--soft); max-width: 68ch; }
</style>
