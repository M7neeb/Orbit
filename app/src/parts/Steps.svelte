<script lang="ts" module>
  /** What came of opening a found file, by search: the finished answer is drawn anew and has to keep it. */
  const opened = $state<Record<string, string>>({});
  /** The same for changes that were taken back. */
  const undone = $state<Record<number, string>>({});
  /** Why one could not be. The button stays, to try again. */
  const refused = $state<Record<number, string>>({});
</script>
<script lang="ts">
  // What ORBIT did for this answer, one line each. A line opens to show what came back.
  import { api, ApiError } from '../lib/api';
  import type { Step } from '../lib/chat.svelte';
  import Diff from './Diff.svelte';
  import Icon from './Icon.svelte';
  let { steps }: { steps: Step[] } = $props();
  const icon = { done: 'done', failed: 'close', asked: 'ask', running: null } as const;
  async function open(step: Step, index: number, name: string) {
    let says = `${name} is opening on the PC.`;
    try {
      await api('/api/pc/open', { search: step.search, index });
    } catch (error) {
      says = error instanceof ApiError && error.status === 404 ? 'This list is old. Ask for the file again.' : error instanceof Error ? error.message : String(error);
    }
    opened[step.search!] = says;
  }
  async function undo(change: number) {
    delete refused[change];
    try {
      undone[change] = (await api<{ response: string }>('/api/pc/undo', { id: change })).response;
    } catch (error) { refused[change] = error instanceof Error ? error.message : String(error); }
  }
  const said = { done: 'done', failed: 'did not work', asked: 'waiting for you', running: 'working' };
</script>

<ul aria-label="Steps">
  {#each steps as step (step.id)}
    <li class={step.state}>
      <details>
        <summary>{#if icon[step.state]}<Icon name={icon[step.state]!} />{:else}<i></i>{/if}<span>{step.label}</span>{#if step.diff !== undefined && (step.added || step.removed)}<b class="plus">+{step.added}</b><b class="minus">−{step.removed}</b>{/if}<span class="sr">, {said[step.state]}</span></summary>
        {#if step.diff}<div class="diff"><Diff diff={step.diff} /></div>{:else if step.detail}<pre>{step.detail}</pre>{/if}
      </details>
      {#if step.undo}<p role="status">{#if undone[step.undo]}{undone[step.undo]}{:else}<button class="link" onclick={() => undo(step.undo!)}>Undo</button>{#if refused[step.undo]} <span class="bad">{refused[step.undo]}</span>{/if}{/if}</p>{/if}
      {#if step.files?.length}
        <ul class="files" aria-label="Files">{#each step.files as f, i (i)}<li><span><b>{f.name}</b><small>{f.folder}</small></span><button class="link" aria-label={`Open ${f.name}`} onclick={() => open(step, i, f.name)}>Open</button></li>{/each}</ul>
        <p role="status">{opened[step.search!] ?? ''}</p>
      {/if}
      {#if step.image}<a href={step.image} target="_blank" rel="noopener"><img src={step.image} alt="Screenshot of the PC"></a>{/if}
    </li>
  {/each}
</ul>

<style>
  ul { list-style: none; margin: 0; padding: 0; }
  li { border-bottom: 1px solid var(--line); }
  summary { display: flex; align-items: center; gap: 11px; min-height: 38px; cursor: pointer; list-style: none; color: var(--soft); }
  summary::-webkit-details-marker { display: none; }
  summary:hover { color: var(--ink); }
  summary span:not(.sr) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  summary :global(svg) { width: 16px; height: 16px; color: var(--good); }
  .failed summary :global(svg) { color: var(--bad); }
  .asked summary :global(svg) { color: #ffd36b; }
  i { flex: none; width: 16px; height: 16px; border: 1.6px solid var(--line); border-top-color: #fff; border-radius: 50%; animation: turn .9s linear infinite; }
  b { font-size: 13px; font-weight: 500; }
  .plus { color: var(--good); }
  .minus { color: #ff9c8f; }
  .diff { margin: 2px 0 14px 27px; }
  @keyframes turn { to { transform: rotate(1turn); } }
  pre { margin: 0 0 12px 27px; max-height: 260px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; font-size: 14px; color: var(--mute); }
  .files { margin: 0 0 8px 27px; }
  .files li { display: flex; justify-content: space-between; align-items: center; gap: 16px; min-height: 48px; }
  .files li:last-child { border-bottom: 0; }
  .files span { display: grid; }
  .files b { font-weight: 500; overflow-wrap: anywhere; }
  .files small { font-size: 14px; color: var(--mute); overflow-wrap: anywhere; }
  .files .link { min-height: 44px; }
  p { margin: 0 0 10px 27px; font-size: 14px; }
  p:empty { display: none; }
  img { display: block; width: 100%; margin: 4px 0 14px; border: 1px solid var(--line); }
  @media (pointer: coarse) { summary { min-height: 44px; } }
</style>
