<script lang="ts">
  import { untrack } from 'svelte';
  import { Setting } from '../lib/setting.svelte';
  import Sure from '../parts/Sure.svelte';
  import Switch from '../parts/Switch.svelte';

  type Telegram = { enabled: boolean; linked: boolean; user: string | null; bot: string | null; link_code: string | null; has_token: boolean; problem: string | null };
  const tg = new Setting<Telegram>('/api/telegram');
  let token = $state('');
  let renew = $state(false);
  $effect(() => { untrack(() => void tg.load()); });
  // The link is made in the Telegram app, so this page has to look.
  $effect(() => {
    if (!tg.data?.enabled || tg.data.linked) return;
    const timer = setInterval(() => { if (!tg.busy) void tg.load(); }, 3000);
    return () => clearInterval(timer);
  });
  async function connect(e: SubmitEvent) {
    e.preventDefault();
    if (await tg.change('/api/telegram', { token: token.trim(), enabled: true }, { whole: true })) [token, renew] = ['', false];
  }
</script>

<p class="quiet">Write to ORBIT from Telegram and get your reminders there. Messages go through Telegram’s servers.</p>
{#if tg.waiting}<p class="quiet wait">Loading</p>{/if}
{#if tg.data}
  {const t = $derived(tg.data)}
  {#if t.has_token}
    <Switch label="Telegram" what={t.linked ? `Connected with ${t.user ?? 'you'}${t.bot ? `, through @${t.bot}` : ''}` : t.bot ? `The bot is @${t.bot}` : ''} on={t.enabled} off={tg.busy} onset={(enabled) => tg.change('/api/telegram', { enabled }, { whole: true })} />
    {#if t.enabled && !t.linked && t.link_code}
      <section><h3>Connect your chat</h3><p>Open {#if t.bot}<a href={`https://t.me/${t.bot}?start=${t.link_code}`} target="_blank" rel="noopener noreferrer">@{t.bot}</a>{:else}your bot{/if} in Telegram and send it this:</p><p class="code">/start {t.link_code}</p></section>
    {/if}
    {#if t.problem}<p class="bad">{t.problem}</p>{/if}
    <div class="row">{#if t.linked}<Sure what="this chat" word="Disconnect" ask="Disconnect this chat?" onyes={() => tg.change('/api/telegram/unlink', {}, { whole: true })} />{/if}<button class="link" onclick={() => { renew = !renew; }}>Use another bot</button></div>
  {/if}
  {#if !t.has_token || renew}
    <form class="edit" onsubmit={connect}>
      <p>In Telegram, write /newbot to <a href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">@BotFather</a>. It answers with a key.</p>
      <label>Key from BotFather<input class="in" type="password" bind:value={token} required autocomplete="off"></label>
      <div class="row"><button class="b main" disabled={tg.busy || !token.trim()}>{tg.busy ? 'Checking' : 'Connect'}</button></div>
    </form>
  {/if}
{/if}
{#if tg.problem}<p class="bad" role="alert">{tg.problem}</p>{/if}

<style>
  .code { font-size: 28px; font-weight: 500; letter-spacing: .08em; user-select: all; }
</style>
