<script lang="ts">
  // Deleting takes a second tap, in the same place.
  let { what, ask = 'Delete for good?', word = 'Delete', yes = word, box = false, off = false, onyes }: { what: string; ask?: string; word?: string; yes?: string; box?: boolean; off?: boolean; onyes: () => void } = $props();
  let sure = $state(false);
</script>

{#if sure}
  <span class="sure" role="group" aria-label={ask}><span>{ask}</span><button type="button" class="link bad" onclick={() => { sure = false; onyes(); }}>{yes}</button><button type="button" class="link" onclick={() => { sure = false; }}>Keep</button></span>
{:else}
  <button type="button" class={box ? 'b' : 'link'} disabled={off} aria-label={`${word} ${what}`} onclick={() => { sure = true; }}>{word}</button>
{/if}

<style>
  .sure { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 0 16px; }
  .link { min-height: 44px; }
  .link.bad { color: var(--bad); }
</style>
