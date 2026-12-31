<script lang="ts">
  // Who this chat talks to.
  import { untrack } from 'svelte';
  import { api } from '../lib/api';
  import { chat, type Pick } from '../lib/chat.svelte';
  import { device } from '../lib/device.svelte';
  import { shortName } from '../lib/names';
  import { view } from '../lib/view.svelte';
  let { onclose }: { onclose: () => void } = $props();

  type Offer = Pick & { connection: 'llama' | 'ollama' | 'openai'; size: number | null; sees: boolean };
  let data = $state.raw<{ models: Offer[]; usual: string | null } | null>(null);
  let problem = $state('');
  let search = $state('');
  let busy = $state(false);
  const RUNS = { llama: 'llama.cpp', ollama: 'Ollama', openai: 'Another program' };
  const now = $derived(chat.pick?.id ?? data?.usual ?? null);
  const shown = $derived((data?.models ?? []).filter((m) => m.name.toLowerCase().includes(search.trim().toLowerCase())));
  const says = (error: unknown) => (error instanceof Error ? error.message : String(error));
  $effect(() => { untrack(() => { api<typeof data>('/api/chat/models').then((d) => { data = d; }, (error) => { problem = says(error); }); }); });

  function choose(m: Offer) {
    // The usual one is no choice of its own, so the chat follows when it is changed.
    chat.setModel(m.id === data!.usual ? null : { id: m.id, name: m.name, online: m.online });
    onclose();
  }
  async function always() {
    busy = true;
    try {
      data = await api('/api/chat/model/usual', { model: now });
      chat.setModel(null);
      await chat.refresh();
      problem = '';
    } catch (error) { problem = says(error); }
    busy = false;
  }
  const about = (m: Offer) => [RUNS[m.connection], m.size && `${(m.size / 1e9).toFixed(1)} GB`, m.sees && 'sees photos', m.online && 'on the internet'].filter(Boolean).join(', ');
</script>

<div class="models" role="group" aria-label="Model of this chat">
  <div class="top"><p>Who answers in this chat</p><button type="button" class="link" onclick={onclose}>Done</button></div>
  {#if (data?.models.length ?? 0) > 8}<input class="in" type="search" bind:value={search} placeholder="Search models" aria-label="Search models">{/if}
  {#if !data && !problem}<p class="quiet wait">Looking for models</p>{/if}
  <ul>{#each shown as m (m.id)}<li><button type="button" aria-pressed={m.id === now} title={m.name} disabled={m.online && device.remote === true} onclick={() => choose(m)}><b>{shortName(m.name)}{#if m.id === data!.usual}<em>usual</em>{/if}</b><small>{about(m)}</small></button></li>{:else}{#if data}<li class="quiet">{search ? 'No model has this name.' : 'ORBIT finds no model yet.'}</li>{/if}{/each}</ul>
  {#if problem}<p class="bad" role="alert">{problem}</p>{/if}
  {#if data && !device.remote}<div class="more">
    {#if chat.pick}<button type="button" class="link" disabled={busy} onclick={always}>Use {shortName(chat.pick.name)} in all chats</button>{/if}
    <button type="button" class="link" onclick={() => { onclose(); view.go('settings', 'model'); }}>Context and more</button>
  </div>{/if}
</div>

<style>
  .models { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; max-height: min(420px, 52dvh); overflow-y: auto; border: 1px solid #4a525b; background: #000; padding: 6px 14px 12px; }
  .top, .more { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 16px; }
  .top p { font-size: 14px; color: var(--mute); }
  .link { min-height: 44px; font-size: 14px; }
  ul { list-style: none; margin: 0; padding: 0; }
  li button { display: grid; width: 100%; min-height: 50px; padding: 6px 0; text-align: left; align-content: center; color: var(--soft); }
  li + li { border-top: 1px solid var(--line); }
  li button:hover:not(:disabled) { color: var(--ink); }
  b { font-weight: 500; overflow-wrap: anywhere; }
  [aria-pressed='true'] { color: var(--ink); }
  [aria-pressed='true'] b { font-weight: 600; text-decoration: underline; text-underline-offset: 5px; }
  em { display: inline-block; margin-left: 10px; font-style: normal; font-weight: 400; font-size: 13px; color: var(--mute); }
  small { font-size: 13px; color: var(--mute); }
</style>
