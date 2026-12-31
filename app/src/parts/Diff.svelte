<script lang="ts">
  // What changed in a file: green lines are new, red ones are gone.
  let { diff }: { diff: string } = $props();
  const lines = $derived(diff.split('\n').map((line) => {
    const where = /^@@ -\d+(?:,\d+)? \+(\d+)/.exec(line);
    if (line.startsWith('@@')) return { kind: 'gap', text: where ? `Line ${where[1]}` : line.replaceAll('@', '').trim() };
    return { kind: line.startsWith('+') ? 'new' : line.startsWith('-') ? 'old' : '', text: line.slice(1) || ' ' };
  }));
</script>

<div class="diff">{#each lines as l, i (i)}<code class={l.kind}>{#if l.kind === 'new'}<span class="sr">new: </span>{:else if l.kind === 'old'}<span class="sr">gone: </span>{/if}{l.text}</code>{/each}</div>

<style>
  .diff { overflow: auto; max-height: 46vh; border: 1px solid var(--line); background: #050607; font: 13px/1.6 ui-monospace, 'Cascadia Mono', Consolas, monospace; }
  code { display: block; width: max-content; min-width: 100%; padding: 0 12px; white-space: pre; font: inherit; color: var(--mute); }
  .new { color: #c9f7df; background: rgba(84, 227, 166, .13); }
  .old { color: #ffd0c8; background: rgba(255, 122, 102, .13); }
  .gap { color: var(--mute); background: #0e1114; font-size: 12px; padding: 3px 12px; }
</style>
