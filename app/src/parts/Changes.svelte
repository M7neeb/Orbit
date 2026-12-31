<script lang="ts">
  // Every file ORBIT has changed in this chat, from how it was to how it is now.
  import { untrack } from 'svelte';
  import { api } from '../lib/api';
  import { chat } from '../lib/chat.svelte';
  import Diff from './Diff.svelte';
  import Icon from './Icon.svelte';

  type Change = { path: string; name: string; new: boolean; gone: boolean; undo: number[]; diff: string; added: number; removed: number };
  let list = $state.raw<Change[]>([]);
  let open = $state(false);
  let shown = $state<string | null>(null);
  let problem = $state('');
  let busy = $state(false);
  const added = $derived(list.reduce((n, c) => n + c.added, 0)), removed = $derived(list.reduce((n, c) => n + c.removed, 0));

  async function load() {
    const id = chat.id;
    if (!chat.messages.length) { list = []; return; }
    try {
      const found = await api<{ changes: Change[] }>(`/api/chat/changes?conversation_id=${encodeURIComponent(id)}`);
      if (id === chat.id) list = found.changes;
    } catch { /* the chat itself says when the PC is gone */ }
  }
  $effect(() => { chat.id; chat.changed; chat.messages.length; untrack(() => void load()); });
  $effect(() => { chat.id; open = false; shown = null; problem = ''; });

  /** The newest change of a file goes first, so each finds the file as it left it. */
  async function undo(change: Change) {
    busy = true;
    problem = '';
    try {
      for (const id of change.undo) await api('/api/pc/undo', { id });
    } catch (error) { problem = error instanceof Error ? error.message : String(error); }
    busy = false;
    await load();
    chat.changed++;
  }
</script>

{#if list.length}
  <div class="changes">
    <button type="button" class="head" aria-expanded={open} onclick={() => { open = !open; }}><Icon name="code" /><span>{list.length} {list.length === 1 ? 'file' : 'files'} changed</span><b class="plus">+{added}</b><b class="minus">−{removed}</b><em>{open ? 'Close' : 'Look at it'}</em></button>
    {#if open}
      <ul>{#each list as c (c.path)}<li>
        <div><button type="button" class="name" aria-expanded={shown === c.path} title={c.path} onclick={() => { shown = shown === c.path ? null : c.path; }}><span>{c.name}</span>{#if c.new}<small>new</small>{:else if c.gone}<small>deleted</small>{/if}<b class="plus">+{c.added}</b><b class="minus">−{c.removed}</b></button><button type="button" class="link" disabled={busy || chat.live !== null} aria-label={`Undo the changes in ${c.name}`} onclick={() => undo(c)}>Undo</button></div>
        {#if shown === c.path}{#if c.diff}<Diff diff={c.diff} />{:else}<p class="quiet">This file cannot be shown as text.</p>{/if}{/if}
      </li>{/each}</ul>
      {#if problem}<p class="bad" role="alert">{problem}</p>{/if}
    {/if}
  </div>
{/if}

<style>
  .changes { border: 1px solid var(--line); background: rgba(0, 0, 0, .8); }
  .head { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 42px; padding: 0 14px; font-size: 14px; color: var(--soft); text-align: left; }
  .head :global(svg) { width: 17px; height: 17px; }
  .head:hover { color: var(--ink); }
  em { margin-left: auto; font-style: normal; color: var(--mute); }
  b { font-weight: 500; font-size: 13px; font-variant-numeric: tabular-nums; }
  .plus { color: var(--good); }
  .minus { color: #ff9c8f; }
  ul { list-style: none; margin: 0; padding: 0 14px 10px; max-height: 58vh; overflow-y: auto; }
  li { border-top: 1px solid var(--line); }
  li > div { display: flex; align-items: center; gap: 14px; }
  .name { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; min-height: 42px; text-align: left; font-size: 14px; color: var(--soft); }
  .name:hover { color: var(--ink); }
  .name span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  small { color: var(--mute); font-size: 13px; }
  p { padding: 8px 0; font-size: 14px; }
</style>
