<script lang="ts">
  import { untrack } from 'svelte';
  import { Setting } from '../lib/setting.svelte';
  import Switch from '../parts/Switch.svelte';

  type Memory = { memories: unknown[]; auto: boolean; meaning_search: boolean; embed_model: string; setup: string | null; messages_waiting: number };
  const memory = new Setting<Memory>('/api/memory');
  let typed = $state('');
  $effect(() => { untrack(() => void memory.load()); });
  $effect(() => {
    if (memory.data?.setup !== 'running') return;
    const timer = setInterval(() => void memory.load(), 3000);
    return () => clearInterval(timer);
  });
  async function forget(e: SubmitEvent) {
    e.preventDefault();
    if (await memory.change('/api/memory/forget-all', { confirm: 'FORGET EVERYTHING' }, { note: 'ORBIT has forgotten everything it had noted about you. Your chats are still there.' })) typed = '';
  }
</script>

{#if memory.waiting}<p class="quiet wait">Loading</p>{/if}
{#if memory.data}
  {const m = $derived(memory.data)}
  <Switch label="Learn from chats" what="ORBIT notes facts about you from what you write, and uses them later. You can see and delete each one." on={m.auto} off={memory.busy} onset={(auto) => memory.change('/api/settings/memory', { auto })} />
  <section>
    <h3>Search by meaning</h3>
    {#if m.meaning_search}<p class="quiet">On, with {m.embed_model}. “Trip to the sea” also finds “holiday in Italy”.{m.messages_waiting ? ` ${m.messages_waiting} older messages are still being read in.` : ''}</p>
    {:else}
      <p class="quiet">Without it ORBIT only finds the exact words. It needs a small extra model in Ollama, {m.embed_model}, which is downloaded once.</p>
      {#if m.setup && m.setup !== 'running' && m.setup !== 'done'}<p class="bad">{m.setup}</p>{/if}
      <button class="b" disabled={memory.busy || m.setup === 'running'} onclick={() => memory.change('/api/memory/setup', {})}>{m.setup === 'running' ? 'Downloading' : 'Set it up'}</button>
    {/if}
  </section>
  <form class="edit" onsubmit={forget}>
    <h3>Forget everything</h3>
    <p class="quiet">{m.memories.length === 1 ? 'Deletes the one fact' : `Deletes all ${m.memories.length} facts`} ORBIT has noted. This cannot be undone. Your chats stay.</p>
    <label>Type “forget everything” to confirm<input class="in" bind:value={typed} autocomplete="off" autocapitalize="off"></label>
    <div class="row"><button class="b" disabled={memory.busy || !m.memories.length || typed.trim().toLowerCase() !== 'forget everything'}>Forget everything</button></div>
  </form>
{/if}
<p role="status">{memory.note}</p>
{#if memory.problem}<p class="bad" role="alert">{memory.problem}</p>{/if}
