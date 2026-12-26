<script lang="ts">
  // One brain: the folders in it, how it looks, and what may happen with it.
  import { brain } from '../lib/brain/brain.svelte';
  import { COLORS } from '../lib/brain/looks';
  import { brains, count, KINDS, type Mind } from '../lib/brains.svelte';
  import { chat } from '../lib/chat.svelte';
  import { device } from '../lib/device.svelte';
  import Folders from './Folders.svelte';
  import Sure from './Sure.svelte';
  import Switch from './Switch.svelte';
  let { mind }: { mind: Mind } = $props();

  const here = $derived(device.remote === false);
  const folders = $derived(brains.folders(mind.id));
  let adding = $state(false);
  let name = $state('');
  $effect(() => { name = mind.name; });
  const set = (change: Partial<Mind>) => brains.edit(`/api/minds/${mind.id}`, change, 'PUT');
  function rename(e: SubmitEvent) {
    e.preventDefault();
    if (name.trim() && name.trim() !== mind.name) void set({ name: name.trim() });
  }
  /** What is gone is also gone from the choice of the open chat. */
  async function drop(path: string, gone: number[]) {
    if (await brains.edit(path, undefined, 'DELETE') && chat.sees) chat.sees = { ...chat.sees, brains: chat.sees.brains.filter((id) => !gone.includes(id)) };
  }
</script>

<div class="mind">
  <h3>Folders and repos</h3>
  {#if folders.length}
    <ul>{#each folders as f (f.id)}<li>
      <span title={f.path}>{f.name}<small class={{ bad: f.problem }}>{f.problem ?? `${KINDS[f.kind]}, ${count(f)}`}</small></span>
      {#if here}<Sure what={f.name} word="Take out" ask="Your files stay as they are." off={brains.busy} onyes={() => drop(`/api/brains/${f.id}`, [f.id])} />{/if}
    </li>{/each}</ul>
  {:else}<p class="quiet">This brain is empty. Add a project, a repo or a folder with notes, and its files become points of light.</p>{/if}
  {#if !here}<p class="quiet">Folders are added at the PC.</p>
  {:else if adding || !folders.length}
    <Folders mind={mind.id} onadded={() => { adding = false; }} />
    {#if folders.length}<button class="link" onclick={() => { adding = false; }}>Cancel</button>{/if}
  {:else}<button class="b" onclick={() => { adding = true; }}>Add a folder or repo</button>{/if}

  <h3>This brain</h3>
  <div class="colors" role="group" aria-label="Colour">{#each Object.entries(COLORS).filter(([c]) => c !== 'white') as [color, look] (color)}<button aria-label={color} aria-pressed={mind.color === color} style:--c={look.css} onclick={async () => { await brain.look(`m${mind.id}`, { color }); void brains.load(); }}><i></i></button>{/each}</div>
  {#if here}<form class="quick" onsubmit={rename}><input class="in" bind:value={name} aria-label="Name of the brain" maxlength="40" autocomplete="off"><button class="b" disabled={brains.busy || !name.trim() || name.trim() === mind.name}>Rename</button></form>{/if}
  <Switch label="ORBIT may change files" what={mind.edit ? 'Each change can be undone, and deleting asks you first' : 'Now it only reads them'} on={mind.edit} off={!here || brains.busy} onset={(edit) => set({ edit })} />
  <Switch label="Use in new chats" on={mind.auto} off={!here || brains.busy} onset={(auto) => set({ auto })} />
  <Switch label="Keep offline" what="Never sent to a model on the internet or to Telegram" on={mind.offline} off={!here || brains.busy} onset={(offline) => set({ offline })} />
  {#if here}<Sure what={mind.name} word="Remove" ask="Remove this brain? Your files stay as they are." off={brains.busy} onyes={() => drop(`/api/minds/${mind.id}`, folders.map((f) => f.id))} />{/if}
  {#if brains.problem && !adding}<p class="bad" role="alert">{brains.problem}</p>{/if}
</div>

<style>
  .mind { display: grid; gap: 10px; justify-items: start; }
  h3 { font-size: 15px; font-weight: 500; margin-top: 8px; }
  ul { list-style: none; margin: 0; padding: 0; width: 100%; }
  li { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 14px; min-height: 52px; border-bottom: 1px solid var(--line); }
  li span { display: grid; font-weight: 500; overflow-wrap: anywhere; }
  small { font-size: 14px; font-weight: 400; color: var(--mute); }
  small.bad { color: var(--bad); }
  .quick { width: 100%; }
  .colors { display: flex; flex-wrap: wrap; margin-left: -9px; }
  .colors button { width: 40px; height: 44px; display: grid; place-items: center; }
  .colors i { width: 18px; height: 18px; border-radius: 50%; background: var(--c); }
  .colors [aria-pressed='true'] i { outline: 1.5px solid #fff; outline-offset: 4px; }
</style>
