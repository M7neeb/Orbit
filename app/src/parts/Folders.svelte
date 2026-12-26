<script lang="ts">
  // Choosing a folder of this PC without typing its path.
  import { api } from '../lib/api';
  import { brains, KINDS, type Place } from '../lib/brains.svelte';
  import Icon from './Icon.svelte';
  let { mind, onadded }: { mind: number; onadded: () => void } = $props();

  type Here = { path: string; up: string | null; folders: Place[]; found: Place[] };
  let here = $state.raw<Here | null>(null);
  let found = $state.raw<Place[]>([]);
  let problem = $state('');
  let browsing = $state(false);
  let asked = 0;

  async function look(path = '') {
    const mine = ++asked;
    try {
      const answer = await api<Here>(`/api/folders?path=${encodeURIComponent(path)}`);
      if (mine !== asked) return;
      here = answer;
      if (!path) found = answer.found;
      problem = '';
    } catch (error) {
      problem = error instanceof Error ? error.message : String(error);
    }
  }
  void look();
  async function add(path: string) {
    if (await brains.edit('/api/brains', { path, mind })) onadded();
  }
</script>

<div class="folders" role="group" aria-label="Add a folder or repo">
  {#if !browsing}
    {#if !here && !problem}<p class="quiet wait">Looking for repos and vaults</p>{/if}
    {#if here}
      {#if found.length}
        <p class="quiet">Found on this PC</p>
        <ul>{#each found as f (f.path)}<li><button class="place" disabled={brains.busy} title={f.path} aria-label={`Add ${f.name}`} onclick={() => add(f.path)}><span>{f.name}<small>{KINDS[f.kind]}, {f.path}</small></span><Icon name="plus" /></button></li>{/each}</ul>
      {:else}<p class="quiet">No repos or vaults in the usual places.</p>{/if}
      <button class="b" onclick={() => { browsing = true; }}>Choose another folder</button>
    {/if}
  {:else if here}
    <div class="at">
      <button class="link" onclick={() => { if (here!.up === null) browsing = false; else void look(here!.up); }}><Icon name="left" />Back</button>
      {#if here.path}<button class="b main" disabled={brains.busy} onclick={() => add(here!.path)}>Add this folder</button>{/if}
    </div>
    {#if here.path}<p class="path">{here.path}</p>{/if}
    <ul>{#each here.folders as f (f.path)}<li><button class="place" onclick={() => look(f.path)}><span>{f.name}{#if f.kind !== 'folder'}<small>{KINDS[f.kind]}</small>{/if}</span><Icon name="right" /></button></li>{:else}<li class="quiet">No folders in here.</li>{/each}</ul>
  {/if}
  {#if problem || brains.problem}<p class="bad" role="alert">{problem || brains.problem}</p>{/if}
</div>

<style>
  .folders { display: grid; gap: 8px; width: 100%; }
  ul { list-style: none; margin: 0; padding: 0; max-height: 264px; overflow-y: auto; }
  .place { display: flex; align-items: center; justify-content: space-between; gap: 14px; width: 100%; min-height: 46px; padding: 6px 4px 6px 0; text-align: left; border-bottom: 1px solid var(--line); font-weight: 500; color: var(--soft); }
  .place:hover:not(:disabled) { color: var(--ink); border-color: var(--mute); }
  .place span { display: grid; overflow-wrap: anywhere; }
  small { font-size: 13px; font-weight: 400; color: var(--mute); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .at { display: flex; align-items: center; justify-content: space-between; min-height: 44px; }
  .at .link { display: flex; align-items: center; gap: 6px; }
  .path { font-size: 14px; color: var(--soft); overflow-wrap: anywhere; }
  .b { justify-self: start; }
</style>
