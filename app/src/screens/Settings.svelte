<script lang="ts" module>
  import type { Component } from 'svelte';
  import Accounts from '../settings/Accounts.svelte';
  import Backup from '../settings/Backup.svelte';
  import Brain from '../settings/Brain.svelte';
  import Internet from '../settings/Internet.svelte';
  import Memory from '../settings/Memory.svelte';
  import Model from '../settings/Model.svelte';
  import Reminders from '../settings/Reminders.svelte';
  import Phone from '../settings/Phone.svelte';
  import SelfDev from '../settings/SelfDev.svelte';
  import Skills from '../settings/Skills.svelte';
  import Telegram from '../settings/Telegram.svelte';
  import Timetable from '../settings/Timetable.svelte';
  import Updates from '../settings/Updates.svelte';

  // Accounts, keys and the model are the PC's business; a phone may look elsewhere only.
  type Part = { id: string; name: string; what: string; part: Component; pc: boolean };
  const GROUPS: { name: string; parts: Part[] }[] = [
    { name: 'ORBIT', parts: [
      { id: 'model', name: 'Model', what: 'Which AI answers, and its context size', part: Model, pc: true },
      { id: 'memory', name: 'Memory', what: 'What ORBIT learns about you', part: Memory, pc: false },
      { id: 'skills', name: 'Skills', what: 'Instructions for special jobs', part: Skills, pc: false },
      { id: 'reminders', name: 'Reminders', what: 'When and how early', part: Reminders, pc: false },
      { id: 'brain', name: 'Brain', what: 'How it is drawn here', part: Brain, pc: false },
    ] },
    { name: 'Connections', parts: [
      { id: 'mail', name: 'Mail and calendars', what: 'iCloud, Gmail and others', part: Accounts, pc: true },
      { id: 'timetable', name: 'Timetable', what: 'Your lessons from WebUntis', part: Timetable, pc: false },
      { id: 'internet', name: 'Internet', what: 'Web search and weather', part: Internet, pc: true },
      { id: 'phone', name: 'Phone', what: 'ORBIT on your phone', part: Phone, pc: false },
      { id: 'telegram', name: 'Telegram', what: 'ORBIT in your messenger', part: Telegram, pc: true },
    ] },
    { name: 'Upkeep', parts: [
      { id: 'backup', name: 'Backup', what: 'Copies of everything', part: Backup, pc: false },
      { id: 'updates', name: 'Updates', what: 'New versions of ORBIT', part: Updates, pc: false },
      { id: 'development', name: 'Self-development', what: 'ORBIT improves its own code', part: SelfDev, pc: false },
    ] },
  ];
  export const PARTS = GROUPS.flatMap((g) => g.parts);
</script>
<script lang="ts">
  import { untrack } from 'svelte';
  import { chat } from '../lib/chat.svelte';
  import { device } from '../lib/device.svelte';
  import { view } from '../lib/view.svelte';
  import Icon from '../parts/Icon.svelte';
  import Work from '../parts/Work.svelte';

  let { first = false }: { first?: boolean } = $props();
  let width = $state(innerWidth);
  const open = $derived(PARTS.find((p) => p.id === view.item) ?? (width > 1100 ? PARTS[0] : null));
  $effect(() => {
    const item = view.item;
    untrack(() => { if (item !== null && !PARTS.some((p) => p.id === item)) view.go('settings', null, true); });
  });
</script>

<svelte:window bind:innerWidth={width} />

<Work title="Settings" fixed>
  <div class={['two', { open: view.item }]}>
    <div class="list">
      {#each GROUPS as g (g.name)}
        <h3>{g.name}</h3>
        <ul>{#each g.parts as p (p.id)}<li><button aria-current={open?.id === p.id ? 'true' : undefined} onclick={() => view.go('settings', p.id)}><b>{p.name}</b><small>{p.what}</small></button></li>{/each}</ul>
      {/each}
    </div>
    <div class="paper">
      {#if open}
        <button class="back" onclick={() => view.go('settings')}><Icon name="left" />All settings</button>
        {#if first && open.id === 'model'}
          <h2>Welcome to ORBIT</h2>
          <p>ORBIT runs on this PC. What you write stays here, unless you choose a model on the internet. It needs a model that answers you. Pick a program and a model below.</p>
          {#if chat.model}<p role="status">{chat.model} is ready. <button class="b main" onclick={() => view.go('brain')}>Ask something</button></p>{/if}
        {:else}<h2>{open.name}</h2>{/if}
        {#if open.pc && device.remote === null}<p class="quiet wait">Loading</p>
        {:else if open.pc && device.remote}<p class="quiet">You can only change this at the PC. It holds your accounts and keys.</p>
        {:else}{#key open.id}<open.part />{/key}{/if}
        {#if first && open.id === 'model'}<p class="quiet">Your phone, mail, calendars and a backup can wait. They are in the list of settings whenever you want them.</p>{/if}
      {/if}
    </div>
  </div>
</Work>

<style>
  .two { display: grid; grid-template-columns: 260px minmax(0, 1fr); gap: 44px; height: 100%; }
  ul { list-style: none; margin: 0; padding: 0; }
  .list { overflow-y: auto; padding: 0 8px 24px 0; }
  .list h3 { font-size: 14px; font-weight: 500; color: var(--mute); padding: 26px 0 4px; }
  .list h3:first-child { padding-top: 8px; }
  .list li { border-bottom: 1px solid var(--line); }
  .list button { display: grid; width: 100%; text-align: left; padding: 9px 0; }
  .list b { font-weight: 500; color: var(--soft); justify-self: start; }
  .list small { color: var(--mute); font-size: 14px; }
  .list button:hover b, .list [aria-current] b { color: var(--ink); text-decoration: underline; text-underline-offset: 5px; text-decoration-thickness: 1px; }
  .paper { min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 12px 40px 0; }
  .paper > :global(*) { max-width: 620px; }
  .paper > :global(* + *) { margin-top: 24px; }
  .two .paper > h2 { margin-top: 0; }
  .paper > :global([role='status']:empty) { display: none; }
  .paper > :global(.switch + .switch) { margin-top: 0; }
  h2 { font-size: 20px; font-weight: 500; line-height: 1.3; padding-top: 6px; }
  .paper :global(h3), .paper :global(legend) { font-size: 16px; font-weight: 500; padding: 0; }
  .paper :global(section) { display: grid; gap: 10px; justify-items: start; }
  .paper :global(section > ul), .paper :global(section > .in) { width: 100%; }
  .paper :global(ul) { list-style: none; margin: 0; padding: 0; }
  .paper :global(fieldset) { border: 0; padding: 0; margin-inline: 0; }
  .paper :global(.in.short) { max-width: 260px; }
  p .b { margin-left: 14px; }
  .back { display: none; align-items: center; gap: 9px; height: 44px; color: var(--mute); font-weight: 500; }
  @media (max-width: 1100px) {
    .two { grid-template-columns: minmax(0, 1fr); }
    .paper { display: none; }
    .two.open .list { display: none; }
    .two.open .paper { display: block; }
    .back { display: flex; }
    .two .paper > h2 { margin-top: 6px; }
  }
  @media (max-width: 760px) { .list, .paper { padding-right: 0; } }
</style>
