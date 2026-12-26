<script lang="ts">
  import { untrack } from 'svelte';
  import type { Account } from '../lib/mail.svelte';
  import { plan } from '../lib/plan.svelte';
  import { Setting } from '../lib/setting.svelte';
  import Sure from '../parts/Sure.svelte';
  import Switch from '../parts/Switch.svelte';

  type Cal = { id: string; name: string; color: string; writable: boolean; source: 'icloud' | 'google' | 'untis'; n?: number; shown: boolean; target: boolean };
  type Calendars = { calendars: Cal[]; target: string | null; problems: Record<string, string> };
  const mail = new Setting<{ accounts: Account[]; telegram: boolean }>('/api/mail/accounts');
  const cals = new Setting<Calendars>('/api/calendars');
  const KINDS: [string, string][] = [['icloud', 'iCloud'], ['gmail', 'Gmail'], ['other', 'Another provider']];
  const SOURCES = { icloud: 'iCloud', google: 'Google', untis: 'WebUntis' };
  const blank = () => ({ kind: 'icloud', address: '', name: '', password: '', apple_id: '', imap_host: '', imap_port: '', smtp_host: '', smtp_port: '' });
  let form = $state(blank());
  let adding = $state(false);
  let google = $state({ name: '', url: '' });
  let googling = $state(false);
  let until = $state(0);

  $effect(() => { untrack(() => { void mail.load(); void cals.load(); }); });
  $effect(() => {
    if (!until) return;
    const timer = setInterval(() => {
      if (Date.now() > until) until = 0;
      else if (!cals.busy) void cals.load();
    }, 2000);
    return () => clearInterval(timer);
  });
  async function add(e: SubmitEvent) {
    e.preventDefault();
    const f = form, other = f.kind === 'other';
    const body = { kind: f.kind, address: f.address.trim(), name: f.name.trim(), password: f.password.trim(), ...(f.kind === 'icloud' && f.apple_id.trim() && { apple_id: f.apple_id.trim() }), ...(other && { imap_host: f.imap_host.trim(), imap_port: +f.imap_port || 993, smtp_host: f.smtp_host.trim(), ...(f.smtp_port && { smtp_port: +f.smtp_port }) }) };
    if (!(await mail.change('/api/mail/accounts', body, { note: 'Connected. The first mails arrive in a moment.' }))) return;
    [form, adding] = [blank(), false];
    // Its calendars are found a little later.
    if (body.kind === 'icloud') until = Date.now() + 45_000;
    await cals.load();
  }
  async function addGoogle(e: SubmitEvent) {
    e.preventDefault();
    if (await cals.change('/api/calendars/google', { name: google.name.trim(), url: google.url.trim() }, { whole: true })) [google, googling] = [{ name: '', url: '' }, false];
  }
  async function set(change: { shown?: Record<string, boolean>; target?: string | null }) {
    const now = cals.data!;
    await cals.change('/api/settings/calendars', { shown: { ...Object.fromEntries(now.calendars.map((c) => [c.id, c.shown])), ...change.shown }, target: change.target === undefined ? now.target : change.target }, { whole: true });
    void plan.load();
  }
</script>

{#if mail.waiting}<p class="quiet wait">Loading</p>{/if}
{#if mail.data}
  <section>
    <h3>Mail accounts</h3>
    <ul>{#each mail.data.accounts as a (a.id)}<li><span><b>{a.address}</b>{#if a.problem}<small class="bad">{a.problem}</small>{/if}</span><Sure what={a.address} word="Remove" ask="Remove it and its mails from ORBIT?" onyes={async () => { await mail.change(`/api/mail/accounts/${a.id}`, undefined, { method: 'DELETE' }); await cals.load(); }} /></li>{:else}<li class="quiet">No account yet. With iCloud, its calendars come along.</li>{/each}</ul>
    {#if !adding}<button class="b" onclick={() => { adding = true; }}>Add an account</button>{/if}
  </section>
  {#if adding}
    <form class="edit" onsubmit={add}>
      <label>Provider<select class="in" bind:value={form.kind}>{#each KINDS as [id, name] (id)}<option value={id}>{name}</option>{/each}</select></label>
      <label>Mail address<input class="in" type="email" bind:value={form.address} required autocomplete="off"></label>
      <label>Your name, as others see it<input class="in" bind:value={form.name} maxlength="100" autocomplete="off"></label>
      {#if form.kind === 'icloud'}<label>Apple Account, if it has a different address<input class="in" type="email" bind:value={form.apple_id} autocomplete="off"></label>{/if}
      {#if form.kind === 'other'}
        <div class="pair"><label>IMAP server<input class="in" bind:value={form.imap_host} required autocomplete="off" spellcheck="false"></label><label>IMAP port<input class="in" type="number" min="1" max="65535" bind:value={form.imap_port} placeholder="993"></label><label>SMTP server<input class="in" bind:value={form.smtp_host} required autocomplete="off" spellcheck="false"></label><label>SMTP port<input class="in" type="number" min="1" max="65535" bind:value={form.smtp_port} placeholder="465"></label></div>
      {/if}
      <label>App password<input class="in" type="password" bind:value={form.password} required minlength="4" autocomplete="off"></label>
      <p class="quiet">{#if form.kind === 'icloud'}Make one at <a href="https://account.apple.com" target="_blank" rel="noopener noreferrer">account.apple.com</a>, under Sign-In and Security.{:else if form.kind === 'gmail'}Make one at <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener noreferrer">myaccount.google.com/apppasswords</a>. Google asks for two-step sign-in first.{:else}Use an app password if your provider has them.{/if} Windows keeps it encrypted.</p>
      <div class="row"><button class="b main" disabled={mail.busy}>{mail.busy ? 'Checking' : 'Connect'}</button><button type="button" class="link" onclick={() => { [form, adding, mail.problem] = [blank(), false, '']; }}>Cancel</button></div>
    </form>
  {/if}
  <Switch label="Mail in Telegram" what="Lets you ask for and answer mails in your Telegram chat with ORBIT. Their text then goes through Telegram." on={mail.data.telegram} off={mail.busy} onset={(telegram) => mail.change('/api/settings/mail', { telegram })} />
{/if}
<p role="status">{mail.note}</p>
{#if mail.problem}<p class="bad" role="alert">{mail.problem}</p>{/if}

{#if cals.data}
  <section>
    <h3>Calendars</h3>
    {#key cals.refused}
    <ul>
      {#each cals.data.calendars as c (c.id)}
        <li><label class="cal"><input type="checkbox" checked={c.shown} disabled={cals.busy} onchange={(e) => set({ shown: { [c.id]: e.currentTarget.checked } })}><span><b>{c.name}</b><small>{SOURCES[c.source]}</small></span></label>
          {#if c.source === 'google'}<Sure what={c.name} word="Remove" ask="Remove this calendar from ORBIT?" onyes={() => cals.change(`/api/calendars/google/${c.n}`, undefined, { method: 'DELETE' })} />{/if}</li>
      {:else}<li class="quiet">No calendar yet. Add an iCloud account above, or a Google calendar here.</li>{/each}
    </ul>
    {#each Object.values(cals.data.problems) as p, i (i)}<p class="bad">{p}</p>{/each}
    {#if cals.data.calendars.some((c) => c.source === 'icloud' && c.writable)}
      <label class="edit">New appointments go to<select class="in" disabled={cals.busy} value={cals.data.target ?? ''} onchange={(e) => set({ target: e.currentTarget.value || null })}><option value="">ORBIT only</option>{#each cals.data.calendars.filter((c) => c.source === 'icloud' && c.writable) as c (c.id)}<option value={c.id}>{c.name} in iCloud</option>{/each}</select></label>
    {/if}
    {/key}
    {#if !googling}<button class="b" onclick={() => { googling = true; }}>Add a Google calendar</button>{/if}
  </section>
  {#if googling}
    <form class="edit" onsubmit={addGoogle}>
      <label>Name<input class="in" bind:value={google.name} required maxlength="60" autocomplete="off"></label>
      <label>Secret address in iCal format<input class="in" type="url" bind:value={google.url} required minlength="10" autocomplete="off" spellcheck="false"></label>
      <p class="quiet">In Google Calendar, open the calendar’s settings and copy it from “Integrate calendar”. ORBIT can read this calendar, but not write to it.</p>
      <div class="row"><button class="b main" disabled={cals.busy}>{cals.busy ? 'Checking' : 'Add'}</button><button type="button" class="link" onclick={() => { [google, googling, cals.problem] = [{ name: '', url: '' }, false, '']; }}>Cancel</button></div>
    </form>
  {/if}
{/if}
{#if cals.problem}<p class="bad" role="alert">{cals.problem}</p>{/if}

<style>
  li { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 2px 20px; min-height: 52px; border-bottom: 1px solid var(--line); }
  li > span, .cal span { display: grid; }
  b { font-weight: 500; overflow-wrap: anywhere; }
  small { font-size: 14px; color: var(--mute); }
  small.bad { color: var(--bad); }
  .cal { display: flex; gap: 14px; align-items: center; cursor: pointer; padding: 6px 0; }
  .cal input { width: 18px; height: 18px; accent-color: #fff; flex: none; }
  label.edit { gap: 5px; color: var(--soft); font-size: 14px; width: 100%; }
</style>
