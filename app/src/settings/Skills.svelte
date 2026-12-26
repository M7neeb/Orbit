<script lang="ts">
  import { untrack } from 'svelte';
  import { api, ApiError } from '../lib/api';
  import { device } from '../lib/device.svelte';
  import { Setting } from '../lib/setting.svelte';
  import { files, from, rights, words, type FullSkill, type Preview, type Rights, type Skill } from '../lib/skills';
  import Icon from '../parts/Icon.svelte';
  import Sure from '../parts/Sure.svelte';
  import Switch from '../parts/Switch.svelte';

  type Found = { path: string; name: string; description: string; app: string };
  type Consent = { title: string; what: string; source: string; perms: Rights; grew: boolean; yes: string; go: (perms: Rights) => Promise<void> };
  const all = new Setting<{ skills: Skill[] }>('/api/skills');
  const blank = () => ({ name: '', description: '', instructions: '', hosts: '' });
  let adding = $state<'pc' | 'github' | 'own' | null>(null);
  let found = $state.raw<Found[] | null>(null);
  let picked = $state<string[]>([]);
  /** Several skills from this PC are shown one after the other. */
  let queue: string[] = [];
  let url = $state('');
  let own = $state(blank());
  let consent = $state.raw<Consent | null>(null);
  let open = $state.raw<FullSkill | null>(null);
  let hosts = $state('');
  let keys = $state<Record<string, string>>({});
  let busy = $state(false);
  let problem = $state('');
  let note = $state('');
  let picker = $state<HTMLInputElement>();
  $effect(() => { untrack(() => void all.load()); });

  const path = (name: string) => `/api/skills/${encodeURIComponent(name)}`;
  async function work(what: () => Promise<void>): Promise<boolean> {
    if (busy) return false;
    [busy, problem, note] = [true, '', ''];
    try {
      await what();
      return true;
    } catch (error) {
      problem = error instanceof Error ? error.message : String(error);
      return false;
    } finally {
      busy = false;
    }
  }
  function start(what: typeof adding) {
    [adding, problem, note, found, picked] = [what, '', '', null, []];
    if (what === 'pc') void work(async () => { found = (await api<{ found: Found[] }>('/api/skills/local')).found; });
  }

  /** The rights a skill would get, when the server refused because nobody agreed to them yet. */
  const wants = (error: unknown) => (error instanceof ApiError && error.status === 409 ? (error.detail as { perms?: Rights } | null)?.perms : undefined);

  async function look(body: unknown) {
    const p = await api<Preview>('/api/skills/preview', body);
    consent = {
      title: p.update ? `Update ${p.name}` : `Install ${p.name}`, what: p.description, source: `${from(p.source)}, ${files(p.files)}`, perms: p.perms, grew: p.grew, yes: p.update ? 'Update' : 'Install',
      go: async (perms) => {
        await api('/api/skills/install', { staging: p.staging, perms });
        await all.load();
        note = `${p.name} is installed.`;
      },
    };
    adding = null;
  }
  const next = async () => { const one = queue.shift(); if (one) await work(() => look({ kind: 'local', path: one })); };
  async function agree() {
    const asked = consent!;
    let more: Rights | undefined;
    const done = await work(async () => {
      try {
        await asked.go(asked.perms);
      } catch (error) {
        if (!(more = wants(error))) throw error;
      }
    });
    if (more) {
      // Something was changed elsewhere since this was drawn, so it is asked again.
      consent = { ...asked, perms: more };
      problem = 'Its rights have changed in the meantime. Please look again.';
      return;
    }
    if (!done) return;
    consent = null;
    await next();
  }
  function decline() {
    consent = null;
    problem = '';
    if (open) hosts = open.extra.hosts.join(', ');
    void next();
  }
  function file(e: Event & { currentTarget: HTMLInputElement }) {
    const one = e.currentTarget.files?.[0];
    e.currentTarget.value = '';
    if (!one) return;
    adding = null;
    if (one.size > 20_000_000) { problem = 'This file is too big. 20 MB is the most.'; return; }
    void work(async () => {
      const data = await new Promise<string>((done, fail) => {
        const reader = new FileReader();
        reader.onload = () => done(String(reader.result).split(',')[1] ?? '');
        reader.onerror = () => fail(new Error('This file could not be read.'));
        reader.readAsDataURL(one);
      });
      await look({ kind: 'file', data });
    });
  }
  async function write(e: SubmitEvent) {
    e.preventDefault();
    await work(async () => {
      const made = await api<Skill>('/api/skills/new', { name: own.name.trim(), description: own.description.trim(), instructions: own.instructions.trim(), hosts: words(own.hosts) });
      [own, adding] = [blank(), null];
      await all.load();
      note = `${made.name} is saved and switched on.`;
    });
  }

  const show = (skill: FullSkill) => { [open, hosts] = [skill, skill.extra.hosts.join(', ')]; };
  const view = (name: string) => work(async () => { show(await api<FullSkill>(path(name))); keys = {}; });
  function close() { [open, problem, note] = [null, '', '']; }
  /** More rights need a yes first; the server then answers with what the skill could do. */
  async function change(name: string, body: { scripts?: boolean; hosts?: string[]; enabled?: boolean }) {
    await work(async () => {
      const done = async (perms?: Rights) => {
        const now = await api<FullSkill>(path(name), { ...body, ...(perms && { confirm: true, perms }) });
        if (open) show(now);
        await all.load();
        if (open) note = 'Saved.';
      };
      try {
        await done();
      } catch (error) {
        const more = wants(error);
        if (!more) throw error;
        consent = { title: `${name} would be able to do more`, what: '', source: '', perms: more, grew: false, yes: 'Allow', go: done };
      }
    });
  }
  async function key(e: SubmitEvent, name: string) {
    e.preventDefault();
    await work(async () => {
      const skill = open!, now = await api<Skill>(`${path(skill.name)}/secret`, { name, value: keys[name].trim() });
      open = { ...skill, secrets_set: now.secrets_set };
      keys[name] = '';
      note = 'The key is saved.';
    });
  }
</script>

{#snippet may(perms: Rights)}<ul class="may">{#each rights(perms) as line (line)}<li>{line}</li>{/each}</ul>{/snippet}

{#if all.waiting || device.remote === null}<p class="quiet wait">Loading</p>
{:else if consent}
  <section aria-label="Before you agree">
    <h3>{consent.title}</h3>
    {#if consent.what}<p>{consent.what}</p>{/if}
    {#if consent.source}<p class="quiet">{consent.source}</p>{/if}
    {#if consent.grew}<p>This version may do more than the one you have.</p>{/if}
    {@render may(consent.perms)}
    <div class="row"><button class="b main" disabled={busy} onclick={agree}>{consent.yes}</button><button class="b" disabled={busy} onclick={decline}>Cancel</button></div>
  </section>
{:else if open}
  {const s = $derived(open)}
  <button class="link up" disabled={busy} onclick={close}><Icon name="left" />All skills</button>
  <section>
    <h3>{s.name}</h3>
    <p>{s.description}</p>
    <p class="quiet">{from(s.source)}, {files(s.files)}{s.scripts.length ? `. Scripts: ${s.scripts.join(', ')}` : ''}</p>
    {@render may(s.perms)}
  </section>
  {#key [s, consent]}
  <Switch label="May run its scripts" what={s.own.scripts ? 'This skill cannot work without them. Switch the whole skill off if you do not want that.' : 'ORBIT asks at the PC every time.'} on={s.perms.scripts} off={busy || device.remote || s.own.scripts || !s.scripts.length} onset={(scripts) => change(s.name, { scripts })} />
  {/key}
  <form class="edit" onsubmit={(e) => { e.preventDefault(); void change(s.name, { hosts: words(hosts) }); }}>
    <label>{s.own.hosts.length ? 'More websites it may use' : 'Websites it may use'}<input class="in" bind:value={hosts} disabled={busy || device.remote} maxlength="2000" placeholder="api.example.com" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
    {#if !device.remote}<div class="row"><button class="b" disabled={busy || words(hosts).join() === s.extra.hosts.join()}>Save websites</button></div>{/if}
  </form>
  {#if !device.remote}{#each s.perms.secrets as k (k.name)}
    <form class="edit" onsubmit={(e) => key(e, k.name)}>
      <label>Key {k.name}, {s.perms.scripts ? `for ${k.host} and its scripts` : `only for ${k.host}`}<input class="in" type="password" bind:value={keys[k.name]} maxlength="4000" placeholder={s.secrets_set.includes(k.name) ? 'Saved' : 'Missing'} autocomplete="off"></label>
      <div class="row"><button class="b" disabled={busy || !keys[k.name]?.trim()}>Save key</button></div>
    </form>
  {/each}{/if}
  <section><h3>Instructions</h3><p class="text">{s.instructions || 'None.'}</p></section>
{:else}
  <p class="quiet">A skill is an instruction ORBIT follows when it fits what you ask, for example how your letters should sound. ORBIT picks one by itself. Start a message with a slash and its name to be sure.</p>
  {#if all.data}
    <ul class="skills">
      {#each all.data.skills as s (s.name)}
        <li>
          {#if s.broken}<div class="name"><b>{s.name}</b><small class="bad">{s.broken}</small></div>
          {:else if s.confirmed}<Switch label={s.name} what={s.description} on={s.enabled} off={busy || device.remote} onset={(enabled) => change(s.name, { enabled })} />
          {:else}<div class="name"><b>{s.name}</b><small>{s.description}</small><small>New in the folder. It stays off until you allow it.</small></div>{/if}
          <div class="row">
            {#if !s.broken && !s.confirmed && !device.remote}<button class="link" disabled={busy} onclick={() => { consent = { title: `Allow ${s.name}`, what: s.description, source: `${from(s.source)}, ${files(s.files)}`, perms: s.perms, grew: false, yes: 'Allow', go: async (perms) => { await api(path(s.name), { enabled: true, confirm: true, perms }); await all.load(); } }; }}>Allow</button>{/if}
            {#if !s.broken}<button class="link" disabled={busy} aria-label={`Open ${s.name}`} onclick={() => view(s.name)}>Open</button><a class="link" href={`${path(s.name)}/export`} download={`${s.name}.zip`} aria-label={`Share ${s.name}`}>Share</a>{/if}
            {#if !device.remote}<Sure what={s.name} word="Remove" ask="Remove this skill and its keys?" off={busy} onyes={() => work(async () => { await api(path(s.name), undefined, 'DELETE'); await all.load(); })} />{/if}
          </div>
        </li>
      {:else}<li class="quiet none">{device.remote ? 'No skill yet. You add them at the PC.' : 'No skill yet.'}</li>{/each}
    </ul>
  {/if}
  {#if !device.remote}
    <section>
      <h3>Add a skill</h3>
      <div class="row add"><button class="b" aria-pressed={adding === 'pc'} disabled={busy} onclick={() => start('pc')}>From Claude or Codex</button><button class="b" disabled={busy} onclick={() => { start(null); picker?.click(); }}>From a file</button><button class="b" aria-pressed={adding === 'github'} disabled={busy} onclick={() => start('github')}>From GitHub</button><button class="b" aria-pressed={adding === 'own'} disabled={busy} onclick={() => start('own')}>Write one</button></div>
      <input type="file" accept=".zip,.skill" hidden bind:this={picker} onchange={file}>
    </section>
    {#if adding === 'pc'}
      {#if found === null}<p class="quiet">{busy ? 'Looking on this PC' : ''}</p>
      {:else if !found.length}<p class="quiet">There are no skills from Claude or Codex on this PC.</p>
      {:else}
        <form class="edit" onsubmit={(e) => { e.preventDefault(); queue = [...picked]; void next(); }}>
          <p class="quiet">ORBIT takes a copy. Later changes in Claude or Codex do not reach it.</p>
          <ul>{#each found as f (f.path)}<li><label class="tick"><input type="checkbox" value={f.path} bind:group={picked}><span><b>{f.name}</b><small>{f.app}. {f.description}</small></span></label></li>{/each}</ul>
          <div class="row"><button class="b main" disabled={busy || !picked.length}>Next</button><button type="button" class="link" onclick={() => start(null)}>Cancel</button></div>
        </form>
      {/if}
    {:else if adding === 'github'}
      <form class="edit" onsubmit={(e) => { e.preventDefault(); void work(async () => { await look({ kind: 'github', url: url.trim() }); url = ''; }); }}>
        <label>Address of the skill’s folder on GitHub<input class="in" type="url" bind:value={url} required placeholder="https://github.com/name/repo/tree/main/skill" autocomplete="off" spellcheck="false"></label>
        <div class="row"><button class="b main" disabled={busy || !url.trim()}>{busy ? 'Fetching' : 'Next'}</button><button type="button" class="link" onclick={() => start(null)}>Cancel</button></div>
      </form>
    {:else if adding === 'own'}
      <form class="edit" onsubmit={write}>
        <label>Name, in small letters without spaces<input class="in" bind:value={own.name} required maxlength="64" pattern="[a-z0-9]+(-[a-z0-9]+)*" title="Small letters, digits and hyphens" placeholder="my-letters" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
        <label>When ORBIT should use it<input class="in" bind:value={own.description} required maxlength="1024" placeholder="Writes letters the way I do" autocomplete="off"></label>
        <label>Instructions<textarea class="in" rows="7" bind:value={own.instructions} required></textarea></label>
        <label>Websites it may use, if any<input class="in" bind:value={own.hosts} maxlength="2000" placeholder="api.example.com" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
        <div class="row"><button class="b main" disabled={busy}>Save</button><button type="button" class="link" onclick={() => start(null)}>Cancel</button></div>
      </form>
    {/if}
  {/if}
{/if}
<p role="status">{note}</p>
{#if problem || all.problem}<p class="bad" role="alert">{problem || all.problem}</p>{/if}

<style>
  .skills { margin-top: 12px; }
  .skills > li { border-bottom: 1px solid var(--line); padding-bottom: 2px; }
  .skills > li :global(.switch) { border-bottom: 0; padding-bottom: 4px; }
  .skills .row .link { display: inline-flex; align-items: center; }
  .none { padding: 12px 0; }
  .name, .tick span { display: grid; gap: 2px; }
  .name { padding: 13px 0 4px; }
  b { font-weight: 500; overflow-wrap: anywhere; }
  small { font-size: 14px; color: var(--mute); overflow-wrap: anywhere; }
  small.bad { color: var(--bad); }
  .may { width: 100%; }
  .may li { padding: 10px 0; border-top: 1px solid var(--line); overflow-wrap: anywhere; }
  .may li:last-child { border-bottom: 1px solid var(--line); }
  .add { gap: 10px; }
  .add [aria-pressed='true'] { border-color: #fff; }
  .up { display: flex; align-items: center; gap: 9px; min-height: 44px; }
  .edit .tick { display: flex; gap: 14px; align-items: center; cursor: pointer; padding: 9px 0; border-bottom: 1px solid var(--line); font-size: 15px; }
  .tick input { width: 18px; height: 18px; accent-color: #fff; flex: none; }
  .text { white-space: pre-wrap; overflow-wrap: anywhere; color: var(--soft); max-width: 68ch; }
</style>
