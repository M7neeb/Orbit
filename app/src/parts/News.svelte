<script lang="ts">
  import { news } from '../lib/news.svelte';
  let { high = $bindable(0) }: { high?: number } = $props();
</script>

{#if news.items.length}
  <section class="news" bind:offsetHeight={high} aria-label="From ORBIT" aria-live="polite">
    {#each news.items as n (n.id)}
      <div><p class={{ bad: n.bad }}>{n.text}</p>{#if n.more}<small>{n.more}</small>{/if}{#if n.actions.length}<span>{#each n.actions as a (a.name)}<button class="link" onclick={a.run}>{a.name}</button>{/each}</span>{/if}</div>
    {/each}
  </section>
{/if}

<style>
  .news { pointer-events: auto; display: grid; gap: 14px; margin: 22px 0 14px; padding-top: 16px; border-top: 1px solid var(--line); }
  p { font-weight: 500; font-size: 14px; line-height: 1.4; overflow-wrap: anywhere; }
  small { display: block; color: var(--mute); font-size: 14px; line-height: 1.4; overflow-wrap: anywhere; }
  span { display: flex; flex-wrap: wrap; gap: 0 18px; }
  .link { color: var(--soft); text-decoration: underline; text-underline-offset: 4px; font-size: 14px; }
  @media (max-width: 760px) {
    .news { position: fixed; z-index: 5; left: 0; right: 0; bottom: calc(var(--nav) + var(--safe-bottom)); margin: 0; padding: 10px 16px; gap: 8px; background: #000; border-top: 1px solid var(--edge); }
    .news div { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 16px; align-items: center; }
    .news div + div { display: none; }
    p { grid-column: 1; }
    small { grid-column: 1; }
    span { grid-column: 2; grid-row: 1 / span 2; gap: 0 14px; }
    .link { min-height: 44px; }
    :global(.typing) .news { display: none; }
  }
</style>
