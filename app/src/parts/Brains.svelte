<script lang="ts">
  // All brains in a list, for the Memory screen. On the Brain screen each of them has its own panel.
  import { untrack } from 'svelte';
  import { colorOf } from '../lib/brain/looks';
  import { brains, count, KINDS, type Mind as One } from '../lib/brains.svelte';
  import { device } from '../lib/device.svelte';
  import Mind from './Mind.svelte';
  import Switch from './Switch.svelte';

  let path = $state('');
  let open = $state<number | null>(null);
  $effect(() => { untrack(() => void brains.follow()); });
  const here = $derived(device.remote === false);
  const about = (m: One) => {
    const own = brains.folders(m.id);
    return !own.length ? 'Empty' : own.length === 1 ? own[0].problem ?? `${KINDS[own[0].kind]}, ${count(own[0])}` : `${own.length} folders, ${own.reduce((n, f) => n + f.files, 0).toLocaleString('en-GB')} files`;
  };
  async function connect(where: string) {
    if (await brains.edit('/api/brains', { path: where })) path = '';
  }
  function add(e: SubmitEvent) {
    e.preventDefault();
    if (path.trim()) void connect(path.trim());
  }
</script>

<section>
  <h2>Brains and repos</h2>
  <p class="quiet">Obsidian vaults, folders with notes and code repos that ORBIT may look into. It only reads them until you let it change files in a brain. A brain can hold several of them, and in every chat you choose what it sees.</p>
  {#if brains.data}
    {#if brains.data.minds.length}
      <ul>{#each brains.data.minds as m (m.id)}
        <li>
          <button class="name" aria-expanded={open === m.id} onclick={() => { open = open === m.id ? null : m.id; }}><b><i style:background={colorOf(m.color).css}></i>{m.name}</b><small class={{ bad: brains.folders(m.id).some((f) => f.problem) }}>{about(m)}</small></button>
          {#if open === m.id}<div class="more"><Mind mind={m} /></div>{/if}
        </li>
      {/each}</ul>
    {/if}
    <Switch label="Use your memory in new chats" what="Facts about you and old chats" on={brains.data.usual.own} off={brains.busy} onset={(own) => brains.change('/api/brains/usual', { own }, { whole: true })} />
    {#if here}
      {#each brains.data.vaults as v (v.path)}<p class="found"><span>{v.name}<small>{v.path}, found in Obsidian</small></span><button class="b" disabled={brains.busy} aria-label={`Connect ${v.name}`} onclick={() => connect(v.path)}>Connect</button></p>{/each}
      <form class="quick" onsubmit={add}><input class="in" bind:value={path} aria-label="Folder of a brain or repo" placeholder="C:\Users\Name\Projects\Game" autocomplete="off" spellcheck="false"><button class="b" disabled={brains.busy || !path.trim()}>Connect</button></form>
    {:else if device.remote}<p class="quiet">New ones are connected at the PC.</p>{/if}
  {:else if !brains.problem}<p class="quiet wait">Loading</p>{/if}
  {#if brains.problem && open === null}<p class="bad" role="alert">{brains.problem}</p>{/if}
</section>

<style>
  section { display: grid; gap: 10px; }
  h2 { font-size: 16px; font-weight: 500; }
  section > .quiet { max-width: 68ch; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { border-bottom: 1px solid var(--line); }
  .name { display: grid; gap: 2px; width: 100%; min-height: 56px; align-content: center; text-align: left; overflow-wrap: anywhere; }
  .name b { font-weight: 500; display: flex; align-items: center; gap: 10px; }
  i { flex: none; width: 9px; height: 9px; border-radius: 50%; }
  small { font-size: 14px; color: var(--mute); }
  small.bad { color: var(--bad); }
  .more { padding: 0 0 14px 19px; }
  .found { display: flex; align-items: center; justify-content: space-between; gap: 20px; }
  .found span { display: grid; min-width: 0; overflow-wrap: anywhere; }
  .found .b { flex: none; }
</style>
