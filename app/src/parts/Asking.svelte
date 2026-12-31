<script lang="ts" module>
  /** What a yes led to, by question. The finished answer is drawn anew, and "Keep the PC on" must not go with the old one. */
  const after = $state<Record<string, { stopping: boolean; image: string }>>({});
</script>
<script lang="ts">
  // Something ORBIT only does after a yes.
  import { api } from '../lib/api';
  import { chat, type Ask } from '../lib/chat.svelte';
  import { device } from '../lib/device.svelte';
  import { inbox } from '../lib/mail.svelte';
  import { view } from '../lib/view.svelte';
  import Sure from './Sure.svelte';
  let { ask }: { ask: Ask } = $props();
  let busy = $state(false);
  const yes = $derived(ask.kind === 'mail' ? 'Send' : /^(Delete|Forget)\b/.test(ask.text ?? '') ? ask.text!.split(' ')[0] : 'Yes');

  async function decide(answer: boolean, always = false) {
    busy = true;
    const next = await chat.decide(ask, answer, always);
    after[ask.id] = { stopping: next.cancelPower, image: next.image };
    busy = false;
    return next.taken;
  }
  /** The draft moves to the mail screen. The question is closed, so the old text cannot go out as well. */
  async function change() {
    const draft = ask.draft!;
    if (!(await decide(false))) return;
    inbox.write({ to: draft.to, subject: draft.subject, text: draft.text, account: draft.account ?? null, reply_to: draft.reply_to ?? null });
    view.go('mail', 'new');
  }
  async function stopPower() {
    after[ask.id].stopping = false;
    try { await api('/api/pc/cancel-power', {}); } catch (error) { chat.problem = String(error instanceof Error ? error.message : error); }
  }
</script>

<section aria-label="ORBIT asks">
  {#if ask.draft}
    <dl><dt>To</dt><dd>{ask.draft.to}</dd><dt>From</dt><dd>{ask.draft.from}</dd><dt>Subject</dt><dd>{ask.draft.subject}</dd></dl>
    <p class="mail">{ask.draft.text}</p>
  {:else}<p>{ask.text}</p>{/if}
  {#if ask.state === 'open'}
    <div><button class="b main" disabled={busy} onclick={() => decide(true)}>{yes}</button>{#if ask.always && !device.remote}<button class="b" disabled={busy} title="This command then runs in this project without asking" onclick={() => decide(true, true)}>Always here</button>{/if}<button class="b" disabled={busy} onclick={() => decide(false)}>{ask.kind === 'mail' ? 'Don’t send' : 'No'}</button>{#if ask.draft && inbox.full}<Sure what="this mail" word="Change" yes="Throw it away and change this one" ask={`You have an unfinished mail${inbox.writing!.to ? ` to ${inbox.writing!.to}` : ''}.`} box off={busy || inbox.busy} onyes={change} />{:else if ask.draft}<button class="b" disabled={busy || inbox.busy} onclick={change}>Change</button>{/if}</div>
  {:else if ask.state === 'gone'}<p class="quiet">This question is no longer open. Ask again if you still want it.</p>{/if}
  {#if after[ask.id]?.stopping}<button class="b" onclick={stopPower}>Keep the PC on</button>{/if}
  {#if after[ask.id]?.image}<a href={after[ask.id].image} target="_blank" rel="noopener"><img src={after[ask.id].image} alt="Screenshot of the PC"></a>{/if}
</section>

<style>
  section { display: grid; gap: 14px; padding: 16px 18px; border: 1px solid var(--edge); background: rgba(0, 0, 0, .6); }
  p { overflow-wrap: anywhere; font-weight: 500; white-space: pre-wrap; max-height: 50vh; overflow: auto; }
  .quiet, .mail { font-weight: 400; }
  .mail { white-space: pre-wrap; line-height: 1.6; max-height: 50vh; overflow: auto; }
  dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 16px; margin: 0; }
  dt { color: var(--mute); }
  dd { margin: 0; overflow-wrap: anywhere; }
  div { display: flex; flex-wrap: wrap; gap: 12px; }
  img { width: 100%; }
</style>
