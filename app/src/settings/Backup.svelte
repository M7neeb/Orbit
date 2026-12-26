<script lang="ts">
  import { untrack } from 'svelte';
  import { say } from '../lib/dates';
  import { plan } from '../lib/plan.svelte';
  import { Setting } from '../lib/setting.svelte';

  type Backup = { backup_dir: string | null; backup_cloud_dir: string | null; folders: { path: string; last: string | null; error: string | null; files: unknown[] }[]; before_updates: string | null };
  const backup = new Setting<Backup>('/api/backup');
  let form = $state({ dir: '', cloud: '' });
  const fill = () => { form = { dir: backup.data?.backup_dir ?? '', cloud: backup.data?.backup_cloud_dir ?? '' }; };
  const changed = $derived(form.dir.trim() !== (backup.data?.backup_dir ?? '') || form.cloud.trim() !== (backup.data?.backup_cloud_dir ?? ''));
  $effect(() => { untrack(() => void backup.load().then(fill)); });
  async function save(e: SubmitEvent) {
    e.preventDefault();
    if (!(await backup.change('/api/settings/backup', { backup_dir: form.dir.trim() || null, backup_cloud_dir: form.cloud.trim() || null }, { note: 'Saved.' }))) return;
    const folders = backup.data?.folders ?? [];
    if (!folders.length) backup.note = 'Saved. Backups are off.';
    else if (folders.every((f) => f.last === plan.today && !f.error)) backup.note = 'Saved, and backed up.';
    fill();
  }
</script>

<p class="quiet">Once a day ORBIT copies your chats, memory, notes, tasks, appointments and mails. Passwords and keys are not in it.</p>
{#if backup.waiting}<p class="quiet wait">Loading</p>{/if}
{#if backup.data}
  <form class="edit" onsubmit={save}>
    <label>Folder, best on another drive<input class="in" bind:value={form.dir} autocomplete="off" spellcheck="false" placeholder="D:\ORBIT backup"></label>
    <label>Second folder, for example in OneDrive<input class="in" bind:value={form.cloud} autocomplete="off" spellcheck="false"></label>
    <div class="row"><button class="b main" disabled={backup.busy || !changed}>Save</button><button type="button" class="b" disabled={backup.busy || changed || !backup.data.folders.length} onclick={() => backup.change('/api/backup/now', {}, { note: 'Backed up.' })}>{backup.busy ? 'Working' : 'Back up now'}</button></div>
  </form>
  <ul>{#each backup.data.folders as f (f.path)}<li><b>{f.path}</b><small>{f.last ? `Last backup: ${say(f.last, plan.today)}` : 'No backup yet'}{f.files.length ? `, ${f.files.length} kept` : ''}</small>{#if f.error}<small class="bad">{f.error}</small>{/if}</li>{/each}</ul>
  {#if backup.data.before_updates}<p class="quiet path">Before an update ORBIT also copies everything to {backup.data.before_updates}. The last three copies stay there.</p>{/if}
{/if}
<p role="status">{backup.note}</p>
{#if backup.problem}<p class="bad" role="alert">{backup.problem}</p>{/if}

<style>
  li { display: grid; padding: 10px 0; border-bottom: 1px solid var(--line); }
  b { font-weight: 500; overflow-wrap: anywhere; }
  .path { overflow-wrap: anywhere; }
  small { font-size: 14px; color: var(--mute); }
  small.bad { color: var(--bad); }
</style>
