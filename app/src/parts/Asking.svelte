<script lang="ts">
  // Something ORBIT only does after a yes.
  import { api } from '../lib/api';
  import { chat, type Ask } from '../lib/chat.svelte';
  let { ask }: { ask: Ask } = $props();
  let busy = $state(false);
  let stopping = $state(false);
  let image = $state('');
  const yes = $derived(ask.kind === 'mail' ? 'Send' : /^(Delete|Forget)\b/.test(ask.text ?? '') ? ask.text!.split(' ')[0] : 'Yes');

  async function decide(answer: boolean) {
    busy = true;
    const next = await chat.decide(ask, answer);
    [stopping, image, busy] = [next.cancelPower, next.image, false];
  }
  async function stopPower() {
    stopping = false;
    try { await api('/api/pc/cancel-power', {}); } catch (error) { chat.problem = String(error instanceof Error ? error.message : error); }
  }
</script>

<section aria-label="ORBIT asks">
  {#if ask.draft}
    <dl><dt>To</dt><dd>{ask.draft.to}</dd><dt>From</dt><dd>{ask.draft.from}</dd><dt>Subject</dt><dd>{ask.draft.subject}</dd></dl>
    <p class="mail">{ask.draft.text}</p>
  {:else}<p>{ask.text}</p>{/if}
  {#if ask.state === 'open'}
    <div><button class="b main" disabled={busy} onclick={() => decide(true)}>{yes}</button><button class="b" disabled={busy} onclick={() => decide(false)}>{ask.kind === 'mail' ? 'Don’t send' : 'No'}</button></div>
  {:else if ask.state === 'gone'}<p class="quiet">This question is no longer open. Ask again if you still want it.</p>{/if}
  {#if stopping}<button class="b" onclick={stopPower}>Keep the PC on</button>{/if}
  {#if image}<a href={image} target="_blank" rel="noopener"><img src={image} alt="Screenshot of the PC"></a>{/if}
</section>

<style>
  section { display: grid; gap: 14px; padding: 16px 18px; border: 1px solid var(--edge); background: rgba(0, 0, 0, .6); }
  p { overflow-wrap: anywhere; font-weight: 500; }
  .quiet, .mail { font-weight: 400; }
  .mail { white-space: pre-wrap; line-height: 1.6; max-height: 50vh; overflow: auto; }
  dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 16px; margin: 0; }
  dt { color: var(--mute); }
  dd { margin: 0; overflow-wrap: anywhere; }
  div { display: flex; gap: 12px; }
  img { width: 100%; }
</style>
