<script lang="ts">
  import { flushSync, untrack } from 'svelte';
  import { lookOf } from '../lib/brain/looks';
  import { add, addMonths, at, inMonth, long, say, week, weeks } from '../lib/dates';
  import { plan, type Appointment } from '../lib/plan.svelte';
  import { reveal } from '../lib/reveal';
  import { view } from '../lib/view.svelte';
  import Icon from '../parts/Icon.svelte';
  import Sure from '../parts/Sure.svelte';
  import Week from '../parts/Week.svelte';
  import Work from '../parts/Work.svelte';

  const LEADS: [number, string][] = [[0, 'When it starts'], [10, '10 minutes before'], [30, '30 minutes before'], [60, '1 hour before'], [120, '2 hours before'], [1440, '1 day before']];
  const own = lookOf('plans').css;
  const isDay = (x: string | null): x is string => !!x && /^\d{4}-\d{2}-\d{2}$/.test(x) && !Number.isNaN(at(x).getTime());

  function byDay<T>(items: T[], day: (item: T) => string): Map<string, T[]> {
    const out = new Map<string, T[]>();
    for (const item of items) out.set(day(item), [...(out.get(day(item)) ?? []), item]);
    return out;
  }

  let quick = $state('');
  let busy = $state(false);
  let note = $state('');
  let editing = $state<number | null>(null);
  const where = (place: string) => `https://www.openstreetmap.org/search?query=${encodeURIComponent(place.trim())}`;
  let form = $state({ title: '', date: '', time: '', place: '', lead: '' });
  let grid = $state<HTMLElement>();
  let field = $state<HTMLInputElement>();
  let mode = $state<'month' | 'week'>('month');
  try { if (localStorage.getItem('orbit.calendar') === 'week') mode = 'week'; } catch { /* then it starts with the month */ }
  function look(to: 'month' | 'week') {
    mode = to;
    try { localStorage.setItem('orbit.calendar', to); } catch { /* only for now, then */ }
  }

  const day = $derived(isDay(view.item) ? view.item : plan.today);
  const month = $derived(day.slice(0, 7));
  const rows = $derived(weeks(month));
  const seven = $derived(week(day));
  const title = $derived.by(() => {
    if (mode === 'month') return at(month + '-01').toLocaleDateString('en-GB', { month: 'long', year: 'numeric' });
    const [a, b] = [seven[0], seven[6]], name = (d: string) => at(d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
    return `${a.slice(0, 7) === b.slice(0, 7) ? +a.slice(8) : name(a)} to ${name(b)} ${b.slice(0, 4) === plan.today.slice(0, 4) ? '' : b.slice(0, 4)}`.trim();
  });
  const step = (n: number) => go(mode === 'week' ? add(day, n * 7) : inMonth(day, addMonths(month, n)));
  /** A tap on an empty hour: the time is there already, only the name is missing. */
  const nameless = $derived(/^(at \d\d:\d\d)?$/.test(quick.trim()));
  function free(d: string, time: string) {
    go(d);
    quick = ` at ${time}`;
    // At once, or the first letters are lost on a slow PC and a phone does not open its keyboard.
    flushSync();
    field?.focus();
    field?.setSelectionRange(0, 0);
  }
  /** In a narrow window the day stands below the week. */
  function pick(d: string) {
    go(d);
    if (matchMedia('(max-width: 1180px)').matches) field?.scrollIntoView({ block: 'center' });
  }
  function open(e: Appointment) {
    go(e.date);
    if (e.editable) edit(e);
  }
  const by = $derived(byDay(plan.data?.events ?? [], (e) => e.date));
  const due = $derived(byDay((plan.data?.tasks ?? []).filter((t) => t.due_date && !t.done_at), (t) => t.due_date!));
  const events = $derived(by.get(day) ?? []);
  const tasks = $derived(due.get(day) ?? []);
  // A timetable would fill the short list with lessons.
  let all = $state(false);
  const ahead = $derived((plan.data?.events ?? []).filter((e) => e.date > day && e.date >= plan.today && e.status !== 'cancelled'));
  const next = $derived(all ? ahead.slice(0, 40) : ahead.filter((e) => e.calendar !== 'untis').slice(0, 5));

  // Months before the last 30 days are only fetched when he goes there.
  $effect(() => { const first = rows[0][0]; untrack(() => plan.reach(first)); });
  // A dot in the brain knows its appointment, not the day.
  $effect(() => {
    const id = view.item?.match(/^e(\d+)$/)?.[1];
    if (!id || !plan.data) return;
    const found = plan.data.events.find((e) => e.id === +id);
    if (found) view.go('calendar', found.date, true);
    else void plan.load('2000-01-01').then(() => { if (view.item === `e${id}` && !plan.data?.events.some((e) => e.id === +id)) view.go('calendar', null, true); });
  });

  const go = (to: string) => { editing = null; note = ''; view.go('calendar', to, true); };
  function key(e: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
    const to = step ? add(day, step) : e.key === 'PageUp' ? inMonth(day, addMonths(month, -1)) : e.key === 'PageDown' ? inMonth(day, addMonths(month, 1)) : '';
    if (!to) return;
    e.preventDefault();
    go(to);
    flushSync();
    grid?.querySelector<HTMLElement>('[tabindex="0"]')?.focus();
  }
  const count = (n: number, one: string) => (n ? `, ${n} ${one}${n === 1 ? '' : 's'}` : '');

  async function save(e: SubmitEvent) {
    e.preventDefault();
    if (nameless || busy) return;
    busy = true;
    const text = quick, from = view.item;
    const made = await plan.change<Appointment & { note?: string }>('POST', 'quick', { kind: 'event', text, default_date: day });
    busy = false;
    if (!made) return;
    if (quick === text) quick = '';
    // iCloud can take a while; he may be somewhere else by now.
    if (view.screen !== 'calendar' || view.item !== from) return;
    go(made.date);
    if (made.note) note = 'Saved in ORBIT only. iCloud does not answer right now.';
  }
  function edit(e: Appointment) {
    editing = editing === e.id ? null : e.id;
    form = { title: e.title, date: e.date, time: e.time ?? '', place: e.place, lead: e.remind_before === null ? '' : String(e.remind_before) };
  }
  async function change(event: SubmitEvent, e: Appointment) {
    event.preventDefault();
    busy = true;
    const to = form.date;
    const done = await plan.change('PUT', `events/${e.id}`, { title: form.title, date: form.date, time: form.time || null, place: form.place, ...(!e.calendar && { remind_before: form.lead === '' ? null : +form.lead }) });
    busy = false;
    if (done && editing === e.id && view.screen === 'calendar') go(to);
  }
  async function remove(e: Appointment) {
    if (await plan.change('DELETE', `events/${e.id}?sure=true`) && editing === e.id) editing = null;
  }
</script>

<Work title="Calendar" problem={plan.problem} onretry={() => plan.retry()}>
  {#snippet tools()}
    <button class="link" aria-pressed={mode === 'month'} onclick={() => look('month')}>Month</button>
    <button class="link" aria-pressed={mode === 'week'} onclick={() => look('week')}>Week</button>
    <span class="turn"><button class="icon" aria-label={mode === 'week' ? 'Week before' : 'Month before'} onclick={() => step(-1)}><Icon name="left" /></button>
    <h2 aria-live="polite">{title}</h2>
    <button class="icon" aria-label={mode === 'week' ? 'Week after' : 'Month after'} onclick={() => step(1)}><Icon name="right" /></button></span>
    <button class="link" disabled={day === plan.today} onclick={() => go(plan.today)}>Today</button>
  {/snippet}

  <div class="two">
    {#if mode === 'week'}<div class="hold"><Week days={seven} {by} {due} {day} today={plan.today} onpick={pick} onopen={open} onfree={free} ontask={(t) => view.go('tasks', String(t.id))} /></div>{:else}
    <!-- svelte-ignore a11y_interactive_supports_focus (the day inside has the focus) -->
    <div class="month" role="grid" aria-label="Days" bind:this={grid} onkeydown={key}>
      <div class="week names" role="row">{#each rows[0] as d (d)}<span role="columnheader" aria-label={at(d).toLocaleDateString('en-GB', { weekday: 'long' })}>{at(d).toLocaleDateString('en-GB', { weekday: 'short' })}</span>{/each}</div>
      {#each rows as week (week[0])}
        <div class="week" role="row">
          {#each week as d (d)}
            {const all = $derived(by.get(d) ?? [])}
            {const todo = $derived(due.get(d)?.length ?? 0)}
            <button role="gridcell" class={{ out: d.slice(0, 7) !== month, today: d === plan.today }} aria-selected={d === day} aria-current={d === plan.today ? 'date' : undefined} tabindex={d === day ? 0 : -1}
              aria-label={long(d) + count(all.length, 'appointment') + count(todo, 'task')} onclick={() => go(d)}>
              <b>{+d.slice(8)}</b>
              <span class="dots">{#each all.slice(0, todo ? 3 : 4) as e (e.id)}<i style:--c={e.color ?? own}></i>{/each}{#if todo}<i class="todo"></i>{/if}</span>
              <span class="names">{#each all.slice(0, 2) as e (e.id)}<em class={{ off: e.status === 'cancelled' }} style:--c={e.color ?? own}>{#if e.time}<u>{e.time}</u> {/if}{e.title}</em>{/each}{#if all.length > 2}<small>{all.length - 2} more</small>{/if}</span>
            </button>
          {/each}
        </div>
      {/each}
    </div>
    {/if}

    <div class="day">
      <h2>{long(day)}</h2>
      <form class="quick" onsubmit={save}><input class="in" bind:this={field} bind:value={quick} maxlength="300" placeholder="Dentist at 9:30" aria-label="New appointment" autocomplete="off"><button class="b" disabled={busy || nameless}>Add</button></form>
      {#if note}<p class="quiet" role="status">{note}</p>{/if}
      {#if events.length}
        <ul>
          {#each events as e (e.id)}
            <li class={{ off: e.status === 'cancelled' }}>
              {#if editing === e.id}
                <form class="edit" {@attach reveal} onsubmit={(ev) => change(ev, e)}>
                  <label>Title<input class="in" bind:value={form.title} required maxlength="200"></label>
                  <div class="pair"><label>Day<input class="in" type="date" bind:value={form.date} required></label><label>Time<input class="in" type="time" bind:value={form.time}></label></div>
                  <label>Place<input class="in" bind:value={form.place} maxlength="80"></label>
                  {#if !e.calendar}
                    <label>Reminder<select class="in" bind:value={form.lead}><option value="">As in the settings</option>{#each LEADS as [m, text] (m)}<option value={String(m)}>{text}</option>{/each}{#if e.remind_before !== null && !LEADS.some(([m]) => m === e.remind_before)}<option value={String(e.remind_before)}>{e.remind_before} minutes before</option>{/if}</select></label>
                  {/if}
                  {#if form.place.trim()}<a class="link map" href={where(form.place)} target="_blank" rel="noopener noreferrer">Show the place on a map</a>{/if}
                  <div class="row"><button class="b main" disabled={busy}>Save</button><button type="button" class="link" onclick={() => { editing = null; }}>Cancel</button><Sure what={e.title} ask={e.calendar ? 'Delete it on your other devices too?' : undefined} onyes={() => remove(e)} /></div>
                </form>
              {:else}
                {#snippet line()}
                  <time>{e.time ?? 'All day'}{#if e.end_time}<br>{e.end_time}{/if}</time>
                  <span><b>{#if e.editable}<span class="sr">Change </span>{/if}{e.title}</b>{#if e.status === 'cancelled'}<small>Cancelled</small>{:else if e.info}<small>{e.info}</small>{/if}{#if e.place}<small>{e.place}</small>{/if}{#if e.calendar_name}<small><i style:--c={e.color}></i>{e.calendar_name}</small>{/if}</span>
                {/snippet}
                {#if e.editable}<button class="entry" onclick={() => edit(e)}>{@render line()}</button>
                {:else}<div class="entry" title={`Change it in ${e.calendar_name ?? 'its own calendar'}`}>{@render line()}</div>{#if e.place && e.calendar !== 'untis'}<a class="link map" href={where(e.place)} target="_blank" rel="noopener noreferrer">Show the place on a map</a>{/if}{/if}
              {/if}
            </li>
          {/each}
        </ul>
      {:else if plan.data}<p class="quiet">No appointments.</p>{:else if !plan.problem}<p class="quiet wait">Loading</p>{/if}
      {#if tasks.length}
        <h3>Due</h3>
        <ul>{#each tasks as t (t.id)}<li><button class="entry" onclick={() => view.go('tasks', String(t.id))}><time>{t.due_time ?? ''}</time><span><b>{t.title}</b></span></button></li>{/each}</ul>
      {/if}
      {#if ahead.length}
        <h3>Coming up</h3>
        <ul>{#each next as e (e.id)}<li><button class="entry" onclick={() => go(e.date)}><time>{e.time ?? 'All day'}</time><span><b>{e.title}</b><small>{[say(e.date, plan.today), e.place].filter(Boolean).join(', ')}</small></span></button></li>{/each}</ul>
        {#if all || ahead.length > next.length}<button class="link" onclick={() => { all = !all; }}>{all ? 'Show less' : 'Show more'}</button>{/if}
      {/if}
    </div>
  </div>
</Work>

<style>
  .map { display: inline-flex; align-items: center; min-height: 44px; font-size: 14px; }
  .link { min-height: 44px; }
  .link[aria-pressed='true'] { text-decoration: underline; text-underline-offset: 8px; text-decoration-thickness: 1.5px; }
  .turn { display: flex; align-items: center; }
  u { text-decoration: none; color: var(--mute); }
  .icon { width: 44px; height: 44px; display: grid; place-items: center; color: var(--mute); }
  .icon:hover { color: var(--ink); }
  h2 { font-size: 16px; font-weight: 500; }
  :global(.work header) h2 { min-width: 9.2em; text-align: center; }
  h3 { font-size: 14px; font-weight: 500; color: var(--mute); margin: 26px 0 4px; }
  .two { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 36px; align-items: start; }
  .month { container-type: inline-size; }
  .week { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); border-top: 1px solid var(--line); }
  .week.names { border: 0; color: var(--mute); font-size: 14px; }
  .week.names span { padding: 0 0 8px 10px; }
  .week button { min-height: 78px; padding: 8px 6px 6px 8px; display: flex; flex-direction: column; align-items: flex-start; gap: 6px; text-align: left; overflow: hidden; }
  .week button > b { display: grid; place-items: center; width: 28px; height: 28px; margin-left: -4px; font-weight: 500; border-radius: 50%; }
  .week button:hover > b { background: var(--line); }
  .week .out { color: var(--edge); }
  .week .today > b { text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1.5px; font-weight: 700; }
  .week [aria-selected='true'] > b, .week button[aria-selected='true']:hover > b { background: #fff; color: #000; text-decoration: none; }
  .week .out > b { color: #7d8791; }
  .week [aria-selected='true']:focus-visible { outline-offset: -2px; }
  .dots { display: flex; gap: 5px; padding-left: 2px; }
  i { display: inline-block; flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--c); }
  i.todo { background: none; border: 1.5px solid var(--soft); }
  .week button .names { display: none; }
  .week:last-child { border-bottom: 1px solid var(--line); }
  /* The weeks share the height of the window. */
  @media (min-width: 1181px) {
    .two { min-height: 100%; align-items: stretch; }
    .month { position: sticky; top: 0; display: flex; flex-direction: column; height: calc(100dvh - 118px); min-height: 460px; }
    .week:not(.names) { flex: 1; min-height: 0; }
    .hold { position: sticky; top: 0; display: grid; height: calc(100dvh - 118px); min-height: 460px; }
    .day { align-content: start; }
  }
  @container (min-width: 500px) {
    .week button { min-height: 78px; }
    .week button .names { display: grid; gap: 2px; width: 100%; font-size: 13px; line-height: 1.35; }
    .dots i:not(.todo) { display: none; }
    .dots { position: absolute; }
    .week button { position: relative; }
    .dots { left: 36px; top: 19px; }
  }
  em { font-style: normal; color: var(--soft); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  @media (min-width: 1181px) and (min-height: 760px) {
    .week button em { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; white-space: normal; overflow-wrap: anywhere; }
  }
  em::before { content: ''; display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: var(--c); margin-right: 6px; vertical-align: 1px; }
  em.off, .off b { text-decoration: line-through; color: var(--mute); }
  .week small { color: var(--mute); font-size: 13px; }
  .day { display: grid; gap: 14px; }
  .day h3 { margin: 12px 0 -10px; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { border-top: 1px solid var(--line); }
  li:last-child { border-bottom: 1px solid var(--line); }
  .entry { display: grid; grid-template-columns: 52px minmax(0, 1fr); gap: 10px; width: 100%; padding: 11px 0; text-align: left; min-height: 46px; }
  @media (hover: hover) { button.entry:hover b { text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1px; } }
  .entry b { display: block; font-weight: 500; overflow-wrap: anywhere; }
  .entry small { display: flex; align-items: center; gap: 8px; color: var(--mute); font-size: 14px; overflow-wrap: anywhere; }
  time { color: var(--soft); }
  .edit { padding: 14px 0 6px; }
  @media (min-width: 761px) and (max-width: 1180px) { .hold { display: grid; height: 62dvh; } }
  @media (max-width: 1180px) { .two { grid-template-columns: minmax(0, 1fr); gap: 24px; } .week button { min-height: 60px; gap: 2px; } }
  @media (max-width: 760px) {
    .week button { min-height: 50px; padding: 3px 0; align-items: center; }
    .week button > b { margin: 0; }
    .week.names span { padding: 0 0 4px; text-align: center; }
    .dots { padding: 0; gap: 3px; }
    .dots i { width: 6px; height: 6px; }
    :global(.work header) h2 { min-width: 8.6em; }
    /* Month and week stand next to the title, the days and the way back to today below it. */
    :global(.work[aria-label='Calendar'] header > div) { display: contents; }
    :global(.work[aria-label='Calendar'] header > h1) { flex: 1; }
    .turn { margin-left: -12px; }
    .turn + .link { margin-left: auto; }
  }
</style>
