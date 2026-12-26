<script lang="ts">
  import { untrack } from 'svelte';
  import { lookOf } from '../lib/brain/looks';
  import { GROUPS, groupOf, say } from '../lib/dates';
  import { plan, type Project, type Task } from '../lib/plan.svelte';
  import { reveal } from '../lib/reveal';
  import { view } from '../lib/view.svelte';
  import Icon from '../parts/Icon.svelte';
  import Sure from '../parts/Sure.svelte';
  import Work from '../parts/Work.svelte';

  let quick = $state('');
  let busy = $state(false);
  let part = $state<'open' | 'done' | 'projects'>('open');
  let form = $state({ title: '', date: '', time: '', project: '' });
  let last = $state<Task | null>(null);
  let newProject = $state('');
  let openProject = $state<number | null>(null);
  let pform = $state({ name: '', description: '', due: '' });

  // The address holds the project that is shown, the task that is open, or both: "p3", "12", "p3.12". p0 stands for no project.
  const place = $derived(view.item?.match(/^(?:p(\d+))?\.?(\d+)?$/));
  const filter = $derived(place?.[1] ? +place[1] : null);
  const editing = $derived(place?.[2] ? +place[2] : null);
  const show = (project: number | null, task: number | null) => view.go('tasks', [project !== null && `p${project}`, task].filter(Boolean).join('.') || null, true);
  const close = () => show(filter, null);
  const shown = $derived((plan.data?.tasks ?? []).filter((t) => filter === null || (t.project_id ?? 0) === filter));
  const open = $derived(shown.filter((t) => !t.done_at));
  const done = $derived(shown.filter((t) => t.done_at).sort((a, b) => b.done_at!.localeCompare(a.done_at!)));
  const groups = $derived(GROUPS.map((name) => ({ name, tasks: open.filter((t) => groupOf(t.due_date, plan.today) === name) })).filter((g) => g.tasks.length));
  const live = $derived(plan.projects.filter((p) => !p.archived_at));
  const old = $derived(plan.projects.filter((p) => p.archived_at));

  // Fills the form when a task is opened, not when the list is read again.
  const ready = $derived(plan.data !== null);
  const there = $derived(editing !== null && !!plan.data?.tasks.some((t) => t.id === editing));
  $effect(() => {
    const id = editing;
    if (id === null || !ready) return;
    if (there) untrack(() => fill(plan.data!.tasks.find((t) => t.id === id)!));
    // Done long ago: only a longer list has it.
    else untrack(() => void plan.load('2000-01-01').then(() => { if (editing === id && !there) close(); }));
  });

  async function add(e: SubmitEvent) {
    e.preventDefault();
    if (!quick.trim() || busy) return;
    busy = true;
    const text = quick;
    const made = await plan.change<Task>('POST', 'quick', { kind: 'task', text, project_id: filter || null });
    busy = false;
    if (!made) return;
    if (quick === text) quick = '';
    part = 'open';
    last = null;
  }
  function fill(t: Task) {
    part = t.done_at ? 'done' : 'open';
    form = { title: t.title, date: t.due_date ?? '', time: t.due_time ?? '', project: t.project_id === null ? '' : String(t.project_id) };
  }
  async function save(e: SubmitEvent, t: Task) {
    e.preventDefault();
    busy = true;
    const saved = await plan.change('PUT', `tasks/${t.id}`, { title: form.title, due_date: form.date || null, due_time: form.date && form.time ? form.time : null, project_id: form.project ? +form.project : null });
    busy = false;
    if (saved && editing === t.id) close();
  }
  async function tick(t: Task, yes: boolean) {
    if (!(await plan.change('PUT', `tasks/${t.id}`, { done: yes }))) return;
    last = yes ? t : null;
    if (editing === t.id) close();
  }

  async function addProject(e: SubmitEvent) {
    e.preventDefault();
    const name = newProject;
    if (name.trim() && (await plan.change('POST', 'projects', { name })) && newProject === name) newProject = '';
  }
  function editProject(p: Project) {
    openProject = openProject === p.id ? null : p.id;
    pform = { name: p.name, description: p.description, due: p.due_date ?? '' };
  }
  async function saveProject(e: SubmitEvent, p: Project) {
    e.preventDefault();
    if (await plan.change('PUT', `projects/${p.id}`, { name: pform.name, description: pform.description, due_date: pform.due || null }) && openProject === p.id) openProject = null;
  }
  async function removeProject(p: Project) {
    if ((await plan.change('DELETE', `projects/${p.id}`)) && filter === p.id) show(null, null);
  }
  function pick(id: string) {
    show(id ? +id : null, null);
    if (part === 'projects') part = 'open';
  }
</script>

<Work title="Tasks" problem={plan.problem} onretry={() => plan.retry()}>
  {#snippet tools()}
    <button class="link" aria-pressed={part === 'open'} onclick={() => { part = 'open'; close(); }}>To do</button>
    <button class="link" aria-pressed={part === 'done'} onclick={() => { part = 'done'; close(); }}>Done</button>
    <button class="link" aria-pressed={part === 'projects'} onclick={() => { part = 'projects'; close(); }}>Projects</button>
  {/snippet}

  <div class="tasks">
    {#if part === 'projects'}
      <form class="quick" onsubmit={addProject}><input class="in" bind:value={newProject} maxlength="80" placeholder="Name of a new project" aria-label="New project" autocomplete="off"><button class="b" disabled={!newProject.trim()}>Add</button></form>
      {#each [{ name: '', all: live }, { name: 'Archived', all: old }] as g (g.name)}
        {#if g.all.length}
          {#if g.name}<h2>{g.name}</h2>{/if}
          <ul>
            {#each g.all as p (p.id)}
              <li>
                {#if openProject === p.id}
                  <form class="edit" {@attach reveal} onsubmit={(e) => saveProject(e, p)}>
                    <div class="pair"><label>Name<input class="in" bind:value={pform.name} required maxlength="80"></label><label>Due<input class="in" type="date" bind:value={pform.due}></label></div>
                    <label>What it is about<textarea class="in" rows="3" bind:value={pform.description} maxlength="5000"></textarea></label>
                    <div class="row">
                      <button class="b main">Save</button><button type="button" class="link" onclick={() => { openProject = null; }}>Cancel</button>
                      <button type="button" class="link" onclick={() => plan.change('PUT', `projects/${p.id}`, { archived: !p.archived_at })}>{p.archived_at ? 'Bring back' : 'Archive'}</button>
                      <Sure what={p.name} ask="Delete it? Its tasks and notes stay." onyes={() => removeProject(p)} />
                    </div>
                  </form>
                {:else}
                  <div class="line project">
                    <button class="name" onclick={() => pick(String(p.id))}><b><i style:--c={lookOf('projects').css}></i>{p.name}</b><small>{p.open_tasks} to do, {p.notes} {p.notes === 1 ? 'note' : 'notes'}{p.due_date ? `, due ${say(p.due_date, plan.today)}` : ''}</small></button>
                    <button class="link" aria-label={`Change ${p.name}`} onclick={() => editProject(p)}>Change</button>
                  </div>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      {/each}
      {#if !plan.data && !plan.problem}<p class="quiet wait">Loading</p>{/if}
      {#if plan.data && !plan.projects.length}<p class="quiet">A project keeps its tasks and notes together. You can also write “for project ReelVault” in a task.</p>{/if}
    {:else}
      <div class="top">
        <form class="quick" onsubmit={add}><input class="in" bind:value={quick} maxlength="300" placeholder="Call mum tomorrow at 5pm" aria-label="New task" autocomplete="off"><button class="b" disabled={busy || !quick.trim()}>Add</button></form>
        {#if plan.projects.length}
          <select class="in" aria-label="Project" value={filter === null ? '' : String(filter)} onchange={(e) => pick(e.currentTarget.value)}>
            <option value="">All projects</option><option value="0">Without a project</option>{#each plan.projects.filter((p) => !p.archived_at || p.id === filter) as p (p.id)}<option value={String(p.id)}>{p.name}</option>{/each}
          </select>
        {/if}
      </div>
      {#if last}<p class="quiet" role="status">Done: {last.title} <button class="link" onclick={() => last && tick(last, false)}>Undo</button></p>{/if}
      {#each part === 'open' ? groups : [{ name: '', tasks: done }] as g (g.name)}
        {#if g.name}<h2 class={{ late: g.name === 'Late' }}>{g.name}</h2>{/if}
        <ul>
          {#each g.tasks as t (t.id)}
            <li>
              {#if editing === t.id}
                <form class="edit" {@attach reveal} onsubmit={(e) => save(e, t)}>
                  <label>Task<input class="in" bind:value={form.title} required maxlength="200"></label>
                  <div class="pair three">
                    <label>Day<input class="in" type="date" bind:value={form.date}></label><label>Time<input class="in" type="time" bind:value={form.time} disabled={!form.date}></label>
                    <label>Project<select class="in" bind:value={form.project}><option value="">None</option>{#each plan.projects.filter((p) => !p.archived_at || p.id === t.project_id) as p (p.id)}<option value={String(p.id)}>{p.name}</option>{/each}</select></label>
                  </div>
                  <div class="row"><button class="b main" disabled={busy}>Save</button><button type="button" class="link" onclick={close}>Cancel</button><Sure what={t.title} onyes={async () => { if ((await plan.change('DELETE', `tasks/${t.id}`)) && editing === t.id) close(); }} /></div>
                </form>
              {:else}
                <div class={['line', { done: t.done_at }]}>
                  <button class="tick" role="checkbox" aria-checked={!!t.done_at} aria-label={t.title} onclick={() => tick(t, !t.done_at)}><span>{#if t.done_at}<Icon name="done" />{/if}</span></button>
                  <button class="name" onclick={() => show(filter, t.id)}><b><span class="sr">Change </span>{t.title}</b>{#if (t.due_date && !['Today', 'Tomorrow'].includes(g.name)) || t.due_time || (t.project_id && filter === null) || (t.remind_at && !t.done_at)}<small>{[t.due_date && !['Today', 'Tomorrow'].includes(g.name) ? say(t.due_date, plan.today) : '', t.due_time, filter === null ? plan.project(t.project_id)?.name : '', t.remind_at && !t.done_at ? `reminder ${say(t.remind_at.slice(0, 10), plan.today).toLowerCase()}, ${t.remind_at.slice(11, 16)}` : ''].filter(Boolean).join(', ')}</small>{/if}</button>
                </div>
              {/if}
            </li>
          {/each}
        </ul>
      {/each}
      {#if !plan.data && !plan.problem}<p class="quiet wait">Loading</p>{/if}
      {#if plan.data && part === 'open' && !open.length}<p class="quiet">{done.length ? 'All done.' : filter === null ? 'Nothing to do yet. Write a task above; ORBIT understands the date and time in it.' : filter ? 'No tasks in this project yet.' : 'Every task has a project.'}</p>{/if}
      {#if plan.data && part === 'done' && !done.length}<p class="quiet">Tasks you tick off stay here for 30 days.</p>{/if}
    {/if}
  </div>
</Work>

<style>
  .link { min-height: 44px; }
  .link[aria-pressed='true'] { text-decoration: underline; text-underline-offset: 8px; text-decoration-thickness: 1.5px; }
  .tasks { display: flex; flex-direction: column; }
  .top { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; }
  .top select { width: 190px; }
  h2 { font-size: 14px; font-weight: 500; color: var(--mute); margin: 26px 0 6px; }
  h2.late { color: var(--bad); }
  ul { list-style: none; margin: 0; padding: 0; }
  .top + ul, .quick + ul, .quiet + ul { margin-top: 18px; }
  .tasks > .quiet { margin-top: 16px; max-width: 60ch; }
  .tasks > .quiet .link { margin-left: 10px; text-decoration: underline; text-underline-offset: 4px; }
  li { border-top: 1px solid var(--line); }
  li:last-child { border-bottom: 1px solid var(--line); }
  .line { display: flex; align-items: center; gap: 4px; min-height: 52px; }
  .tick { flex: none; width: 44px; height: 48px; margin-left: -12px; display: grid; place-items: center; }
  .tick span { width: 20px; height: 20px; border: 1.5px solid var(--edge); border-radius: 50%; display: grid; place-items: center; transition: border-color .15s; }
  .tick:hover span { border-color: #fff; }
  .tick[aria-checked='true'] span { background: var(--ink); border-color: var(--ink); color: #000; }
  .tick :global(svg) { width: 14px; height: 14px; stroke-width: 2.4; }
  .name { flex: 1; text-align: left; padding: 9px 0; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 0 20px; min-height: 48px; align-content: center; }
  .name b { font-weight: 500; overflow-wrap: anywhere; }
  @media (hover: hover) { .name:hover b { text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1px; } }
  .name small { color: var(--mute); font-size: 14px; }
  .done b { color: var(--mute); text-decoration: line-through; }
  .project { gap: 20px; }
  i { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: var(--c); margin-right: 12px; vertical-align: 1px; }
  .edit { padding: 16px 0 8px; }
  @media (max-width: 760px) {
    .top { grid-template-columns: minmax(0, 1fr); }
    .top select { width: 100%; }
    .name small { width: 100%; }
  }
</style>
