<script lang="ts">
  // Connecting vaults, folders and repos, and what may happen with them.
  import { untrack } from 'svelte';
  import { brain } from '../lib/brain/brain.svelte';
  import { brains, count, KINDS, type Brain } from '../lib/brains.svelte';
  import { chat } from '../lib/chat.svelte';
  import { device } from '../lib/device.svelte';
  import Sure from './Sure.svelte';
  import Switch from './Switch.svelte';

  let path = $state('');
  let open = $state<number | null>(null);
  $effect(() => {
    untrack(() => void brains.load());
    // A large vault takes a while to read the first time.
    const timer = setInterval(() => { if (!document.hidden && brains.data?.brains.some((b) => b.reading)) void brains.load(); }, 1500);
    return () => clearInterval(timer);
  });
  const here = $derived(device.remote === false);

  async function connect(where: string) {
    if (!(await brains.change('/api/brains', { path: where }, { whole: true }))) return;
    path = '';
    void brain.load();
  }
  function add(e: SubmitEvent) {
    e.preventDefault();
    if (path.trim()) void connect(path.trim());
  }
  const set = (b: Brain, change: Partial<Brain>) => brains.change(`/api/brains/${b.id}`, change, { method: 'PUT', whole: true });
  async function remove(b: Brain) {
    if (!(await brains.change(`/api/brains/${b.id}`, undefined, { method: 'DELETE', whole: true }))) return;
    if (chat.sees) chat.sees = { ...chat.sees, brains: chat.sees.brains.filter((id) => id !== b.id) };
    void brain.load();
  }
</script>

<section>
  <h2>Brains and repos</h2>
  <p class="quiet">Obsidian vaults, folders with notes and code repos that ORBIT may look into. It only reads them. In every chat you can choose which ones it sees.</p>
  {#if brains.data}
    {#if brains.data.brains.length}
      <ul>{#each brains.data.brains as b (b.id)}
        <li>
          <button class="name" aria-expanded={open === b.id} onclick={() => { open = open === b.id ? null : b.id; }}><b>{b.name}</b><small class={{ bad: b.problem }}>{b.problem ?? `${KINDS[b.kind]}, ${count(b)}`}</small></button>
          {#if open === b.id}
            <div class="more">
              {#if b.path}<p class="quiet">{b.path}</p>{/if}
              <Switch label="Use in new chats" on={b.auto} off={!here || brains.busy} onset={(auto) => set(b, { auto })} />
              <Switch label="Keep offline" what="Never sent to a model on the internet or to Telegram" on={b.offline} off={!here || brains.busy} onset={(offline) => set(b, { offline })} />
              {#if here}<Sure what={b.name} word="Disconnect" ask="Disconnect it? Your files stay as they are." off={brains.busy} onyes={() => remove(b)} />{/if}
            </div>
          {/if}
        </li>
      {/each}</ul>
    {/if}
    <Switch label="Use your memory in new chats" what="Facts about you and old chats" on={brains.data.usual.own} off={brains.busy} onset={(own) => brains.change('/api/brains/usual', { own }, { whole: true })} />
    {#if here}
      {#each brains.data.vaults as v (v.path)}<p class="found"><span>{v.name}<small>{v.path}, found in Obsidian</small></span><button class="b" disabled={brains.busy} aria-label={`Connect ${v.name}`} onclick={() => connect(v.path)}>Connect</button></p>{/each}
      <form class="quick" onsubmit={add}><input class="in" bind:value={path} aria-label="Folder of a brain or repo" placeholder="C:\Users\Name\Projects\Game" autocomplete="off" spellcheck="false"><button class="b" disabled={brains.busy || !path.trim()}>Connect</button></form>
    {:else if device.remote}<p class="quiet">New ones are connected at the PC.</p>{/if}
  {:else if !brains.problem}<p class="quiet wait">Loading</p>{/if}
  {#if brains.problem}<p class="bad" role="alert">{brains.problem}</p>{/if}
</section>

<style>
  section { display: grid; gap: 10px; }
  h2 { font-size: 16px; font-weight: 500; }
  section > .quiet { max-width: 68ch; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { border-bottom: 1px solid var(--line); }
  .name { display: grid; gap: 2px; width: 100%; min-height: 56px; align-content: center; text-align: left; overflow-wrap: anywhere; }
  .name b { font-weight: 500; }
  small { font-size: 14px; color: var(--mute); }
  small.bad { color: var(--bad); }
  .more { padding: 0 0 10px 18px; display: grid; justify-items: start; }
  .more .quiet { overflow-wrap: anywhere; font-size: 14px; }
  .found { display: flex; align-items: center; justify-content: space-between; gap: 20px; }
  .found span { display: grid; min-width: 0; overflow-wrap: anywhere; }
  .found .b { flex: none; }
</style>
