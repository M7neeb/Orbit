<script lang="ts">
  import { untrack } from 'svelte';
  import { device } from '../lib/device.svelte';
  import { iphone, push } from '../lib/push.svelte';
  import { Setting } from '../lib/setting.svelte';
  import Sure from '../parts/Sure.svelte';

  type Tailscale = { running: boolean; url: string | null; problem: 'missing' | 'stopped' | 'https_off' | 'failed' | null; enable_url: string | null };
  type Code = { code: string; expires_at: string };
  type Phones = { devices: { id: number; name: string; last_seen: string | null }[]; pairing: Code | null; tailscale: Tailscale };
  const phones = new Setting<Phones>('/api/phone');
  const me = new Setting<{ name: string | null }>('/api/phone/me');
  let problem = $state('');
  let asking = $state(false);
  /** Only connecting finds out that Tailscale refuses the address; looking again does not say so. */
  let trouble = $state.raw<Tailscale | null>(null);
  const time = (at: string) => new Date(at.replace(' ', 'T'));
  const seen = (at: string | null) => (at ? `Last here ${time(at).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}` : 'Not used yet');

  $effect(() => {
    if (device.remote === null) return;
    const what = device.remote ? me : phones;
    untrack(() => void what.load());
  });
  // The code is typed in on the phone, so this page has to look whether it worked and when it runs out.
  $effect(() => {
    if (!phones.data?.pairing) return;
    const timer = setInterval(() => { if (!phones.busy) void phones.load(); }, 3000);
    return () => clearInterval(timer);
  });
  async function allow() {
    [asking, problem] = [true, ''];
    try { await push.ask(); } catch (error) { problem = error instanceof Error ? error.message : String(error); }
    asking = false;
  }
  async function connect() {
    const devices = phones.data?.devices ?? [];
    if (!(await phones.change('/api/phone/connect', {}, { whole: true }))) return;
    trouble = phones.data!.tailscale.problem ? phones.data!.tailscale : null;
    phones.data = { ...phones.data!, devices };
  }
</script>

{#if device.remote === null}<p class="quiet wait">Loading</p>
{:else if device.remote}
  {#if me.data?.name}<p>This phone is connected as “{me.data.name}”.</p>{/if}
  <section>
    <h3>Notifications</h3>
    {#if push.on}<p class="quiet">On. Reminders and finished answers arrive on this phone.</p>
    {:else if push.state === 'granted'}<p class="quiet">Allowed on this phone, but the PC does not know it yet.</p><button class="b" disabled={asking} onclick={allow}>Try again</button>
    {:else if push.state === 'denied'}<p class="quiet">Blocked. Allow them again in {iphone ? 'the iPhone’s Settings, under Notifications, ORBIT' : 'the settings of your browser for this page'}.</p>
    {:else if push.state === 'impossible'}<p class="quiet">{iphone ? 'On an iPhone they need ORBIT on the Home Screen, and iOS 16.4 or newer.' : 'This browser cannot receive them.'}</p>
    {:else}<p class="quiet">Off. ORBIT can tell you when something is due or an answer is ready.</p><button class="b" disabled={asking} onclick={allow}>Allow notifications</button>{/if}
  </section>
  <p class="quiet">Phones are added and removed at the PC.</p>
{:else}
  <p class="quiet">Tailscale connects your phone to this PC, at home and on the go. Only phones you add here get in.</p>
  {#if phones.waiting}<p class="quiet">Looking for Tailscale</p>{/if}
  {#if phones.data}
    {const t = $derived(trouble ?? phones.data.tailscale)}
    {const p = $derived(phones.data.pairing)}
    <section>
      <h3>Add a phone</h3>
      {#if t.problem === 'missing'}<p>Tailscale is not installed on this PC. Get it from <a href="https://tailscale.com/download" target="_blank" rel="noopener noreferrer">tailscale.com/download</a>, sign in, and install the app on your phone with the same account.</p>
      {:else if t.problem === 'stopped'}<p>Tailscale is installed but not connected. Click its icon at the bottom right of the screen, choose Connect, then check again here.</p>
      {:else if t.problem === 'https_off'}<p>Tailscale has to allow a secure address once. Open <a href={t.enable_url ?? 'https://login.tailscale.com/admin/dns'} target="_blank" rel="noopener noreferrer">this Tailscale page</a>, confirm, and try again.</p>
      {:else if t.problem}<p class="bad">Tailscale did not set up the address. Restart Tailscale and try again.</p>{/if}
      {#if p && t.url && !t.problem}
        <div class="join">
          <img src={`/api/phone/qr.svg?for=${encodeURIComponent(t.url)}`} alt="QR code with ORBIT’s address" width="168" height="168">
          <div><p>Scan this with the phone’s camera. Tailscale must be on there.</p><p class="quiet">{t.url}</p><p>Then type this code on the phone:</p><p class="code">{p.code.slice(0, 3)} {p.code.slice(3)}</p><p class="quiet">It works until {time(p.expires_at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}.</p></div>
        </div>
      {/if}
      <div class="row"><button class={['b', { main: !p }]} disabled={phones.busy} onclick={connect}>{phones.busy ? 'Connecting' : p ? 'New code' : 'Add a phone'}</button>{#if t.problem}<button class="link" disabled={phones.busy} onclick={() => { trouble = null; void phones.load(); }}>Check again</button>{/if}</div>
    </section>
    <section>
      <h3>Your phones</h3>
      <ul>{#each phones.data.devices as d (d.id)}<li><span><b>{d.name}</b><small>{seen(d.last_seen)}</small></span><Sure what={d.name} word="Remove" ask="Remove this phone?" onyes={() => phones.change(`/api/phone/devices/${d.id}`, undefined, { method: 'DELETE' })} /></li>{:else}<li class="quiet">No phone yet.</li>{/each}</ul>
    </section>
  {/if}
{/if}
{#if phones.problem || me.problem || problem}<p class="bad" role="alert">{phones.problem || me.problem || problem}</p>{/if}

<style>
  .join { display: grid; grid-template-columns: 168px minmax(0, 1fr); gap: 12px 28px; align-items: start; }
  .join div { display: grid; gap: 6px; }
  .join .quiet { overflow-wrap: anywhere; }
  img { display: block; background: #fff; }
  .code { font-size: 28px; font-weight: 500; letter-spacing: .08em; line-height: 1.3; }
  li { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 2px 20px; min-height: 56px; border-bottom: 1px solid var(--line); }
  li > span { display: grid; }
  b { font-weight: 500; overflow-wrap: anywhere; }
  small { font-size: 14px; color: var(--mute); }
  @media (max-width: 560px) { .join { grid-template-columns: minmax(0, 1fr); } }
</style>
