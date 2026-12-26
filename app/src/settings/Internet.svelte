<script lang="ts">
  import { untrack } from 'svelte';
  import { Setting } from '../lib/setting.svelte';
  import Switch from '../parts/Switch.svelte';

  type Internet = { search: boolean; weather_mode: 'device' | 'city'; city: string | null };
  const net = new Setting<Internet>('/api/settings/internet');
  const log = new Setting<{ entries: { at: string; origin: string; query: string; pages: number }[] }>('/api/web/log');
  let city = $state('');
  let mode = $state<'device' | 'city'>('device');
  let open = $state(false);
  $effect(() => { untrack(() => void net.load().then(fill)); });
  const fill = () => { if (net.data) [city, mode] = [net.data.city ?? '', net.data.weather_mode]; };
  const set = async (change: Partial<Internet>) => {
    const { search, weather_mode } = net.data!;
    return net.change('/api/settings/internet', { search, weather_mode, ...change }, { whole: true });
  };
  const phones = new Setting<{ devices: { id: number; name: string }[] }>('/api/phone');
  const from = (origin: string) => origin === 'pc' ? 'This PC' : origin === 'telegram' ? 'Telegram' : phones.data?.devices.find((d) => origin === `phone:${d.id}`)?.name ?? 'A phone';
  async function saveCity(e: SubmitEvent) {
    e.preventDefault();
    if (await set({ weather_mode: 'city', city: city.trim() })) fill();
  }
  async function choose(next: 'device' | 'city') {
    mode = next;
    // A city is needed first; the button below saves both together.
    if ((next === 'device' || net.data?.city) && !(await set({ weather_mode: next }))) mode = net.data!.weather_mode;
  }
</script>

{#if net.waiting}<p class="quiet wait">Loading</p>{/if}
{#if net.data}
  <Switch label="Search the web" what="When a question needs it, ORBIT searches and reads pages. The search words leave this PC, your chats do not." on={net.data.search} off={net.busy} onset={(search) => set({ search })} />
  <section>
    <h3><label for="weather">Weather for</label></h3>
    <select id="weather" class="in" value={mode} disabled={net.busy} onchange={(e) => choose(e.currentTarget.value as 'device' | 'city')}><option value="device">Where this device is</option><option value="city">A city</option></select>
    {#if mode === 'city'}<form class="quick wide" onsubmit={saveCity}><input class="in" bind:value={city} required maxlength="100" aria-label="City" placeholder="City"><button class="b" disabled={net.busy || !city.trim()}>Save</button></form>{/if}
  </section>
  <section>
    <h3>What ORBIT looked up</h3>
    {#if !open}<button class="b" onclick={() => { open = true; void log.load(); void phones.load(); }}>Show the last 100 searches</button>
    {:else if log.data}
      <ul>{#each log.data.entries as e, i (i)}<li><span><b>{e.query}</b><small>{from(e.origin)}, {e.pages === 1 ? '1 page read' : `${e.pages} pages read`}</small></span><time datetime={e.at}>{new Date(e.at).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</time></li>{:else}<li class="quiet">Nothing yet.</li>{/each}</ul>
    {/if}
  </section>
{/if}
{#if net.problem || log.problem}<p class="bad" role="alert">{net.problem || log.problem}</p>{/if}

<style>
  .wide { width: 100%; }
  li { display: flex; justify-content: space-between; gap: 16px; padding: 8px 0; border-bottom: 1px solid var(--line); }
  b { font-weight: 500; overflow-wrap: anywhere; }
  small { display: block; color: var(--mute); }
  time { color: var(--mute); font-size: 14px; flex: none; }
</style>
