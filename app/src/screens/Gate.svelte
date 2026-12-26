<script lang="ts">
  // What a phone sees before it may use ORBIT.
  import { untrack } from 'svelte';
  import { api, ApiError } from '../lib/api';
  import { device } from '../lib/device.svelte';
  import { iphone, push } from '../lib/push.svelte';
  import Icon from '../parts/Icon.svelte';

  let { welcome, onpaired, ondone }: { welcome: boolean; onpaired: () => void; ondone: () => void } = $props();
  const installed = (navigator as { standalone?: boolean }).standalone === true || matchMedia('(display-mode: standalone)').matches;
  const phone = /iPhone/.test(navigator.userAgent) ? 'iPhone' : /iPad/.test(navigator.userAgent) ? 'iPad' : /Android/.test(navigator.userAgent) ? 'Android phone' : 'Phone';
  let code = $state('');
  let name = $state(phone);
  let problem = $state('');
  let busy = $state(false);

  async function pair(e: SubmitEvent) {
    e.preventDefault();
    if (code.length !== 6) { problem = 'The code has six digits.'; return; }
    [busy, problem] = [true, ''];
    try {
      await api('/api/phone/pair', { code, name: name.trim() });
      onpaired();
    } catch (error) {
      problem = error instanceof ApiError && error.status === 400 ? 'This code is wrong or too old. Get a new one at the PC and try again.' : error instanceof Error ? error.message : String(error);
    }
    busy = false;
  }
  async function allow() {
    [busy, problem] = [true, ''];
    try {
      await push.ask();
      ondone();
    } catch (error) {
      problem = error instanceof Error ? error.message : String(error);
    }
    busy = false;
  }
  const focus = (box: HTMLInputElement) => untrack(() => box.focus());
</script>

<main>
  <div class="logo"><svg viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="5.5" fill="#fff" /><ellipse cx="14" cy="14" rx="14" ry="5" fill="none" stroke="#fff" stroke-width="1.4" transform="rotate(-28 14 14)" /></svg>ORBIT</div>
  {#if welcome}
    <h1>Reminders on this phone?</h1>
    <p>ORBIT can tell you when something is due, and when an answer is ready while you are elsewhere.</p>
    <div class="row"><button class="b main" disabled={busy} onclick={allow}>Allow notifications</button><button class="b" onclick={ondone}>Not now</button></div>
  {:else if device.offline}
    <h1>The PC does not answer</h1>
    <p>Is it switched on, and is ORBIT running? Tailscale has to be connected on the PC and on this phone.</p>
    <p class="quiet" role="status">Trying again every few seconds.</p>
    <div class="row"><button class="b main" onclick={() => device.ask()}>Try now</button></div>
  {:else if device.remote === null}<p class="quiet">Connecting to your PC</p>
  {:else if iphone && !installed}
    <h1>First put ORBIT on the Home Screen</h1>
    <p>An iPhone only allows reminders from apps on the Home Screen, so you connect it there.</p>
    <ol>
      <li><span>Tap <Icon name="share" /> Share at the bottom of Safari.</span></li>
      <li><span>Choose “Add to Home Screen”, then “Add”.</span></li>
      <li><span>Open ORBIT from the Home Screen.</span></li>
    </ol>
  {:else}
    <h1>Connect this phone</h1>
    <p>At the PC, open ORBIT’s settings, then Phone, and choose “Add a phone”. A code appears there.</p>
    <form class="edit" onsubmit={pair}>
      <label>Code<input class="in code" value={code} oninput={(e) => { code = e.currentTarget.value = e.currentTarget.value.replace(/\D/g, '').slice(0, 6); problem = ''; }} inputmode="numeric" autocomplete="one-time-code" placeholder="000000" required {@attach focus}></label>
      <label>Name of this phone<input class="in" bind:value={name} maxlength="60"></label>
      <div class="row"><button class="b main" disabled={busy}>{busy ? 'Connecting' : 'Connect'}</button></div>
    </form>
  {/if}
  {#if problem}<p class="bad" role="alert">{problem}</p>{/if}
</main>

<style>
  main { position: fixed; inset: 0; overflow-y: auto; padding: calc(28px + var(--safe-top)) 24px calc(28px + var(--safe-bottom)); display: flex; flex-direction: column; gap: 18px; max-width: 480px; margin: 0 auto; }
  .logo { display: flex; align-items: center; gap: 12px; font-size: 19px; font-weight: 600; letter-spacing: .02em; margin-bottom: 8vh; }
  .logo svg { width: 28px; height: 28px; overflow: visible; }
  h1 { font-size: 24px; font-weight: 500; line-height: 1.25; text-wrap: balance; }
  p, li { color: var(--soft); }
  p.bad { color: var(--bad); }
  p.quiet { color: var(--mute); }
  ol { margin: 0; padding-left: 22px; }
  li { padding: 8px 0 8px 6px; }
  li :global(svg) { vertical-align: -4px; }
  .code { height: 56px; font-size: 26px; letter-spacing: .2em; }
  .row { gap: 12px; margin-top: 4px; }
</style>
