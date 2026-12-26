<script lang="ts">
  import { untrack } from 'svelte';
  import { iso, say } from '../lib/dates';
  import { inbox, type FullMail, type Mail } from '../lib/mail.svelte';
  import { plan } from '../lib/plan.svelte';
  import { view } from '../lib/view.svelte';
  import { reader } from '../lib/reader.svelte';
  import Icon from '../parts/Icon.svelte';
  import Sure from '../parts/Sure.svelte';
  import Work from '../parts/Work.svelte';

  const LINK = /https?:\/\/[^\s<>"'„“”]+/g;
  let timer = 0;
  const who = (m: Mail) => m.from_name || m.from_addr;
  const when = (date: string) => {
    const day = iso(new Date(date));
    return day === plan.today ? new Date(date).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : say(day, plan.today);
  };
  const address = (id: string) => inbox.accounts.find((a) => a.id === id)?.address ?? '';
  /** Mail is shown as plain text; only its links can be tapped, and they open in the reading view. */
  function parts(text: string): { text: string; url?: string }[] {
    const out: { text: string; url?: string }[] = [];
    let last = 0;
    for (const m of text.matchAll(LINK)) {
      const url = m[0].replace(/[.,;:!?)]+$/, '');
      out.push({ text: text.slice(last, m.index) }, { text: url, url });
      last = m.index + url.length;
    }
    return [...out, { text: text.slice(last) }];
  }

  const writing = $derived(view.item === 'new');
  $effect(() => { untrack(() => {
    void inbox.load().then(() => { if (inbox.accounts.length) void inbox.fetch(); });
    if (inbox.writing?.sending) void finish(() => inbox.settle());
  }); });
  $effect(() => {
    const item = view.item;
    untrack(() => {
      if (item === 'new') { if (!inbox.writing) inbox.write(); }
      else if (item !== null && !/^\d+$/.test(item)) view.go('mail', null, true);
      else void inbox.read(item === null ? null : +item).then((found) => { if (!found && view.item === item) view.go('mail', null, true); });
    });
  });

  function search() {
    clearTimeout(timer);
    timer = window.setTimeout(() => void inbox.load(), 250);
  }
  function check(e: SubmitEvent) {
    e.preventDefault();
    void inbox.check();
  }
  /** Afterwards back to the mail that was answered, unless he has gone elsewhere by then. */
  async function finish(work: () => boolean | Promise<boolean>) {
    const from = inbox.writing?.reply_to;
    if ((await work()) && view.screen === 'mail' && view.item === 'new') view.go('mail', from ? String(from) : null, true);
  }
  const send = () => finish(() => inbox.send());
  const throwAway = () => finish(() => { inbox.discard(); return true; });
  function answer(m: FullMail) {
    if (!(inbox.full && inbox.writing!.reply_to === m.id)) inbox.answer(m);
    view.go('mail', 'new');
  }
</script>

<Work title="Mail" problem={inbox.problem} onretry={inbox.writing?.sending && writing ? () => finish(() => inbox.settle()) : inbox.question || writing ? undefined : () => inbox.retry()} fixed>
  {#snippet tools()}
    {#if inbox.accounts.length}
      <button class="tool" disabled={inbox.fetching} onclick={() => inbox.fetch()}><Icon name="again" />{inbox.fetching ? 'Looking' : 'Look for new mail'}</button>
      <button class="tool" onclick={() => { if (!inbox.full) inbox.write(); view.go('mail', 'new'); }}><Icon name="plus" />{inbox.full && !writing ? 'Go on writing' : 'New mail'}</button>
    {/if}
  {/snippet}

  {#if inbox.mails && !inbox.accounts.length}
    <p class="quiet">No mail account yet. Add iCloud or Gmail in the settings on the PC; your mails of the last 30 days then show up here.</p>
    <button class="b go" onclick={() => view.go('settings', 'mail')}>Open settings</button>
  {:else}
    <div class={['two', { open: view.item }]}>
      <div class="list">
        <input class="in" type="search" bind:value={inbox.words} oninput={search} placeholder="Search" aria-label="Search mails">
        {#if inbox.accounts.length > 1}
          <select class="in" aria-label="Account" value={inbox.account ?? ''} onchange={(e) => { inbox.account = e.currentTarget.value || null; void inbox.load(); }}><option value="">All accounts</option>{#each inbox.accounts as a (a.id)}<option value={a.id}>{a.address}</option>{/each}</select>
        {/if}
        {#each inbox.accounts.filter((a) => a.problem) as a (a.id)}<p class="bad">{a.address}: {a.problem}</p>{/each}
        {#if inbox.sent}<p role="status">{inbox.sent}</p>{/if}
        <ul>
          {#each inbox.mails ?? [] as m (m.id)}
            <li><button class={{ unread: !m.seen }} aria-current={view.item === String(m.id) ? 'true' : undefined} onclick={() => { inbox.sent = ''; view.go('mail', String(m.id)); }}>
              <span class="top"><b>{#if !m.seen}<i></i><span class="sr">Unread: </span>{/if}{who(m)}</b><time datetime={m.date}>{when(m.date)}</time></span>
              <span class="subject">{m.subject || 'No subject'}</span>
              <small>{m.snippet}{#if inbox.accounts.length > 1 && !inbox.account} {address(m.account)}{/if}</small>
            </button></li>
          {/each}
        </ul>
        {#if !inbox.mails && !inbox.problem}<p class="quiet wait">Loading</p>{/if}
        {#if inbox.mails && !inbox.mails.length}<p class="quiet">{inbox.words ? 'No mail has these words.' : 'No mails from the last 30 days.'}</p>
        {:else if (inbox.mails?.length ?? 0) >= 200}<p class="quiet">These are the newest 200. The search also finds older ones, up to 30 days back.</p>{/if}
      </div>

      <div class="paper">
        <button class="tool back" onclick={() => view.go('mail', null)}><Icon name="left" />All mails</button>
        {#if writing && inbox.question}
          {const d = $derived(inbox.question.draft)}
          <h2>Send this mail?</h2>
          <dl><dt>To</dt><dd>{d.to}</dd><dt>From</dt><dd>{d.from}</dd><dt>Subject</dt><dd>{d.subject || 'No subject'}</dd></dl>
          <p class="text">{d.text}</p>
          <div class="row"><button class="b main" disabled={inbox.busy} onclick={send}>{inbox.busy ? 'Sending' : 'Send'}</button><button class="b" disabled={inbox.busy || !!inbox.writing?.sending} onclick={() => inbox.dropQuestion()}>Change</button></div>
        {:else if writing && inbox.writing}
          <form onsubmit={check} oninput={() => inbox.keep()}><fieldset class="edit" disabled={inbox.busy || !!inbox.writing.sending}>
            <h2>{inbox.writing.reply_to ? 'Reply' : 'New mail'}</h2>
            {#if inbox.accounts.length > 1 && !inbox.writing.reply_to}
              <label>From<select class="in" value={inbox.writing.account ?? inbox.accounts[0].id} onchange={(e) => { inbox.writing!.account = e.currentTarget.value; inbox.keep(); }}>{#each inbox.accounts as a (a.id)}<option value={a.id}>{a.address}</option>{/each}</select></label>
            {/if}
            <label>To<input class="in" bind:value={inbox.writing.to} required maxlength="300" inputmode="email" autocapitalize="off" autocomplete="off" spellcheck="false" placeholder="name@example.com"></label>
            <label>Subject<input class="in" bind:value={inbox.writing.subject} maxlength="300"></label>
            <label>Text<textarea class="in" rows="11" bind:value={inbox.writing.text} required maxlength="50000"></textarea></label>
            <div class="row"><button class="b main" disabled={!inbox.writing.to.trim() || !inbox.writing.text.trim()}>Check and send</button><Sure what="this draft" word="Throw away" ask="Throw this draft away?" onyes={throwAway} /></div>
          </fieldset></form>
        {:else if inbox.open}
          {const m = $derived(inbox.open)}
          <h2>{m.subject || 'No subject'}</h2>
          <p class="quiet">From <b>{who(m)}</b>{m.from_name ? ` ${m.from_addr}` : ''}<br>To {m.to.join(', ') || 'you'}<br>{new Date(m.date).toLocaleString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}</p>
          {#if m.attachments.length}<p class="quiet">Attached: {m.attachments.join(', ')}. Open them in your mail app.</p>{/if}
          <p class="text">{#each parts(m.text || 'This mail has no text.') as p, i (i)}{#if p.url}<a href={p.url} onclick={(e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); reader.go({ url: p.url! }); }}>{p.text}</a>{:else}{p.text}{/if}{/each}</p>
          <div class="row">{#if inbox.full && inbox.writing!.reply_to !== m.id}<Sure what="to this mail" word="Reply" yes="Throw it away and reply" ask={`You have an unfinished mail${inbox.writing!.to ? ` to ${inbox.writing!.to}` : ''}.`} box off={inbox.busy} onyes={() => answer(m)} />{:else}<button class="b" disabled={inbox.busy} onclick={() => answer(m)}>Reply</button>{/if}</div>
        {:else if view.item === null}<p class="quiet pick">Pick a mail to read it.</p>{/if}
      </div>
    </div>
  {/if}
</Work>

<style>
  .tool { display: flex; align-items: center; gap: 9px; height: 44px; color: var(--mute); font-weight: 500; }
  .tool:hover { color: var(--ink); }
  .two { display: grid; grid-template-columns: 320px minmax(0, 1fr); gap: 36px; height: 100%; }
  fieldset { border: 0; margin: 0; padding: 0; }
  .list { display: flex; flex-direction: column; gap: 10px; min-height: 0; }
  .list .in { flex: none; }
  ul { list-style: none; margin: 4px 0 0; padding: 0 8px 24px 0; overflow-y: auto; overscroll-behavior: contain; }
  li { border-bottom: 1px solid var(--line); }
  li button { display: grid; width: 100%; text-align: left; padding: 11px 0; color: var(--soft); }
  .top { display: flex; gap: 12px; align-items: baseline; }
  .top b, .subject, li small { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .top b { flex: 1; font-weight: 500; }
  li small, time { color: var(--mute); font-size: 14px; }
  .unread b, .unread .subject { color: var(--ink); font-weight: 650; }
  li i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--ink); margin-right: 8px; vertical-align: 2px; }
  li button:hover .subject, li [aria-current] .subject { color: var(--ink); text-decoration: underline; text-underline-offset: 4px; text-decoration-thickness: 1px; }
  .paper { min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 12px 32px 0; }
  .paper > * + * { margin-top: 16px; }
  .paper h2 { font-size: 20px; font-weight: 500; line-height: 1.3; overflow-wrap: anywhere; }
  .quiet b { color: var(--ink); font-weight: 500; }
  .text { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.65; max-width: 72ch; font-size: 16px; }
  dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 16px; margin: 0; }
  dt { color: var(--mute); }
  dd { margin: 0; overflow-wrap: anywhere; }
  .back { display: none; }
  .back + * { margin-top: 6px; }
  .go { margin-top: 16px; }
  .pick { padding-top: 10px; }
  @media (max-width: 1100px) {
    .two { grid-template-columns: minmax(0, 1fr); }
    .paper { display: none; }
    .two.open .list { display: none; }
    .two.open .paper { display: block; }
    .back { display: flex; }
  }
  @media (max-width: 760px) { ul, .paper { padding-right: 0; } }
</style>
