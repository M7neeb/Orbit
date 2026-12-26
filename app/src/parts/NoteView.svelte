<script lang="ts">
  import { readNote, type Note } from '../lib/brains.svelte';
  import Text from './Text.svelte';
  let { id }: { id: string } = $props();
  let note = $state.raw<Note | null>(null);
  let problem = $state('');
  $effect(() => {
    let gone = false;
    [note, problem] = [null, ''];
    readNote(id).then((n) => { if (!gone) note = n; }, (error) => { if (!gone) problem = error instanceof Error ? error.message : String(error); });
    return () => { gone = true; };
  });
  // Properties at the top of an Obsidian note are for Obsidian.
  const text = $derived((note?.text ?? '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '').replace(/!?\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, name, said) => said ?? name));
</script>

{#if problem}<p class="bad" role="alert">{problem}</p>
{:else if !note}<p class="quiet wait">Loading</p>
{:else}
  <article>
    <h2>{note.title}</h2>
    <p class="quiet">{note.brain}, {note.path}</p>
    {#if note.code}<pre>{note.text}</pre>{:else}<Text {text} live={false} />{/if}
  </article>
{/if}

<style>
  article { display: grid; gap: 12px; min-width: 0; }
  h2 { font-size: 20px; font-weight: 600; overflow-wrap: anywhere; }
  .quiet { overflow-wrap: anywhere; }
  pre { margin: 0; overflow-x: auto; font-size: 14px; line-height: 1.5; }
</style>
