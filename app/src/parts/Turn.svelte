<script lang="ts">
  import { brain } from '../lib/brain/brain.svelte';
  import { lookOf } from '../lib/brain/looks';
  import { chat, type Live, type Message, type Used } from '../lib/chat.svelte';
  import { reader } from '../lib/reader.svelte';
  import { view } from '../lib/view.svelte';
  import Asking from './Asking.svelte';
  import Pictures from './Pictures.svelte';
  import Steps from './Steps.svelte';
  import Text from './Text.svelte';
  let { message = null, live = null, last = false, large = false }: { message?: Message | null; live?: Live | null; last?: boolean; large?: boolean } = $props();
  let copied = $state('');
  let speaking = $state(false);
  /** Windows and the phone bring the voice themselves; nothing is sent anywhere. */
  const voice = 'speechSynthesis' in window;
  function speak() {
    speechSynthesis.cancel();
    if (speaking) { speaking = false; return; }
    const said = new SpeechSynthesisUtterance(text.replace(/```[\s\S]*?```/g, ' ').replace(/[*_#`>|]+/g, ''));
    said.onend = said.onerror = () => { speaking = false; };
    speaking = true;
    speechSynthesis.speak(said);
  }
  $effect(() => () => { if (speaking) speechSynthesis.cancel(); });

  const text = $derived(live ? live.text : message?.content ?? '');
  const thinking = $derived(live ? live.thinking : message?.thinking ?? '');
  const used = $derived<Used[]>(live ? live.used : message?.used ?? []);
  const steps = $derived(live ? live.steps : message?.steps ?? []);
  const asks = $derived(live ? live.asks : message?.asks ?? []);
  const sources = $derived(live ? live.sources : message?.sources ?? []);
  const facts = $derived.by(() => {
    const s = message?.stats;
    if (!s) return '';
    return [s.write_per_s && `${s.write_per_s.toFixed(1)} tokens/s`, s.output_tokens && `${s.output_tokens.toLocaleString('en-GB')} tokens`, `${Math.round(s.seconds)} s`, s.model].filter(Boolean).join(', ');
  });

  /** A note is opened to read. Everything else is shown in the brain. */
  function show(id: string) {
    if (/^notes:b\d+:/.test(id)) return view.go('memory', id.slice(6));
    brain.picked = id;
    brain.scene?.pick(id);
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      copied = 'Copied';
    } catch { copied = 'Copying is blocked'; }
    setTimeout(() => { copied = ''; }, 1500);
  }
</script>

{#if message?.role === 'user'}
  <article class={["mine", { large }]}>
    <h2 class="sr">You</h2>
    {#if message.files?.length}<Pictures files={message.files} />{/if}
    {#if message.content && !(message.files?.length && message.content.startsWith('Look at ') && message.files.every((f) => message.content.includes(f.name)))}<p>{message.content}</p>{/if}
    {#if !chat.live && message.id > 0}<button class="link" onclick={() => chat.edit(message)}>Edit</button>{/if}
  </article>
{:else if message?.summary}
  <details class="summary"><summary>ORBIT goes on from a summary of everything above</summary><Text text={message.content} live={false} /></details>
{:else}
  <article class="answer">
    <h2 class="sr">ORBIT</h2>
    {#if thinking}
      <details><summary>Thoughts</summary><Text text={thinking} live={live !== null} /></details>
    {/if}
    {#if steps.length}<Steps {steps} />{/if}
    {#if text}<Text {text} live={live !== null} />{/if}
    {#each asks as ask (ask.id)}<Asking {ask} />{/each}
    {#if message?.status === 'stopped'}<p class="quiet">You stopped this answer.</p>{/if}
    {#if message?.status === 'failed'}<p class="bad">{message.error ?? 'This answer failed.'}</p>{/if}
    {#if message?.stats?.cut_off}<p class="quiet">The answer reached its length limit. Ask ORBIT to continue.</p>{/if}
    {#if sources.length && text}
      <ol class="sources" aria-label="Sources">{#each sources as s, i (s.url)}<li><a href={s.url} target="_blank" rel="noopener noreferrer" onclick={(e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); reader.go({ url: s.url }); }}><b>{i + 1}</b>{s.title || s.url}</a></li>{/each}</ol>
    {/if}
    {#if used.length}
      <details class="used"><summary>Used {used.length} {used.length === 1 ? 'thing' : 'things'} {used.some((u) => u.id.startsWith('notes:')) ? 'from memory and notes' : 'from memory'}</summary>
        <ul>{#each used as u (u.id)}
          <li><button style:--c={brain.nodes.has(u.id) ? brain.color(u.id) : lookOf(u.id.split(':')[0]).css} onclick={() => show(u.id)}><i></i>{u.title}</button></li>
        {/each}</ul>
      </details>
    {/if}
    {#if message}
      <div class="row">
        {#if text}<button class="link" onclick={copy}>{copied || 'Copy'}</button>{/if}
        {#if text && voice}<button class="link" aria-pressed={speaking} onclick={speak}>{speaking ? 'Stop reading' : 'Read out'}</button>{/if}
        {#if last && !chat.live && (message.stats || message.status !== 'done')}<button class="link" onclick={() => chat.retry(message.id)}>Try again</button>{/if}
        {#if facts}<small>{facts}</small>{/if}
      </div>
    {/if}
  </article>
{/if}

<style>
  .mine { display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; }
  .mine > :global(.files) { width: 100%; justify-content: flex-end; }
  .mine p { font-size: 18px; line-height: 1.4; font-weight: 600; white-space: pre-wrap; overflow-wrap: anywhere; max-width: 60ch; }
  .mine.large p { font-size: 22px; font-weight: 500; line-height: 1.3; max-height: 8em; overflow: auto; }
  .mine button { flex: none; font-size: 14px; opacity: 0; transition: opacity .15s; }
  .mine:hover button, .mine button:focus-visible { opacity: 1; }
  .answer { display: grid; gap: 12px; }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 0 18px; font-size: 14px; }
  small { color: var(--mute); font-size: 14px; }
  details { font-size: 14px; color: var(--mute); }
  summary { cursor: pointer; min-height: 28px; width: fit-content; }
  summary:hover { color: var(--ink); }
  details :global(.text) { font-size: 14px; color: var(--soft); padding: 6px 0 4px; }
  .summary { border-top: 1px solid var(--line); padding-top: 10px; }
  .sources { list-style: none; margin: 0; padding: 0; font-size: 14px; }
  .sources a { display: flex; gap: 12px; padding: 5px 0; color: var(--soft); text-decoration: none; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .sources a:hover { color: var(--ink); text-decoration: underline; text-underline-offset: 3px; }
  .sources b { color: var(--mute); font-weight: 500; min-width: 1.2em; }
  ul { list-style: none; margin: 0; padding: 4px 0 0; }
  li button { display: flex; gap: 10px; align-items: baseline; text-align: left; min-height: 32px; color: var(--soft); }
  li button:hover { color: var(--ink); }
  li i { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--c); }
  @media (pointer: coarse) { .mine button { opacity: 1; } .link { min-height: 44px; } li button { min-height: 44px; align-items: center; } summary { min-height: 40px; align-content: center; } }
</style>
