<script lang="ts">
  import { untrack } from 'svelte';
  import { api } from '../lib/api';
  import { chat } from '../lib/chat.svelte';
  import { fullness, offers, parse, type Command } from '../lib/commands';
  import type { Skill } from '../lib/skills';
  import { view } from '../lib/view.svelte';
  import Meter from './Meter.svelte';
  import Sees from './Sees.svelte';
  let { onsend }: { onsend: () => void } = $props();
  let box: HTMLTextAreaElement;
  const narrow = matchMedia('(max-width: 760px)').matches;
  const touch = matchMedia('(pointer: coarse)').matches;

  let skills = $state.raw<Command[]>([]);
  let asked = false;
  let at = $state(0);
  /** Closed with Escape until something else is typed. */
  let closed = $state('');
  const open = $derived(chat.editing === null && chat.draft !== closed ? offers(chat.draft, skills) : []);
  $effect(() => { chat.draft; at = 0; });
  const writing = $derived(chat.draft.trim() !== '' && !chat.draft.startsWith('/'));
  $effect(() => { if (writing) untrack(() => chat.warm()); });
  $effect(() => {
    if (!chat.draft.startsWith('/') || asked) return;
    asked = true;
    // Without them the commands still work.
    api<{ skills: Skill[] }>('/api/skills').then((d) => { skills = d.skills.filter((s) => s.enabled).map((s) => ({ name: s.name, what: s.description, more: 'what to do' })); }, () => { asked = false; });
  });
  $effect(() => { document.getElementById(`command-${at}`)?.scrollIntoView({ block: 'nearest' }); });

  $effect(() => {
    chat.draft;
    box.style.height = 'auto';
    box.style.height = Math.min(box.scrollHeight, 180) + 'px';
  });
  $effect(() => { if (chat.editing !== null) box.focus(); });

  function run({ name }: Command, rest: string) {
    chat.draft = chat.problem = chat.note = '';
    if (name === 'compact') void chat.compact(rest);
    else if (name === 'new') { chat.fresh(); view.go('chat', null); }
    else if (name === 'model') view.go('settings', 'model');
    else if (name === 'brains') chat.choosing = true;
    else if (name === 'context') chat.note = fullness(chat.lastAnswer?.stats);
    else if (name === 'think') {
      chat.setThink(!chat.think);
      chat.note = chat.think ? 'The model thinks first in this chat.' : 'The model answers right away in this chat.';
    } else if (name === 'retry') {
      const last = chat.messages.at(-1);
      if (last?.role === 'assistant' && !last.summary) void chat.retry(last.id);
      else chat.note = 'There is no answer to write again.';
    } else if (name === 'rename') {
      if (!rest) chat.note = 'Write the new name behind it, for example /rename Holiday.';
      else if (!chat.messages.length) chat.note = 'This chat is still empty.';
      else void chat.rename(chat.id, rest.slice(0, 120));
    }
  }
  /** Compact is complete as it is; the others that take more wait for it. */
  function pick(c: Command) {
    if (c.more && c.name !== 'compact') { chat.draft = `/${c.name} `; box.focus(); }
    else if (!chat.live || c.always) run(c, '');
    else chat.note = 'ORBIT is still answering.';
  }

  function send() {
    const found = chat.editing === null ? parse(chat.draft) : null;
    if (found) {
      if (!chat.live || found.command.always) run(found.command, found.rest);
      else chat.note = 'ORBIT is still answering.';
      return;
    }
    if (!chat.draft.trim() || chat.live) return;
    onsend();
    void chat.send();
  }
  function key(e: KeyboardEvent) {
    if (open.length && !e.isComposing) {
      const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step) at = (at + step + open.length) % open.length;
      else if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) pick(open[at]);
      else if (e.key === 'Escape') { closed = chat.draft; e.stopPropagation(); }
      if (step || ['Tab', 'Enter', 'Escape'].includes(e.key)) { e.preventDefault(); return; }
    }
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
  {#if chat.note}<p class="note" role="status">{chat.note}</p>{/if}
  {#if open.length}
    <ul id="commands" role="listbox" aria-label="Commands">
      {#each open as c, i (c.name)}
        <!-- The keys are handled in the message box, which keeps the focus. -->
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <li id="command-{i}" role="option" aria-selected={i === at} onpointerdown={(e) => e.preventDefault()} onclick={() => pick(c)}><b>/{c.name}</b><span>{c.what}</span></li>
      {/each}
    </ul>
  {/if}
  {#if chat.editing !== null}
    <p class="note">Everything after this message will be replaced. <button class="link" onclick={() => chat.cancelEdit()}>Cancel</button></p>
  {/if}
  {#if !open.length}<Sees />{/if}
  <form onsubmit={(e) => { e.preventDefault(); send(); }}>
    <textarea bind:this={box} bind:value={chat.draft} onkeydown={key} rows="1" placeholder={narrow ? 'Ask ORBIT' : 'Ask ORBIT, or / for commands'} aria-label="Your message"
      aria-autocomplete="list" aria-controls={open.length ? 'commands' : undefined} aria-activedescendant={open.length ? `command-${at}` : undefined}></textarea>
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
  ul { list-style: none; margin: 0; padding: 0; max-height: min(300px, 40dvh); overflow-y: auto; border: 1px solid #4a525b; background: #000; }
  li { display: flex; align-items: baseline; gap: 16px; padding: 9px 14px; cursor: pointer; }
  li b { flex: none; min-width: 84px; font-weight: 600; }
  li span { color: var(--soft); font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  li:hover { background: #14181c; }
  li[aria-selected='true'] { background: #22282e; }
  @media (pointer: coarse) { li { min-height: 44px; } }
  .note { font-size: 14px; color: var(--soft); }
  .note button { margin-left: 8px; text-decoration: underline; text-underline-offset: 4px; }
  p.bad { font-size: 14px; text-shadow: 0 1px 6px #000; }
</style>
