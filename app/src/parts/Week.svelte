<script lang="ts">
  import { untrack } from 'svelte';
  import { lookOf } from '../lib/brain/scene';
  import { at, long, say } from '../lib/dates';
  import { hours, minutes, side } from '../lib/day';
  import type { Appointment, Task } from '../lib/plan.svelte';
  let { days, by, due, day, today, onpick, onopen, onfree, ontask }: {
    days: string[]; by: Map<string, Appointment[]>; due: Map<string, Task[]>; day: string; today: string;
    onpick: (day: string) => void; onopen: (e: Appointment) => void; onfree: (day: string, time: string) => void; ontask: (t: Task) => void;
  } = $props();

  const own = lookOf('plans').css;
  let wide = $state(0), high = $state(0);
  let now = $state(minutes(new Date().toTimeString()));
  $effect(() => {
    const timer = setInterval(() => { now = minutes(new Date().toTimeString()); }, 60_000);
    return () => clearInterval(timer);
  });

  const list = $derived(days.map((d) => {
    const all = by.get(d) ?? [];
    return { d, spots: side(all), whole: all.filter((e) => e.time === null), todo: due.get(d) ?? [] };
  }));
  const range = $derived(hours(list.flatMap((x) => x.spots)));
  const span = $derived((range[1] - range[0]) * 60);
  // A tall window shows the whole day, a low one scrolls.
  const hour = $derived(Math.max(40, Math.floor(high / (range[1] - range[0]))));
  const strip = $derived(list.some((x) => x.whole.length || x.todo.length));
  const pos = (m: number) => ((m - range[0] * 60) / span) * 100;
  const clock = (m: number) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;

  function free(e: MouseEvent & { currentTarget: HTMLElement }, d: string) {
    if (e.target !== e.currentTarget) return;
    const m = range[0] * 60 + (e.offsetY / e.currentTarget.clientHeight) * span;
    onfree(d, clock(Math.min(1410, Math.floor(m / 30) * 30)));
  }
</script>

{#snippet task(t: Task)}<button class="todo" onclick={() => ontask(t)}><i></i>{t.due_time ? t.due_time + ' ' : ''}{t.title}</button>{/snippet}

<div class="week" bind:clientWidth={wide}>
  {#if wide && wide < 480}
    {#each list as x (x.d)}
      <section class="agenda" aria-label={long(x.d)} {@attach (box) => untrack(() => { if (x.d === day && x.d !== days[0]) box.scrollIntoView({ block: 'start' }); })}>
        <button class="head" aria-pressed={x.d === day} onclick={() => onpick(x.d)}><b class={{ today: x.d === today }}>{x.d === today || say(x.d, today) === 'Tomorrow' ? say(x.d, today) : long(x.d)}</b>{#if !x.whole.length && !x.spots.length && !x.todo.length}<span class="quiet">Free</span>{/if}</button>
        {#each [...x.whole, ...x.spots.map((s) => s.event)] as e (e.id)}
          <button class={['entry', { off: e.status === 'cancelled' }]} onclick={() => onopen(e)}><time>{e.time ?? 'All day'}</time><span><i style:--c={e.color ?? own}></i>{e.title}{#if e.place}<small>{e.place}</small>{/if}</span></button>
        {/each}
        {#each x.todo as t (t.id)}{@render task(t)}{/each}
      </section>
    {/each}
  {:else if wide}
    <div class="cols heads"><span></span>{#each days as d (d)}<button aria-pressed={d === day} aria-label={long(d)} onclick={() => onpick(d)}><span>{at(d).toLocaleDateString('en-GB', { weekday: 'short' })}</span><b class={{ today: d === today }}>{+d.slice(8)}</b></button>{/each}</div>
    {#if strip}
      <div class="cols strip"><span></span>{#each list as x (x.d)}<div>{#each x.whole as e (e.id)}<button class={['whole', { off: e.status === 'cancelled' }]} style:--c={e.color ?? own} title={e.title} onclick={() => onopen(e)}>{e.title}</button>{/each}{#each x.todo as t (t.id)}{@render task(t)}{/each}</div>{/each}</div>
    {/if}
    <div class="scroll" bind:clientHeight={high}>
      <div class="cols time" style:height="{(span / 60) * hour}px">
        <div class="hours">{#each { length: range[1] - range[0] } as _, i (i)}<span style:top="{pos((range[0] + i) * 60)}%">{range[0] + i}:00</span>{/each}</div>
        {#each list as x (x.d)}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (with keys: pick the day, then the field beside it) -->
          <div class="day" style:--h="{hour}px" onclick={(e) => free(e, x.d)}>
            {#each x.spots as s (s.event.id)}
              <button class={['event', { off: s.event.status === 'cancelled', short: s.to - s.from < 50 }]} style:--c={s.event.color ?? own} style:top="{pos(s.from)}%" style:height="{((s.to - s.from) / span) * 100}%" style:left="{(s.lane / s.of) * 100}%" style:width="{100 / s.of}%"
                aria-label={`${s.event.title}, ${long(x.d)}, ${s.event.time}`} title={`${s.event.time}${s.event.end_time ? ' to ' + s.event.end_time : ''} ${s.event.title}`} onclick={() => onopen(s.event)}><b>{s.event.title}</b><small>{s.event.time}</small></button>
            {/each}
            {#if x.d === today && now >= range[0] * 60 && now <= range[1] * 60}<hr style:top="{pos(now)}%">{/if}
          </div>
        {/each}
      </div>
    </div>
  {/if}
</div>

<style>
  .week { display: flex; flex-direction: column; min-height: 0; }
  .cols { display: grid; grid-template-columns: 46px repeat(7, minmax(0, 1fr)); }
  .heads { padding-bottom: 8px; }
  .heads button { display: grid; justify-items: center; gap: 2px; color: var(--mute); font-size: 14px; }
  .heads b { display: grid; place-items: center; width: 30px; height: 30px; border-radius: 50%; color: var(--ink); font-size: 16px; font-weight: 500; }
  .heads button:hover b { background: var(--line); }
  b.today { text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1.5px; font-weight: 700; }
  .heads [aria-pressed='true'] b { background: #fff; color: #000; text-decoration: none; }
  .strip { border-top: 1px solid var(--line); padding: 6px 0; max-height: 132px; overflow-y: auto; flex: none; }
  .strip > div { display: grid; gap: 2px; align-content: start; padding: 0 2px; }
  .whole, .strip .todo { width: 100%; padding: 3px 6px; font-size: 13px; line-height: 1.35; text-align: left; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
  .whole, .event { background: color-mix(in srgb, var(--c) 24%, #000); }
  .whole:hover, .event:hover { background: color-mix(in srgb, var(--c) 38%, #000); }
  .todo { color: var(--soft); }
  .todo i { display: inline-block; width: 8px; height: 8px; margin-right: 6px; border: 1.5px solid var(--soft); border-radius: 50%; }
  .scroll { flex: 1; min-height: 300px; overflow-y: auto; overscroll-behavior: contain; border-top: 1px solid var(--line); }
  .time { position: relative; }
  .hours { position: relative; }
  .hours span { position: absolute; right: 10px; padding-top: 2px; color: var(--mute); font-size: 13px; }
  .day { position: relative; border-left: 1px solid var(--line); cursor: copy; background: repeating-linear-gradient(transparent 0 calc(var(--h) - 1px), var(--line) calc(var(--h) - 1px) var(--h)); }
  .event { position: absolute; min-height: 20px; padding: 3px 6px; border: solid #000; border-width: 0 1px 1px 0; background-clip: padding-box; text-align: left; overflow: hidden; display: flex; flex-direction: column; font-size: 13px; line-height: 1.3; }
  .event b { font-weight: 500; overflow: hidden; overflow-wrap: anywhere; }
  .event small { color: var(--soft); font-size: 12px; }
  .event.short small { display: none; }
  .event.short { padding-block: 1px; }
  .event.short b { white-space: nowrap; text-overflow: ellipsis; }
  .event:hover, .event:focus-visible { z-index: 1; }
  .off { color: var(--mute); text-decoration: line-through; }
  hr { position: absolute; left: 0; right: 0; margin: 0; border: 0; border-top: 1.5px solid #fff; pointer-events: none; }
  hr::before { content: ''; position: absolute; left: -4px; top: -4.5px; width: 7px; height: 7px; border-radius: 50%; background: #fff; }
  .agenda { border-top: 1px solid var(--line); padding: 3px 0; }
  .head { display: flex; justify-content: space-between; align-items: center; width: 100%; min-height: 44px; text-align: left; }
  .head b { font-weight: 500; }
  .entry { display: grid; grid-template-columns: 52px minmax(0, 1fr); gap: 10px; width: 100%; min-height: 44px; padding: 10px 0; text-align: left; }
  .entry time { color: var(--soft); }
  .entry span { overflow-wrap: anywhere; font-weight: 500; }
  .entry i { display: inline-block; width: 7px; height: 7px; margin-right: 8px; border-radius: 50%; background: var(--c); vertical-align: 1px; }
  .entry small { display: block; color: var(--mute); font-size: 14px; font-weight: 400; }
  .agenda .todo { display: block; width: 100%; min-height: 44px; padding-left: 62px; text-align: left; overflow-wrap: anywhere; }
</style>
