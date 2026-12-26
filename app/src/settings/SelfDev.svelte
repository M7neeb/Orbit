<script lang="ts">
  import { untrack } from 'svelte';
  import { Setting } from '../lib/setting.svelte';
  import Switch from '../parts/Switch.svelte';

  type Info = { auto_dev: boolean; idle_minutes: number; git_remote: string | null; git: boolean; workshop: string; idle_supported: boolean };
  type System = { selfdev: Info; default_model: string | null; advanced_model: string | null; models: { name: string; size: number | null; fits_gpu: boolean | null }[] };
  type Status = { active: boolean; run: { status: string; started_by: string; cycles_completed: number; summary: string | null } | null; cycles: { cycle_no: number; status: string; summary: string | null; error: string | null; test_report: string | null }[] };
  type Summary = { kept: { summary: string | null; commit: string | null; url: string | null }[]; rejected: number; rolled_back: { summary: string | null }[]; unpushed: number; remote: string | null };
  const system = new Setting<System>('/api/system');
  const status = new Setting<Status>('/api/dev/status');
  const day = new Setting<Summary>('/api/dev/summary');
  const RUNS: Record<string, string> = {
    running: 'Working', restarting: 'Starting again', paused_user_back: 'Paused, because you came back', paused_step_limit: 'Step finished', paused_errors: 'Paused after three changes in a row were thrown away',
    paused_rolled_back: 'Paused, the last change was undone', paused_model_error: 'Paused, the model had a problem', paused_after_restart: 'Paused after a restart', paused_cycle_limit: 'Paused after 30 steps', stopped: 'Stopped', error: 'Stopped by an error', model_reported_done: 'Finished',
  };
  const STEPS: Record<string, string> = { accepted: 'Kept', rejected: 'Thrown away', rolled_back: 'Undone', model_error: 'Model problem', model_reported_done: 'Finished' };
  let form = $state({ minutes: 15, remote: '' });
  const fill = () => { if (system.data) form = { minutes: system.data.selfdev.idle_minutes, remote: system.data.selfdev.git_remote ?? '' }; };
  $effect(() => {
    untrack(() => { void system.load().then(fill); void status.load(); void day.load(); });
    const timer = setInterval(() => { if (!status.busy) { void status.load(); void day.load(); } }, 6000);
    return () => clearInterval(timer);
  });
  async function save(e: SubmitEvent) {
    e.preventDefault();
    if (await system.change('/api/settings/selfdev', { idle_minutes: form.minutes, git_remote: form.remote.trim() || null }, { note: 'Saved.' })) fill();
  }
</script>

<p class="quiet">ORBIT writes small improvements to itself. Each one is tested, and thrown away if a test fails. It uses your local model.</p>
{#if status.waiting || system.waiting}<p class="quiet wait">Loading</p>{/if}
{#if status.data}
  {const s = $derived(status.data)}
  <section>
    <h3>{s.active ? (s.run?.started_by === 'idle' ? 'Working while you are away' : 'Working') : s.run ? (RUNS[s.run.status] ?? s.run.status) : 'Not started yet'}</h3>
    {#if s.run}<p class="quiet">{s.run.cycles_completed === 1 ? '1 step' : `${s.run.cycles_completed} steps`} in this run{s.run.summary ? `. ${s.run.summary}` : ''}</p>{/if}
    <div class="row">{#if s.active}<button class="b" disabled={status.busy} onclick={() => status.change('/api/dev/stop', {})}>Stop</button>{:else}<button class="b" disabled={status.busy} onclick={() => status.change('/api/dev/start', {})}>Start</button><button class="link" disabled={status.busy} onclick={() => status.change('/api/dev/start', { steps: 1 })}>Do one step</button>{/if}</div>
  </section>
{/if}
{#if day.data}
  {const d = $derived(day.data)}
  <section>
    <h3>Last 24 hours</h3>
    <p class="quiet">{d.kept.length} kept, {d.rejected} thrown away, {d.rolled_back.length} undone{d.remote && d.unpushed ? `, ${d.unpushed} not uploaded yet` : ''}</p>
    {#if d.kept.length || d.rolled_back.length}<ul>{#each d.kept.slice(-5).reverse() as k, i (i)}<li><span>{k.summary}</span>{#if k.url}<a class="link" href={k.url} target="_blank" rel="noopener noreferrer">Show the change</a>{/if}</li>{/each}{#each d.rolled_back as r, i (i)}<li><span>Undone: {r.summary}</span></li>{/each}</ul>{/if}
  </section>
{/if}
{#if status.data?.cycles.length}
  <details><summary>Steps of this run</summary><ol>{#each status.data.cycles as c (c.cycle_no)}<li><b>Step {c.cycle_no}, {(STEPS[c.status] ?? c.status).toLowerCase()}</b><p>{c.summary || c.error}</p>{#if c.test_report}<pre>{c.test_report}</pre>{/if}</li>{/each}</ol></details>
{/if}
{#if system.data}
  {const d = $derived(system.data.selfdev)}
  <Switch label="Work while I am away" what={d.idle_supported ? 'It starts when nobody uses the PC and stops when you come back.' : 'This PC does not say when it is unused, so you have to start it yourself.'} on={d.auto_dev} off={system.busy || !d.idle_supported} onset={(auto_dev) => system.change('/api/settings/selfdev', { auto_dev })} />
  {#if !d.git}<p class="bad">Git is missing on this PC. Install it from <a href="https://git-scm.com/download/win" target="_blank" rel="noopener noreferrer">git-scm.com</a>, then restart ORBIT.</p>{/if}
  <form class="edit" onsubmit={save}>
    <label>Minutes without use before it starts<input class="in short" type="number" min="1" max="240" bind:value={form.minutes} required></label>
    <label>GitHub address for its changes, if you want them there<input class="in" bind:value={form.remote} maxlength="300" placeholder="https://github.com/you/orbit.git" autocomplete="off" spellcheck="false"></label>
    {#if d.git_remote}<p class="quiet">They go to the branch orbit-selbst. To sign in once, enter this in a terminal:</p><pre>git -C "{d.workshop}" push -u origin orbit-selbst</pre>{/if}
    <div class="row"><button class="b" disabled={system.busy}>Save</button></div>
  </form>
  {#if system.data.models.length}
    {#key system.refused}<label class="edit">Model for this work<select class="in" disabled={system.busy} value={system.data.advanced_model ?? ''} onchange={(e) => system.change('/api/models/advanced', { model: e.currentTarget.value || null })}><option value="">The one that answers you</option>{#each system.data.models.filter((m) => m.name !== system.data!.default_model) as m (m.name)}<option value={m.name}>{m.name}{m.size ? `, ${(m.size / 1e9).toFixed(1)} GB` : ''}{m.fits_gpu === false ? ', too big for the graphics card' : ''}</option>{/each}</select></label>{/key}
  {/if}
{/if}
<p role="status">{system.note}</p>
{#if status.problem || system.problem}<p class="bad" role="alert">{status.problem || system.problem}</p>{/if}

<style>
  section > ul li { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0 20px; min-height: 44px; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
  summary { cursor: pointer; font-weight: 500; min-height: 44px; line-height: 44px; }
  ol { list-style: none; margin: 0; padding: 0; }
  ol li { padding: 10px 0; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
  b { font-weight: 500; }
  pre { margin: 6px 0 0; white-space: pre-wrap; font-size: 13px; color: var(--mute); max-height: 220px; overflow: auto; }
  label.edit { gap: 5px; color: var(--soft); font-size: 14px; }
</style>
