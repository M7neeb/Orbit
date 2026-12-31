<script lang="ts">
  import { untrack } from 'svelte';
  import { api } from '../lib/api';
  import { chat } from '../lib/chat.svelte';
  import { shortName } from '../lib/names';
  import { fullness, offers, parse, type Command } from '../lib/commands';
  import type { Skill } from '../lib/skills';
  import { view } from '../lib/view.svelte';
  import { brains } from '../lib/brains.svelte';
  import Changes from './Changes.svelte';
  import Icon from './Icon.svelte';
  import Meter from './Meter.svelte';
  import Models from './Models.svelte';
  import Pictures from './Pictures.svelte';
  import Project from './Project.svelte';
  import Sees from './Sees.svelte';
  let { onsend }: { onsend: () => void } = $props();
  let box: HTMLTextAreaElement;
  let picker: HTMLInputElement;
  let choosing = $state(false);
  let picking = $state(false);
  const model = $derived(chat.pick?.name ?? chat.model ?? null);
  const web = $derived(chat.webUsually && (chat.web ?? true));
  const project = $derived(brains.data?.brains.find((b) => b.id === chat.project));
  const ready = $derived(chat.adding === 0 && (chat.draft.trim() !== '' || chat.files.length > 0));
  /** How full the chat is, once there is an answer. */
  const full = $derived.by(() => { const s = chat.lastAnswer?.stats; return s?.context && s.prompt_tokens ? Math.min(100, Math.round(((s.prompt_tokens + s.output_tokens) / s.context) * 100)) : null; });
  $effect(() => { chat.id; choosing = picking = false; });

  function internet() {
    if (!chat.webUsually) { chat.note = 'The internet is switched off for all chats, in the settings under Internet.'; return; }
    chat.setWeb(!web);
    chat.note = web ? 'ORBIT may use the internet in this chat.' : 'ORBIT stays off the internet in this chat.';
  }
  function add(list: FileList | null | undefined) {
    if (list?.length) void chat.add([...list]);
  }
  function paste(e: ClipboardEvent) {
    const files = e.clipboardData?.files;
    if (!files?.length) return;
    // Copied from Word or a table there is a picture of the text as well. The text is meant.
    if (e.clipboardData!.types.includes('text/plain')) return;
    e.preventDefault();
    add(files);
  }
  let over = $state(false);
  const carries = (e: DragEvent) => e.dataTransfer?.types.includes('Files') ?? false;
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
    else if (name === 'model') { choosing = false; picking = true; }
    else if (name === 'brains') chat.choosing = true;
    else if (name === 'project') { picking = false; choosing = true; }
    else if (name === 'internet') internet();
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
    if (!ready) return;
    onsend();
    if (chat.live) chat.later();
    else void chat.send();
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
  {#if chat.next}
    <div class="next"><span><b>Next:</b> {chat.next.text || `${chat.next.files.length} ${chat.next.files.length === 1 ? 'file' : 'files'}`}</span><button type="button" class="link" onclick={() => { chat.recall(); box.focus(); }}>Change</button></div>
  {/if}
  <Changes />
  {#if choosing}<Project onclose={() => { choosing = false; }} />{/if}
  {#if picking}<Models onclose={() => { picking = false; }} />{/if}
  {#if !open.length && !choosing && !picking}
    <div class="above">
      <Sees />
      <button type="button" class="model" aria-label={model ? `Model: ${shortName(model)}` : 'Choose a model'} title={model ?? ''} onclick={() => { chat.choosing = false; picking = true; }}><span>{model ? shortName(model) : 'Choose a model'}</span><Icon name="down" /></button>
    </div>
  {/if}
  <form class={{ over }} onsubmit={(e) => { e.preventDefault(); send(); }}>
    {#if chat.files.length || chat.adding}
      <div class="files">{#if chat.files.length}<Pictures files={chat.files} onremove={(id) => chat.takeOut(id)} />{/if}{#if chat.adding}<p class="note wait" role="status">Adding</p>{/if}</div>
    {/if}
    <textarea bind:this={box} bind:value={chat.draft} onkeydown={key} onpaste={paste} rows="1" placeholder={chat.live ? 'Write the next message' : project ? `What should change in ${project.name}?` : narrow ? 'Ask ORBIT' : 'Ask ORBIT, or / for commands'} aria-label="Your message"
      aria-autocomplete="list" aria-controls={open.length ? 'commands' : undefined} aria-activedescendant={open.length ? `command-${at}` : undefined}></textarea>
    <div class="tools">
      <input bind:this={picker} type="file" multiple hidden accept="image/*,text/*,.md,.csv,.json,.yaml,.yml,.toml,.xml,.log,.py,.js,.ts,.tsx,.jsx,.svelte,.vue,.swift,.kt,.java,.c,.h,.cpp,.cs,.go,.rs,.rb,.php,.sh,.ps1,.sql,.gd" onchange={() => { add(picker.files); picker.value = ''; }}>
      <button type="button" title="Add photos or files. You can also paste or drop them here." aria-label="Add photos or files" onclick={() => picker.click()}><Icon name="photo" /></button>
      <button type="button" aria-pressed={web} title={web ? 'ORBIT may use the internet in this chat' : 'ORBIT stays off the internet in this chat'} aria-label="Internet" onclick={internet}><Icon name="web" /><span>{web ? 'Internet' : 'Offline'}</span></button>
      <button type="button" class="think" aria-pressed={chat.think} title="Let the model think first. Slower, better for hard questions." onclick={() => chat.setThink(!chat.think)}>Think</button>
      <button type="button" class="work" aria-expanded={choosing} aria-label={project ? `Project ${project.name}` : 'Project'} title="Choose the repo to work on" onclick={() => { picking = false; choosing = !choosing; }}><Icon name="code" /><span>{project?.name ?? 'Project'}</span></button>
      <span class="right">
      {#if full !== null}<button type="button" class="full" title={fullness(chat.lastAnswer?.stats)} aria-label={`This chat is ${full}% full`} onclick={() => { chat.note = fullness(chat.lastAnswer?.stats); }}>{full}%</button>{/if}
      {#if chat.live}<button type="button" class="go stop" disabled={chat.live.stopping} onclick={() => chat.stop()}>Stop</button>{/if}
      {#if !chat.live || ready}<button class="go" disabled={!ready}>{chat.live ? 'Send next' : chat.editing !== null ? 'Resend' : 'Ask'}</button>{/if}
      </span>
    </div>
  </form>
</div>
<svelte:window ondragover={(e) => { if (carries(e)) { e.preventDefault(); over = true; } }} ondragleave={(e) => { if (!e.relatedTarget) over = false; }} ondrop={(e) => { if (carries(e)) { e.preventDefault(); over = false; add(e.dataTransfer?.files); } }} />

<style>
  .composer { display: grid; gap: 10px; }
  form { display: grid; border: 1px solid #4a525b; background: rgba(0, 0, 0, .86); }
  form:focus-within { border-color: #aab3bc; }
  form.over { border-color: var(--good); outline: 1px solid var(--good); }
  .above { display: flex; flex-wrap: wrap; align-items: center; gap: 0 18px; min-height: 28px; }
  .model { order: -1; flex: none; display: flex; align-items: center; gap: 7px; max-width: 58%; min-height: 28px; font-size: 14px; font-weight: 500; color: var(--ink); }
  .model span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .model :global(svg) { flex: none; width: 13px; height: 13px; color: var(--mute); }
  .model:hover span { text-decoration: underline; text-underline-offset: 5px; }
  .files { padding: 12px 14px 2px; display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
  textarea { width: 100%; resize: none; outline: 0; font-size: 16px; line-height: 24px; padding: 13px 16px 7px; min-height: 44px; }
  .tools { display: flex; align-items: center; gap: 2px; padding: 0 5px 5px; }
  .tools button:not(.go) { display: flex; align-items: center; gap: 7px; height: 40px; min-width: 40px; justify-content: center; padding: 0 10px; color: var(--mute); font-size: 14px; font-weight: 500; }
  .tools button:not(.go):hover, .tools [aria-pressed='true']:not(.go), .tools [aria-expanded='true'] { color: var(--ink); }
  .tools :global(svg) { width: 18px; height: 18px; flex: none; }
  .think[aria-pressed='true'] { text-decoration: underline; text-underline-offset: 6px; text-decoration-thickness: 1.5px; }
  .work { min-width: 0; }
  .work span { max-width: 130px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .right { margin-left: auto; display: flex; align-items: center; gap: 6px; flex: none; }
  .full { font-variant-numeric: tabular-nums; }
  .go { height: 40px; min-width: 76px; padding: 0 16px; background: #fff; color: #000; font-weight: 600; }
  .go:disabled { background: #2b3138; color: var(--mute); opacity: 1; }
  .go.stop { background: none; color: var(--ink); border: 1px solid var(--edge); }
  .next { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 0 14px; min-height: 42px; border: 1px dashed var(--edge); font-size: 14px; color: var(--soft); background: rgba(0, 0, 0, .8); }
  .next span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .next b { font-weight: 500; color: var(--mute); }
  ul { list-style: none; margin: 0; padding: 0; max-height: min(300px, 40dvh); overflow-y: auto; border: 1px solid #4a525b; background: #000; }
  li { display: flex; align-items: baseline; gap: 16px; padding: 9px 14px; cursor: pointer; }
  li b { flex: none; min-width: 84px; font-weight: 600; }
  li span { color: var(--soft); font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  li:hover { background: #14181c; }
  li[aria-selected='true'] { background: #22282e; }
  .note { font-size: 14px; color: var(--soft); }
  .note button { margin-left: 8px; text-decoration: underline; text-underline-offset: 4px; }
  p.bad { font-size: 14px; text-shadow: 0 1px 6px #000; }
  @media (pointer: coarse) { li, .model { min-height: 44px; } .tools button:not(.go), .go { height: 44px; min-width: 44px; } }
  @media (max-width: 760px) {
    .tools button:not(.go) { padding: 0 8px; }
    .tools button span { display: none; }
    .work[aria-label^='Project '] span { display: block; max-width: 74px; }
    .go { min-width: 66px; padding: 0 12px; }
  }
</style>
