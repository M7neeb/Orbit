<script lang="ts">
  import { untrack } from 'svelte';
  import { chat } from '../lib/chat.svelte';
  import { iso, say } from '../lib/dates';
  import { plan } from '../lib/plan.svelte';
  import { host, reader, type Block, type Run } from '../lib/reader.svelte';
  import { canLocate, sky } from '../lib/weather.svelte';
  import { view } from '../lib/view.svelte';
  import Work from '../parts/Work.svelte';

  let address = $state('');
  let top = $state<HTMLElement>();
  const plain = (runs: Run[]) => runs.map((r) => r.text).join('').trim();
  const title = $derived(reader.page ? reader.page.title || host(reader.page.url) : '');
  /** The page's own first heading only repeats the title; list items belong together. */
  const blocks = $derived.by(() => {
    const out: (Exclude<Block, { t: 'li' }> | { t: 'ul'; items: Run[][] })[] = [];
    for (const [i, b] of (reader.page?.blocks ?? []).entries()) {
      if (b.t === 'h' && i === 0 && plain(b.runs) === title) continue;
      const last = out.at(-1);
      if (b.t !== 'li') out.push(b as Exclude<Block, { t: 'li' }>);
      else if (last?.t === 'ul') last.items.push(b.runs);
      else out.push({ t: 'ul', items: [b.runs] });
    }
    return out;
  });

  $effect(() => {
    const item = view.item;
    untrack(() => {
      address = item?.slice(2) ?? '';
      top?.closest('.body')?.scrollTo(0, 0);
      void reader.show(item);
      if (item === null) void sky.load();
    });
  });

  function open(e: SubmitEvent) {
    e.preventDefault();
    if (address.trim()) reader.go(reader.where(address.trim()));
  }
  function follow(e: MouseEvent, url: string) {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    reader.go({ url });
  }
  function sum() {
    if (chat.live || !reader.page) return;
    const url = reader.page.url;
    view.go('chat', chat.messages.length ? chat.id : null);
    void chat.send(`Summarise this page: ${url}`);
  }
</script>

{#snippet words(runs: Run[])}{#each runs as r, i (i)}{#if r.href}<a href={r.href} target="_blank" rel="noopener noreferrer" onclick={(e) => follow(e, r.href!)}>{r.text}</a>{:else}{r.text}{/if}{/each}{/snippet}

<Work title="Web" problem={reader.problem} onretry={() => reader.show(view.item)}>
  {#snippet tools()}
    {#if view.item}<button class="link" onclick={() => view.back()}>Back</button>{/if}
    {#if reader.page}<button class="link" disabled={chat.live !== null} onclick={sum}>Summarise</button><a class="link" href={reader.page.url} target="_blank" rel="noopener noreferrer">Original page</a>{/if}
  {/snippet}

  <form class="quick" onsubmit={open} bind:this={top}><input class="in" bind:value={address} autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go" placeholder="Search, or type an address" aria-label="Search or address"><button class="b" disabled={!address.trim()}>Go</button></form>

  {#if reader.loading}<p class="quiet space" role="status">{view.item?.startsWith('u:') ? 'Opening the page' : 'Searching'}</p>
  {:else if reader.page}
    <article>
      <h2>{title}</h2>
      <p class="quiet">{host(reader.page.url)}</p>
      {#each blocks as b, i (i)}
        {#if b.t === 'h'}<h3>{@render words(b.runs)}</h3>
        {:else if b.t === 'quote'}<blockquote>{@render words(b.runs)}</blockquote>
        {:else if b.t === 'ul'}<ul class="points">{#each b.items as item, k (k)}<li>{@render words(item)}</li>{/each}</ul>
        {:else if b.t === 'img'}{#if /^https?:\/\//i.test(b.src)}<figure><img src={b.src} alt={b.alt} loading="lazy" referrerpolicy="no-referrer" onerror={(e) => (e.currentTarget as HTMLElement).closest('figure')?.remove()}>{#if b.alt}<figcaption>{b.alt}</figcaption>{/if}</figure>{/if}
        {:else}<p>{@render words(b.runs)}</p>{/if}
      {:else}<p class="quiet">ORBIT finds no text on this page. “Original page” shows it as it is.</p>{/each}
    </article>
  {:else if reader.found}
    <ul class="hits">
      {#each reader.found.results as r (r.url)}<li><button onclick={() => reader.go({ url: r.url })}><b>{r.title || host(r.url)}</b><small>{host(r.url)}</small><span>{r.snippet}</span></button></li>{/each}
    </ul>
    {#if !reader.found.results.length}<p class="quiet space">Nothing found. Try other words.</p>{/if}
  {:else if !view.item}
    <section aria-labelledby="sky">
      <h2 id="sky">Weather</h2>
      {#if sky.data}
        <p class="now"><b>{sky.data.now.temp} °C</b> {sky.data.now.text}<small>{sky.data.place ? `in ${sky.data.place}` : 'where you are'}</small></p>
        <ul class="days">{#each sky.data.days.slice(0, 5) as d (d.date)}<li><b>{say(d.date, plan.today)}</b><span>{d.text}</span><span>{d.min} to {d.max} °C</span><small>Rain {d.rain}%</small></li>{/each}</ul>
      {:else if sky.placeless}
        <p class="quiet">{!canLocate() ? 'This device does not share its place. You can set a city in the settings on the PC.' : sky.denied ? 'This device does not share its place. Allow it in the browser and try again, or set a city in the settings on the PC.' : 'For the weather ORBIT needs to know roughly where you are. The place is rounded to about a kilometre.'}</p>
        {#if canLocate()}<button class="b" disabled={sky.looking} onclick={() => sky.locate()}>{sky.looking ? 'Looking' : sky.denied ? 'Try again' : 'Use my place'}</button>{/if}
      {:else if !sky.problem}<p class="quiet" role="status">Looking up the weather</p>
      {/if}
      {#if sky.problem}<p class="bad">{sky.problem} <button class="link" onclick={() => sky.load()}>Try again</button></p>{/if}
    </section>
    <section aria-labelledby="read">
      <h2 id="read">Read before</h2>
      {#if reader.recent.length}
        <ul class="hits">{#each reader.recent as r (r.url)}<li><button onclick={() => reader.go({ url: r.url })}><b>{r.title || host(r.url)}</b><small>{host(r.url)}, {say(iso(new Date(r.at)), plan.today)}</small></button></li>{/each}</ul>
      {:else}<p class="quiet">Pages you open here, and sources you open from an answer, are listed here. ORBIT shows only their text and pictures.</p>{/if}
    </section>
  {/if}
</Work>

<style>
  .link { min-height: 44px; display: inline-flex; align-items: center; }
  .space { margin-top: 18px; }
  section { margin-top: 28px; display: grid; gap: 10px; justify-items: start; }
  section > ul { width: 100%; }
  section h2 { font-size: 16px; font-weight: 500; }
  .now { font-size: 16px; }
  .now b { font-size: 28px; font-weight: 500; margin-right: 10px; }
  .now small { display: block; }
  small { color: var(--mute); font-size: 14px; }
  ul { list-style: none; margin: 0; padding: 0; }
  .days { max-width: 640px; }
  .days li { display: grid; grid-template-columns: 8em minmax(0, 1fr) 7.5em 5.5em; gap: 0 14px; padding: 10px 0; border-top: 1px solid var(--line); }
  .days li:last-child { border-bottom: 1px solid var(--line); }
  .days b { font-weight: 500; }
  form + .hits { margin-top: 12px; }
  .hits li { border-bottom: 1px solid var(--line); }
  .hits button { display: grid; gap: 2px; width: 100%; text-align: left; padding: 12px 0; }
  .hits b { font-weight: 500; overflow-wrap: anywhere; }
  .hits button:hover b { text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1px; }
  .hits span { color: var(--soft); max-width: 75ch; }
  article { max-width: 70ch; font-size: 16px; line-height: 1.65; margin-top: 26px; overflow-wrap: anywhere; }
  article h2 { font-size: 26px; font-weight: 500; line-height: 1.25; text-wrap: balance; }
  article h3 { font-size: 18px; font-weight: 600; line-height: 1.35; margin: 1.6em 0 .5em; }
  article p, article blockquote, .points, figure { margin: 0 0 1em; }
  article .quiet { margin: 6px 0 20px; }
  blockquote { color: var(--soft); font-style: italic; padding-left: 1.3em; }
  .points { list-style: disc; padding-left: 1.3em; }
  img { max-width: 100%; height: auto; display: block; }
  figcaption { color: var(--mute); font-size: 14px; margin-top: 6px; }
  @media (max-width: 760px) { .days li { grid-template-columns: minmax(0, 1fr) auto; } .days span:nth-child(2) { grid-row: 2; } .days small { text-align: right; } }
</style>
