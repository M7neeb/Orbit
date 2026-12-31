<script lang="ts">
  // The photos and files of a message. A photo opens large.
  import { link, type Sent } from '../lib/files';
  import Icon from './Icon.svelte';
  let { files, onremove }: { files: Sent[]; onremove?: (id: string) => void } = $props();
  let large = $state<Sent | null>(null);
  let sheet: HTMLDialogElement | undefined = $state();
  $effect(() => { if (large) sheet?.showModal(); });
  const size = (n: number) => (n > 900_000 ? `${(n / 1_048_576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} kB`);
</script>

<ul class={['files', { small: onremove }]}>
  {#each files as f (f.id)}
    <li>
      {#if f.kind === 'picture'}<button type="button" class="picture" aria-label={`Look at ${f.name}`} onclick={() => { large = f; }}><img src={link(f)} alt={f.name} loading="lazy"></button>
      {:else}<a href={link(f)} target="_blank" rel="noopener"><Icon name="notes" /><span>{f.name}<small>{size(f.size)}</small></span></a>{/if}
      {#if onremove}<button type="button" class="off" aria-label={`Take out ${f.name}`} onclick={() => onremove(f.id)}><Icon name="close" /></button>{/if}
    </li>
  {/each}
</ul>
{#if large}
  <dialog bind:this={sheet} aria-label={large.name} onclose={() => { large = null; }}>
    <!-- The whole surface closes it; the keyboard has Escape and the button. -->
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
    <img src={link(large)} alt={large.name} onclick={() => sheet?.close()}>
    <button type="button" class="off" aria-label="Close" onclick={() => sheet?.close()}><Icon name="close" /></button>
  </dialog>
{/if}

<style>
  .files { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 10px; }
  li { position: relative; flex: none; max-width: min(100%, 340px); }
  .picture { display: block; }
  img { display: block; max-width: 100%; max-height: 260px; object-fit: cover; border: 1px solid var(--line); }
  .small img { width: 76px; height: 76px; }
  a { display: flex; align-items: center; gap: 12px; min-height: 52px; max-width: 280px; padding: 6px 16px 6px 12px; border: 1px solid var(--line); text-decoration: none; color: var(--soft); background: #0a0c0e; }
  a:hover { color: var(--ink); border-color: var(--edge); }
  a span { display: grid; min-width: 0; overflow-wrap: anywhere; font-size: 14px; }
  .small a { height: 76px; padding-right: 42px; }
  small { font-size: 13px; color: var(--mute); }
  .off { position: absolute; top: 0; right: 0; width: 28px; height: 28px; display: grid; place-items: center; background: rgba(0, 0, 0, .8); color: #fff; }
  .off :global(svg) { width: 15px; height: 15px; }
  dialog { max-width: none; max-height: none; width: 100vw; height: 100dvh; margin: 0; padding: 0; border: 0; background: rgba(0, 0, 0, .94); }
  dialog[open] { display: grid; place-items: center; }
  dialog img { max-width: 96vw; max-height: 94dvh; object-fit: contain; border: 0; cursor: zoom-out; }
  dialog .off { top: calc(14px + var(--safe-top)); right: 14px; width: 44px; height: 44px; }
  @media (pointer: coarse) { .small .off { width: 36px; height: 36px; } .small a { padding-right: 48px; } }
</style>
