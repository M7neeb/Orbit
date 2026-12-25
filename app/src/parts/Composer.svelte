<script lang="ts">
  import { chat } from '../lib/chat.svelte';
  import Meter from './Meter.svelte';
  let { onsend }: { onsend: () => void } = $props();
  let box: HTMLTextAreaElement;
  const touch = matchMedia('(pointer: coarse)').matches;

  $effect(() => {
    chat.draft;
    box.style.height = 'auto';
    box.style.height = Math.min(box.scrollHeight, 180) + 'px';
  });
  $effect(() => { if (chat.editing !== null) box.focus(); });

  function send() {
    if (!chat.draft.trim() || chat.live) return;
    onsend();
    void chat.send();
  }
  function key(e: KeyboardEvent) {
    // On a phone the enter key makes a new line, there is a button for sending.
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !touch) {
      e.preventDefault();
      send();
    } else if (e.key === 'Escape' && chat.editing !== null) chat.cancelEdit();
  }
</script>

<div class="composer">
  {#if chat.live}<Meter live={chat.live} />{/if}
  {#if chat.problem}<p class="bad" role="alert">{chat.problem}</p>{/if}
  {#if chat.editing !== null}
    <p class="note">Everything after this message will be replaced. <button class="link" onclick={() => chat.cancelEdit()}>Cancel</button></p>
  {/if}
  <form onsubmit={(e) => { e.preventDefault(); send(); }}>
    <textarea bind:this={box} bind:value={chat.draft} onkeydown={key} rows="1" placeholder="Ask ORBIT" aria-label="Your message"></textarea>
    <button type="button" class="think" aria-pressed={chat.think} title="Let the model think first. Slower, better for hard questions." onclick={() => chat.setThink(!chat.think)}>Think</button>
    {#if chat.live}
      <button type="button" class="go" disabled={chat.live.stopping} onclick={() => chat.stop()}>Stop</button>
    {:else}
      <button class="go" disabled={!chat.draft.trim()}>{chat.editing !== null ? 'Resend' : 'Ask'}</button>
    {/if}
  </form>
</div>

<style>
  .composer { display: grid; gap: 10px; }
  form { display: flex; align-items: flex-end; border: 1px solid #4a525b; background: rgba(0, 0, 0, .8); padding: 5px; }
  form:focus-within { border-color: #fff; }
  textarea { flex: 1; resize: none; outline: 0; font-size: 16px; line-height: 24px; padding: 10px 8px 10px 14px; min-height: 44px; }
  .think { height: 44px; padding: 0 12px; color: var(--mute); font-weight: 500; }
  .think:hover { color: var(--ink); }
  .think[aria-pressed='true'] { color: var(--ink); text-decoration: underline; text-underline-offset: 6px; text-decoration-thickness: 1.5px; }
  .go { height: 44px; min-width: 78px; background: #fff; color: #000; font-weight: 600; }
  .go:disabled { background: #2b3138; color: var(--mute); opacity: 1; }
  .note { font-size: 14px; color: var(--soft); }
  .note button { margin-left: 8px; text-decoration: underline; text-underline-offset: 4px; }
  p.bad { font-size: 14px; text-shadow: 0 1px 6px #000; }
</style>
