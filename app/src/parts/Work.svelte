<script lang="ts">
  // The frame of every working screen: a title, its tools and what goes wrong.
  import type { Snippet } from 'svelte';
  let { title, problem = '', onretry, tools, children, fixed = false }: { title: string; problem?: string; onretry?: () => void; tools?: Snippet; children: Snippet; fixed?: boolean } = $props();
</script>

<section class={['work', { fixed }]} aria-label={title}>
  <header><h1>{title}</h1>{#if tools}<div>{@render tools()}</div>{/if}</header>
  {#if problem}<p class="bad" role="alert">{problem}{#if onretry} <button class="link" onclick={onretry}>Try again</button>{/if}</p>{/if}
  <div class="body">{@render children()}</div>
</section>

<style>
  .work { position: fixed; z-index: 2; right: 0; top: 0; bottom: 0; width: var(--work); padding: calc(20px + var(--safe-top)) 32px 0 48px; display: flex; flex-direction: column; gap: 18px; background: linear-gradient(90deg, transparent, rgba(0, 0, 0, .88) 48px); }
  header { display: flex; align-items: center; justify-content: space-between; gap: 8px 20px; min-height: 44px; flex-wrap: wrap; padding-right: 12px; }
  header div { display: flex; align-items: center; gap: 4px 20px; flex-wrap: wrap; }
  h1 { font-size: 23px; line-height: 1.2; font-weight: 500; }
  .bad button { margin-left: 8px; text-decoration: underline; text-underline-offset: 4px; }
  .body { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 12px 32px 0; }
  .fixed .body { overflow: hidden; }
  @media (max-width: 760px) {
    .work { left: 0; width: auto; padding: calc(6px + var(--safe-top)) 16px 0; bottom: calc(var(--bar) + var(--safe-bottom)); background: rgba(0, 0, 0, .86); gap: 10px; }
    :global(.typing) .work { bottom: var(--keys); }
    header { padding-right: 0; }
    .body { padding: 0 0 24px; }
  }
</style>
