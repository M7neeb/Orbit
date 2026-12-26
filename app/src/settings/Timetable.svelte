<script lang="ts">
  import { untrack } from 'svelte';
  import { device } from '../lib/device.svelte';
  import { plan } from '../lib/plan.svelte';
  import { Setting } from '../lib/setting.svelte';
  import Sure from '../parts/Sure.svelte';

  type Untis = { set_up: boolean; server: string | null; school: string | null; user: string | null; who: string | null; children: { id: number; name: string }[]; child: number | null; last_at: string | null; problem: string | null; fetched?: boolean };
  const untis = new Setting<Untis>('/api/untis');
  const blank = () => ({ qr: '', server: '', school: '', user: '', key: '', password: '' });
  let form = $state(blank());
  let byHand = $state(false);
  $effect(() => { untrack(() => void untis.load()); });

  async function send(body: unknown, note = '') {
    const done = await untis.change('/api/untis', body, { whole: true, note });
    if (done) void plan.load();
    return done;
  }
  async function connect(e: SubmitEvent) {
    e.preventDefault();
    const { qr, server, school, user, key, password } = form;
    const body = byHand ? { server: server.trim(), school: school.trim(), user: user.trim(), ...(key.trim() ? { key: key.trim() } : { password }) } : { qr: qr.trim() };
    if (await send(body, 'Connected. Your lessons are in the calendar.')) [form, byHand] = [blank(), false];
  }
  async function refresh() {
    if (!(await untis.change('/api/untis/refresh', {}, { whole: true }))) return;
    void plan.load();
    if (!untis.data!.problem) untis.note = untis.data!.fetched ? 'Up to date.' : 'ORBIT read it less than a minute ago. Try again shortly.';
  }
</script>

{#if untis.waiting || device.remote === null}<p class="quiet wait">Loading</p>
{:else if untis.data}
  {const u = $derived(untis.data)}
  {#if u.set_up}
    <section>
      <h3>{u.who || u.user}</h3>
      <p class="quiet">{u.school}{u.last_at ? `, last read ${new Date(u.last_at).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}` : ''}</p>
      {#if u.problem}<p class="bad">{u.problem}</p>{/if}
      <div class="row"><button class="b" disabled={untis.busy} onclick={refresh}>{untis.busy ? 'Asking WebUntis' : 'Read it again'}</button>{#if !device.remote}<Sure what="WebUntis" word="Disconnect" ask="Disconnect and take the lessons out of the calendar?" onyes={async () => { if (await untis.change('/api/untis', undefined, { method: 'DELETE', whole: true })) void plan.load(); }} />{/if}</div>
    </section>
    {#if u.children.length > 1}
      {#key untis.refused}<label class="edit">Whose timetable<select class="in short" disabled={untis.busy || device.remote} value={u.child ?? u.children.find((c) => c.name === u.who)?.id} onchange={(e) => send({ child: +e.currentTarget.value })}>{#each u.children as c (c.id)}<option value={c.id}>{c.name}</option>{/each}</select></label>{/key}
    {/if}
  {:else if device.remote}<p class="quiet">Not connected. You can set it up at the PC.</p>
  {:else}
    <p class="quiet">Your lessons, room changes and cancelled hours appear in the calendar. ORBIT talks to your school’s WebUntis server; Windows keeps the key encrypted.</p>
    <form class="edit" onsubmit={connect}>
      {#if byHand}
        <div class="pair"><label>Server<input class="in" bind:value={form.server} required placeholder="school.webuntis.com" autocomplete="off" spellcheck="false"></label><label>School<input class="in" bind:value={form.school} required autocomplete="off" spellcheck="false"></label></div>
        <label>User name<input class="in" bind:value={form.user} required autocomplete="off" spellcheck="false"></label>
        <label>Key<input class="in" type="password" bind:value={form.key} required={!form.password} autocomplete="off"></label>
        <label>Or your password<input class="in" type="password" bind:value={form.password} required={!form.key.trim()} autocomplete="off"></label>
      {:else}
        <p>In WebUntis on the web, open your profile, then Freigaben, and show the QR code for Untis Mobile. Read it with any QR scanner and paste its text here.</p>
        <label>Text of the QR code<input class="in" type="password" bind:value={form.qr} required placeholder="untis://setschool?…" autocomplete="off" spellcheck="false"></label>
      {/if}
      <div class="row"><button class="b main" disabled={untis.busy}>{untis.busy ? 'Connecting' : 'Connect'}</button><button type="button" class="link" onclick={() => { byHand = !byHand; untis.problem = ''; }}>{byHand ? 'Use the QR code' : 'Type it in by hand'}</button></div>
    </form>
  {/if}
{/if}
<p role="status">{untis.note}</p>
{#if untis.problem}<p class="bad" role="alert">{untis.problem}</p>{/if}

<style>
  label.edit { gap: 5px; color: var(--soft); font-size: 14px; }
</style>
