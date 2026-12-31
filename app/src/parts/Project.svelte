<script lang="ts">
  // The repo or folder this chat works in.
  import { untrack } from 'svelte';
  import { api } from '../lib/api';
  import { brains } from '../lib/brains.svelte';
  import { chat } from '../lib/chat.svelte';
  import { device } from '../lib/device.svelte';
  import { view } from '../lib/view.svelte';
  import Switch from './Switch.svelte';
  let { onclose }: { onclose: () => void } = $props();

  type State = { branch: string | null; open: number; edit: boolean; commands: string[] };
  let state_ = $state.raw<State | null>(null);
  let problem = $state('');
  const all = $derived([...(brains.data?.brains ?? [])].sort((a, b) => +(b.kind === 'repo') - +(a.kind === 'repo') || a.name.localeCompare(b.name)));
  const now = $derived(all.find((b) => b.id === chat.project));
  async function load() {
    const id = chat.project;
    state_ = null;
    if (id === null) return;
    try { const got = await api<State>(`/api/projects/${id}/state`); if (id === chat.project) state_ = got; } catch (error) { problem = error instanceof Error ? error.message : String(error); }
  }
  $effect(() => { chat.project; untrack(() => void load()); });
  async function edit(on: boolean) {
    if (now && await brains.edit(`/api/minds/${now.mind}`, { edit: on }, 'PUT')) await load();
  }
  async function forget(command: string) {
    try { state_ = await api<State>(`/api/projects/${chat.project}/forget`, { command }); } catch (error) { problem = error instanceof Error ? error.message : String(error); }
  }
</script>

<div class="project" role="group" aria-label="Project of this chat">
  <div class="top"><p>{now ? 'ORBIT works in this project.' : 'Choose what you want to work on. ORBIT then knows its code and runs commands there.'}</p><button type="button" class="link" onclick={onclose}>Done</button></div>
  <ul>
    <li><button type="button" aria-pressed={chat.project === null} onclick={() => chat.setProject(null)}>No project</button></li>
    {#each all as b (b.id)}<li><button type="button" aria-pressed={chat.project === b.id} onclick={() => chat.setProject(b.id)}><span>{b.name}</span><small>{b.kind === 'repo' ? 'Repo' : 'Folder'}</small></button></li>{/each}
  </ul>
  {#if !all.length}<button type="button" class="b" onclick={() => { onclose(); view.go('memory'); }}>Connect a repo</button>{/if}
  {#if now && state_}
    {#if state_.branch}<p class="quiet">On the branch {state_.branch}{state_.open ? `, ${state_.open} ${state_.open === 1 ? 'file' : 'files'} not committed` : ', everything committed'}</p>{/if}
    <Switch label="Let ORBIT change files" what={state_.edit ? 'Each change can be undone' : device.remote ? 'Now it only reads them. This is switched on at the PC' : 'Now it only reads them'} on={state_.edit} off={brains.busy || device.remote === true && !state_.edit} onset={edit} />
    {#if state_.commands.length}
      <h3>Runs without asking</h3>
      <ul class="commands">{#each state_.commands as c (c)}<li><code>{c}</code>{#if !device.remote}<button type="button" class="link" aria-label={`Ask again before ${c}`} onclick={() => forget(c)}>Ask again</button>{/if}</li>{/each}</ul>
    {/if}
  {/if}
  {#if problem || brains.problem}<p class="bad" role="alert">{problem || brains.problem}</p>{/if}
</div>

<style>
  .project { grid-template-columns: minmax(0, 1fr); max-height: min(420px, 52dvh); overflow-y: auto; border: 1px solid #4a525b; background: #000; padding: 6px 14px 12px; display: grid; gap: 8px; }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
  .top p { font-size: 14px; color: var(--mute); min-width: 0; }
  .top .link { flex: none; min-height: 44px; }
  ul { list-style: none; margin: 0; padding: 0; }
  li button:not(.link) { display: flex; align-items: center; justify-content: space-between; gap: 14px; width: 100%; min-height: 40px; text-align: left; color: var(--soft); }
  li button:hover { color: var(--ink); }
  li [aria-pressed='true'] { color: var(--ink); font-weight: 600; text-decoration: underline; text-underline-offset: 6px; }
  small { font-size: 13px; color: var(--mute); font-weight: 400; }
  h3 { font-size: 14px; font-weight: 500; }
  .commands li { display: flex; align-items: center; justify-content: space-between; gap: 14px; min-height: 36px; }
  code { font-size: 13px; overflow-wrap: anywhere; color: var(--soft); }
  p { font-size: 14px; }
  @media (pointer: coarse) { li button:not(.link) { min-height: 44px; } }
</style>
