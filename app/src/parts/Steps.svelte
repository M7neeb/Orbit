<script lang="ts">
  // What ORBIT did for this answer, one line each. A line opens to show what came back.
  import type { Step } from '../lib/chat.svelte';
  import Icon from './Icon.svelte';
  let { steps }: { steps: Step[] } = $props();
  const icon = { done: 'done', failed: 'close', asked: 'ask', running: null } as const;
  const said = { done: 'done', failed: 'did not work', asked: 'waiting for you', running: 'working' };
</script>

<ul aria-label="Steps">
  {#each steps as step (step.id)}
    <li class={step.state}>
      <details>
        <summary>{#if icon[step.state]}<Icon name={icon[step.state]!} />{:else}<i></i>{/if}<span>{step.label}</span><span class="sr">, {said[step.state]}</span></summary>
        {#if step.detail}<pre>{step.detail}</pre>{/if}
      </details>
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
  @keyframes turn { to { transform: rotate(1turn); } }
  pre { margin: 0 0 12px 27px; max-height: 260px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; font-size: 14px; color: var(--mute); }
  img { display: block; width: 100%; margin: 4px 0 14px; border: 1px solid var(--line); }
  @media (pointer: coarse) { summary { min-height: 44px; } }
</style>
