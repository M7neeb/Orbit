<script lang="ts">
  import { api } from '../lib/api';
  import { at, say } from '../lib/dates';
  import { dayOf } from '../lib/day';
  import { plan, type Task } from '../lib/plan.svelte';
  import { view } from '../lib/view.svelte';
  import { sky } from '../lib/weather.svelte';
  import Icon from './Icon.svelte';

  // More would turn the start into a list. The rest is one tap away.
  const MOST = 4;
  const clock = () => new Date().toTimeString().slice(0, 5);
  let now = $state(clock());
  let mails = $state(0);
  let last = $state<Task | null>(null);
  let gone = 0;

  const day = $derived(dayOf(plan.data?.events ?? [], plan.data?.tasks ?? [], plan.today, now));
  const events = $derived(day.events.slice(0, MOST));
  const tasks = $derived([...day.late, ...day.due].slice(0, MOST));
  const more = $derived(day.events.length - events.length), left = $derived(day.late.length + day.due.length - tasks.length);
  const free = $derived(!day.events.length && !day.late.length && !day.due.length);

  $effect(() => {
    const look = () => {
      if (document.hidden) return;
      now = clock();
      api<{ new: number }>('/api/mail/new').then((m) => { mails = m.new; }, () => { /* the mail screen says what is wrong */ });
    };
    look();
    const timer = setInterval(look, 60_000);
    document.addEventListener('visibilitychange', look);
    return () => { clearInterval(timer); clearTimeout(gone); document.removeEventListener('visibilitychange', look); };
  });

  async function tick(t: Task, done: boolean) {
    if (!(await plan.change('PUT', `tasks/${t.id}`, { done }))) return;
    clearTimeout(gone);
    last = done ? t : null;
    if (done) gone = window.setTimeout(() => { last = null; }, 12_000);
  }
</script>

{#if plan.data}
  <section class="today" aria-label="Your day">
    <h2>{at(plan.today).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })}</h2>
    {#if sky.data}<button class="line small" onclick={() => view.go('web')}>{Math.round(sky.data.now.temp)} °C, {sky.data.now.text.toLowerCase()}</button>{/if}
    <ul>
      {#each events as e (e.id)}
        <li><button class="line" onclick={() => view.go('calendar', e.date)}><time>{e.time ?? 'All day'}</time><span><b>{e.title}</b>{#if e.place || e.info}<small>{e.place || e.info}</small>{/if}</span></button></li>
      {/each}
      {#if more > 0}<li><button class="line small" onclick={() => view.go('calendar', plan.today)}>{more} more today</button></li>{/if}
      {#each tasks as t (t.id)}
        <li class="task">
          <button class="tick" role="checkbox" aria-checked="false" aria-label={t.title} onclick={() => tick(t, true)}><i><Icon name="done" /></i></button>
          <button class="line" onclick={() => view.go('tasks', String(t.id))}><b>{t.title}</b>{#if t.due_date !== plan.today}<small class="late">{say(t.due_date!, plan.today)}</small>{:else if t.due_time}<small>{t.due_time}</small>{/if}</button>
        </li>
      {/each}
      {#if left > 0}<li><button class="line small" onclick={() => view.go('tasks')}>{left} more {left === 1 ? 'task' : 'tasks'}</button></li>{/if}
      {#if free}<li><p class="quiet">Nothing left for today.</p></li>{/if}
      {#if free && day.next}{const e = $derived(day.next)}<li><button class="line" onclick={() => view.go('calendar', e.date)}><span><b>{e.title}</b><small>{[say(e.date, plan.today), e.time].filter(Boolean).join(', ')}</small></span></button></li>{/if}
      {#if mails}<li><button class="line small" onclick={() => view.go('mail')}>{mails} new {mails === 1 ? 'mail' : 'mails'}</button></li>{/if}
    </ul>
    {#if last}<p class="quiet" role="status">Done: {last.title} <button class="link" onclick={() => last && tick(last, false)}>Undo</button></p>{/if}
    {#if plan.problem}<p class="bad" role="alert">{plan.problem}</p>{/if}
  </section>
{/if}

<style>
  .today { position: fixed; z-index: 2; right: 28px; top: calc(84px + var(--safe-top)); width: 264px; max-height: calc(100dvh - 250px); overflow-y: auto; overscroll-behavior: contain; scrollbar-width: none; display: grid; gap: 4px; align-content: start; }
  h2 { font-size: 16px; font-weight: 500; }
  ul { list-style: none; margin: 6px 0 0; padding: 0; }
  li + li { border-top: 1px solid var(--line); }
  .line { display: flex; gap: 12px; width: 100%; min-height: 44px; padding: 10px 0; text-align: left; align-items: baseline; }
  .line.small { color: var(--mute); font-size: 14px; }
  h2 + .small { min-height: 28px; padding: 2px 0; }
  .line span { flex: 1; }
  .line b { font-weight: 500; overflow-wrap: anywhere; }
  .task .line { justify-content: space-between; }
  .task .line small { flex: none; }
  small { display: block; color: var(--mute); font-size: 14px; overflow-wrap: anywhere; }
  small.late { color: var(--bad); }
  time { flex: none; width: 48px; color: var(--soft); }
  li .quiet { padding: 10px 0; }
  .task { display: flex; }
  .tick { flex: none; width: 44px; margin-left: -12px; display: grid; place-items: center; }
  .tick i { width: 20px; height: 20px; border: 1.5px solid var(--edge); border-radius: 50%; display: grid; place-items: center; }
  .tick :global(svg) { width: 13px; height: 13px; stroke-width: 2.4; opacity: 0; }
  @media (hover: hover) {
    .line:hover b { text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1px; }
    .line.small:hover { color: var(--ink); }
    .tick:hover i { border-color: #fff; }
    .tick:hover :global(svg) { opacity: 1; }
  }
  .link { text-decoration: underline; text-underline-offset: 4px; margin-left: 8px; }
  @media (max-width: 1180px) { .today { top: calc(190px + var(--safe-top)); right: 20px; max-height: calc(100dvh - 238px - var(--ask)); background: rgba(0, 0, 0, .6); } }
  @media (max-width: 760px) {
    .today { left: 16px; right: 16px; width: auto; top: calc(46vh + 122px); bottom: calc(var(--bar) + var(--safe-bottom) + 22px + var(--ask)); max-height: none; background: none; }
    h2 { font-size: 15px; }
    ul { margin-top: 0; }
    :global(.typing) .today { display: none; }
  }
</style>
