<script lang="ts">
  // What ORBIT may look into in this chat.
  import { untrack } from 'svelte';
  import { brains, KINDS, named, type Folder, type Mind } from '../lib/brains.svelte';
  import { chat } from '../lib/chat.svelte';
  import { view } from '../lib/view.svelte';
  import Switch from './Switch.svelte';

  $effect(() => { chat.changed; untrack(() => void brains.load()); });
  const all = $derived(brains.data?.brains ?? []);
  const sees = $derived(chat.sees ?? brains.data?.usual ?? null);
  // Without a brain there is nothing to choose, so the line stays away.
  const shown = $derived(sees !== null && (all.length > 0 || !sees.own || chat.choosing));
  const minds = $derived((brains.data?.minds ?? []).map((m) => ({ ...m, own: all.filter((b) => b.mind === m.id) })).filter((m) => m.own.length));
  const set = (ids: number[], on: boolean) => chat.setSees({ ...sees!, brains: [...sees!.brains.filter((b) => !ids.includes(b)), ...(on ? ids : [])] });
  const stays = (m: Mind) => (chat.pick ? chat.pick.online : brains.data!.online) && m.offline ? 'Stays on this PC, so the online model does not get it' : null;
  const what = (m: Mind, own: Folder[]) =>
    own.find((b) => b.problem)?.problem ?? stays(m) ?? (own.length === 1 ? KINDS[own[0].kind] : `${own.length} folders`);
  function connect() {
    chat.choosing = false;
    view.go('memory');
  }
</script>

<svelte:window onkeydown={(e) => { if (e.key === 'Escape' && chat.choosing) chat.choosing = false; }} />

{#if shown && sees}
  {#if chat.choosing}
    <div class="choose" role="group" aria-label="What ORBIT can see in this chat">
      <Switch label="Your memory" what="Facts about you and old chats" on={sees.own} onset={(own) => chat.setSees({ ...sees, own })} />
      {#each minds as m (m.id)}
        <Switch label={m.name} what={what(m, m.own)} on={m.own.some((b) => sees.brains.includes(b.id))} onset={(on) => set(m.own.map((b) => b.id), on)} />
        {#if m.own.length > 1 && m.own.some((b) => sees.brains.includes(b.id))}<div class="parts">{#each m.own as b (b.id)}<Switch label={b.name} what={KINDS[b.kind]} on={sees.brains.includes(b.id)} onset={(on) => set([b.id], on)} />{/each}</div>{/if}
      {/each}
      <button class="link" onclick={connect}>{all.length ? 'Brains and repos' : 'Connect a brain or repo'}</button>
    </div>
  {/if}
  <button type="button" class="line" aria-expanded={chat.choosing} onclick={() => { chat.choosing = !chat.choosing; }}><span>Sees {named(sees, all, minds)}</span><b>{chat.choosing ? 'Done' : 'Change'}</b></button>
{/if}

<style>
  .choose { flex: 0 0 100%; min-width: 0; max-height: min(340px, 44dvh); overflow-y: auto; border: 1px solid #4a525b; background: #000; padding: 0 14px 4px; }
  .parts { padding-left: 20px; }
  .choose .link { min-height: 44px; }
  .line { flex: 1; min-width: 0; display: flex; align-items: center; gap: 14px; justify-content: space-between; width: 100%; min-height: 28px; text-align: left; font-size: 14px; color: var(--mute); }
  .line span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .line b { flex: none; font-weight: 500; color: var(--soft); }
  .line:hover b { color: var(--ink); }
  @media (pointer: coarse) { .line { min-height: 44px; align-items: center; } }
</style>
