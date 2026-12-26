<script lang="ts">
  import { untrack } from 'svelte';
  import { api, lines } from '../lib/api';
  import { chat } from '../lib/chat.svelte';
  import { Setting } from '../lib/setting.svelte';
  import Switch from '../parts/Switch.svelte';

  type Result = { setup: string; read_per_s: number | null; write_per_s: number | null; seconds: number | null; error: string | null };
  type Program = 'llama' | 'ollama' | 'openai';
  type Engine = {
    connection: Program; model: string | null; think: boolean; online: boolean; testing: boolean; installing: boolean;
    context: number; context_choice: number | 'auto'; context_choices: number[]; context_limit: number | null; context_loaded: number | null;
    problems: { code: string; text: string; fix: string }[];
    llama: { program: string | null; model: string | null; running: boolean; models: { path: string; name: string; size: number }[]; folders: string[]; tests: Record<string, Result> };
    ollama: { online: boolean; url: string; model: string | null; models: { name: string; size: number }[] };
    openai: { url: string | null; model: string | null; has_key: boolean };
  };
  type Line = { type: 'start'; count: number } | ({ type: 'result' } & Result) | { type: 'done'; best: Result | null } | { type: 'failed'; error: string };

  type Machine = { hardware: { os: string; cpu: string | null; ram_gb: number | null; gpus: { name: string; vram_gb: number }[] }; loaded: { name: string; gpu_share: number | null }[] };

  const engine = new Setting<Engine>('/api/engine');
  const machine = new Setting<Machine>('/api/system');
  $effect(() => { untrack(() => void machine.load()); });
  const PROGRAMS: [Program, string, string][] = [
    ['llama', 'llama.cpp', 'Runs on this PC. The fastest choice for big models.'],
    ['ollama', 'Ollama', 'Runs on this PC, with the models you have in Ollama.'],
    ['openai', 'Another program', 'LM Studio, or a service on the internet, by its address.'],
  ];
  const SETUPS: Record<string, string> = { balanced: 'Balanced', 'big-batches': 'Reads in big steps', 'all-cores': 'All processor cores', 'expert-cache': 'Expert cache', ollama: 'Ollama' };
  type Memory = { needs: Record<string, number>; ram_gb: number | null; vram_gb: number | null };
  let memory = $state<Memory | null>(null);
  const asked = $derived(engine.data?.connection === 'llama' ? engine.data.llama.model : null);
  $effect(() => {
    const model = asked;
    memory = null;
    if (model) void api<Memory>('/api/engine/memory').then((m) => { if (model === asked) memory = m; }).catch(() => { /* the sizes stand there without it */ });
  });
  const has = $derived(memory?.ram_gb ? Math.round(memory.ram_gb + (memory.vram_gb ?? 0)) : 0);
  const needs = $derived(Math.round(memory?.needs[String(engine.data?.context)] ?? 0));
  /** Windows and the other programs want about this much. */
  const REST = 4;
  const size = (bytes: number) => `${(bytes / 1e9).toFixed(1)} GB`;
  const whole = (n: number) => n.toLocaleString('en-GB');
  /** Roughly: an English page has 400 words, and a word is about 1.3 tokens. */
  const pages = (tokens: number) => Math.round(tokens / 520);

  let folder = $state('');
  let address = $state({ url: '', model: '', key: '' });
  let testing = $state(false);
  let tried = $state<Result[]>([]);
  let count = $state(0);
  let failed = $state('');
  /** Another program counts only once its address is saved; until then questions go where they went before. */
  let elsewhere = $state(false);
  const program = $derived<Program>(elsewhere ? 'openai' : engine.data?.connection ?? 'ollama');
  const bare = (url: string) => url.trim().replace(/\/+$/, '').replace(/\/v1$/, '');
  const keeps = $derived(!!engine.data?.openai.has_key && bare(address.url) === bare(engine.data.openai.url ?? ''));

  $effect(() => { untrack(() => void engine.load().then(fill)); });
  // Both go on at the PC when this page is left, so on return it has to look when they end.
  $effect(() => {
    if (testing || engine.busy || !(engine.data?.testing || engine.data?.installing)) return;
    const timer = setInterval(() => void engine.load(), 3000);
    return () => clearInterval(timer);
  });
  const fill = () => { address = { url: engine.data?.openai.url ?? '', model: engine.data?.openai.model ?? '', key: '' }; };
  const set = async (body: Record<string, unknown>, note = '') => {
    const done = await engine.change('/api/engine', body, { whole: true, note });
    if (done) chat.useDefaults();
    return done;
  };
  async function other(e: SubmitEvent) {
    e.preventDefault();
    if (!(await set({ connection: 'openai', url: address.url.trim(), model: address.model.trim(), ...(address.key.trim() && { key: address.key.trim() }) }, 'Saved.'))) return;
    elsewhere = false;
    fill();
  }
  function choose(id: Program) {
    elsewhere = id === 'openai' && engine.data!.connection !== 'openai';
    if (!elsewhere) void set({ connection: id });
  }
  async function addFolder(e: SubmitEvent) {
    e.preventDefault();
    if (await set({ folder: folder.trim().replace(/^"|"$/g, '') })) folder = '';
  }
  async function test() {
    [testing, tried, count, failed] = [true, [], 0, ''];
    try {
      // A big model can take minutes to load before the first result arrives.
      for await (const line of lines<Line>('/api/engine/test', {}, new AbortController().signal, 900_000)) {
        if (line.type === 'start') count = line.count;
        else if (line.type === 'result') tried = [...tried, line];
        else if (line.type === 'failed') failed = line.error;
      }
    } catch (error) {
      failed = error instanceof Error ? error.message : String(error);
    }
    testing = false;
    await engine.load();
  }
</script>

{#if engine.waiting}<p class="quiet wait">Loading</p>{/if}
{#if engine.data}
  {const e = $derived(engine.data)}
  {#each e.problems as p (p.code)}<p class="bad">{p.text} {p.fix.replace(/ under Settings, Model\./, ' below.')}</p>{/each}

  {#key engine.refused}
  <fieldset disabled={engine.busy}>
    <legend>Program</legend>
    {#each PROGRAMS as [id, name, what] (id)}
      <label class="pick"><input type="radio" name="program" value={id} checked={program === id} onchange={() => choose(id)}><span><b>{name}</b><small>{what}</small></span></label>
    {/each}
  </fieldset>

  {#if program === 'llama'}
    {#if !e.llama.program}
      <section><h3>Install llama.cpp</h3><p class="quiet">ORBIT gets it from Microsoft’s winget. This takes a minute or two.</p><button class="b" disabled={engine.busy || e.installing} onclick={() => engine.change('/api/engine/install', {}, { whole: true, note: 'llama.cpp is installed.' })}>{engine.busy || e.installing ? 'Installing' : 'Install llama.cpp'}</button></section>
    {/if}
    <section>
      <h3><label for="model">Model</label></h3>
      {#if e.llama.models.length}
        <select id="model" class="in" disabled={engine.busy} value={e.llama.model ?? ''} onchange={(ev) => set({ model: ev.currentTarget.value })}>
          {#if !e.llama.models.some((m) => m.path === e.llama.model)}<option value={e.llama.model ?? ''} disabled>{!e.llama.model ? 'Choose a model' : e.problems.some((p) => p.code === 'model_missing') ? 'The chosen file is gone' : e.connection === 'llama' ? e.model : 'The model chosen before'}</option>{/if}
          {#each e.llama.models as m (m.path)}<option value={m.path}>{m.name}, {size(m.size)}</option>{/each}
        </select>
      {:else}<p class="quiet">ORBIT finds no model files (.gguf) yet. Add the folder they are in.</p>{/if}
      <form class="quick" onsubmit={addFolder}><input class="in" bind:value={folder} aria-label="Folder with model files" placeholder="D:\Models" autocomplete="off" spellcheck="false"><button class="b" disabled={!folder.trim()}>Add folder</button></form>
    </section>
  {:else if program === 'ollama'}
    <section>
      <h3><label for="model">Model</label></h3>
      {#if e.ollama.models.length}
        <select id="model" class="in" disabled={engine.busy} value={e.ollama.model ?? ''} onchange={(ev) => set({ model: ev.currentTarget.value })}>
          {#if !e.ollama.models.some((m) => m.name === e.ollama.model)}<option value={e.ollama.model ?? ''} disabled>{e.ollama.model ? `${e.ollama.model} is gone` : 'Choose a model'}</option>{/if}
          {#each e.ollama.models as m (m.name)}<option value={m.name}>{m.name}, {size(m.size)}</option>{/each}
        </select>
      {:else}<p class="quiet">{e.ollama.online ? 'There is no model in Ollama yet.' : 'Ollama is not running. Start it from the Windows start menu.'}</p>{/if}
    </section>
  {:else}
    <form class="edit" onsubmit={other}>
      <h3>Address and model</h3>
      <label>Address<input class="in" bind:value={address.url} required inputmode="url" autocomplete="off" spellcheck="false" placeholder="http://localhost:1234"></label>
      <label>Model name<input class="in" bind:value={address.model} required autocomplete="off" spellcheck="false"></label>
      <label>Key, if the program needs one<input class="in" type="password" bind:value={address.key} autocomplete="off" placeholder={keeps ? 'Saved. Leave empty to keep it.' : ''}></label>
      <div class="row"><button class="b main" disabled={engine.busy}>Save</button></div>
      {#if elsewhere}<p class="quiet">ORBIT uses it once you save.</p>{/if}
      {#if e.online}<p class="bad">This address is on the internet. Your questions, and what ORBIT remembers for them, leave this PC.</p>{/if}
    </form>
  {/if}

  <section>
    <h3><label for="context">Context size</label></h3>
    <p class="quiet">How much of the chat, your notes and files the model sees at once. More needs more memory and makes long questions slower. The next question uses the new size.</p>
    <select id="context" class="in" disabled={engine.busy} value={String(e.context_choice)} onchange={(ev) => set({ context: ev.currentTarget.value === 'auto' ? 'auto' : +ev.currentTarget.value })}>
      <option value="auto">Automatic{e.context_choice === 'auto' ? `, now ${whole(e.context)} tokens` : ''}</option>
      {#each e.context_choices as n (n)}<option value={String(n)}>{whole(n)} tokens, about {whole(pages(n))} pages{memory?.needs[n] ? `, ${Math.round(memory.needs[n])} GB` : ''}</option>{/each}
    </select>
    {#if needs && has}
      <p class={needs > has ? 'bad' : 'quiet'} role="status">{needs > has ? `The model and this context need about ${needs} GB, and this PC has ${has} GB, graphics card included. It will probably not load, or be very slow.`
        : needs > has - REST ? `The model and this context need about ${needs} of the ${has} GB in this PC, graphics card included. Close big programs and games first.`
        : `The model and this context need about ${needs} of the ${has} GB in this PC, graphics card included.`}</p>
    {/if}
    {#if e.connection === 'llama' && e.context_loaded && e.context_loaded < e.context}<p class="quiet">This model cannot use more than {whole(e.context_loaded)} tokens, so it got that.</p>{/if}
  </section>
  {/key}

  <Switch label="Think before answering" what="Better for hard questions, but slower. You can also switch it for one chat." on={e.think} off={engine.busy} onset={(think) => set({ think })} />

  {#if program === 'llama' && e.llama.program && e.llama.model}
    {const best = $derived(e.llama.tests[e.llama.model!])}
    <section>
      <h3>Speed</h3>
      <p class="quiet">{best?.seconds ? `The best setup for this model is “${SETUPS[best.setup] ?? best.setup}”: it writes ${best.write_per_s?.toFixed(0)} tokens per second.` : 'ORBIT can try a few setups with this model and keep the fastest. That takes a few minutes.'}</p>
      {#if tried.length}<ul>{#each tried as r (r.setup)}<li><b>{SETUPS[r.setup] ?? r.setup}</b><span>{r.error ?? `reads ${r.read_per_s?.toFixed(0)}, writes ${r.write_per_s?.toFixed(0)} tokens per second`}</span></li>{/each}</ul>{/if}
      {#if failed}<p class="bad">{failed}</p>{/if}
      <button class="b" disabled={testing || e.testing} onclick={test}>{testing || e.testing ? `Testing${count ? ` ${Math.min(tried.length + 1, count)} of ${count}` : ''}` : 'Find the fastest setup'}</button>
    </section>
  {/if}
  {#if program !== 'openai'}
    <section><h3>Free the graphics card</h3><p class="quiet">Takes the model out of memory, for a game for example. The next question loads it again.</p><button class="b" disabled={engine.busy} onclick={() => engine.change('/api/engine/stop', {}, { note: 'The model is out of memory.' })}>Unload the model</button></section>
  {/if}
{/if}
{#if machine.data}
  {const h = $derived(machine.data.hardware)}
  <section>
    <h3>This PC</h3>
    <dl>
      <dt>Graphics card</dt><dd>{h.gpus.map((g) => `${g.name}, ${g.vram_gb} GB`).join('; ') || 'Not recognised'}</dd>
      <dt>Memory</dt><dd>{h.ram_gb ? `${h.ram_gb} GB` : 'Not recognised'}</dd>
      <dt>Processor</dt><dd>{h.cpu ?? 'Not recognised'}</dd>
      <dt>System</dt><dd>{h.os}</dd>
      {#if machine.data.loaded.length}<dt>Loaded now</dt><dd>{machine.data.loaded.map((m) => m.gpu_share === null ? m.name : `${m.name}, ${Math.round(m.gpu_share * 100)}% on the graphics card`).join('; ')}</dd>{/if}
    </dl>
  </section>
{/if}
<p role="status">{engine.note}</p>
{#if engine.problem}<p class="bad" role="alert">{engine.problem}{#if !engine.data} <button class="link" onclick={() => engine.load().then(fill)}>Try again</button>{/if}</p>{/if}

<style>
  dl { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 6px 24px; margin: 0; }
  dt { color: var(--mute); }
  dd { margin: 0; overflow-wrap: anywhere; }
  .pick { display: flex; gap: 12px; align-items: flex-start; padding: 11px 0; border-bottom: 1px solid var(--line); cursor: pointer; }
  .pick input { appearance: none; flex: none; width: 18px; height: 18px; margin-top: 2px; border: 1px solid var(--edge); border-radius: 50%; }
  .pick input:checked { border: 5px solid #fff; }
  .pick span { display: grid; }
  .pick b { font-weight: 500; overflow-wrap: anywhere; }
  .pick small { color: var(--mute); font-size: 14px; }
  .pick:hover b { text-decoration: underline; text-underline-offset: 4px; }
  .quick { width: 100%; }
  li { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 16px; padding: 8px 0; border-bottom: 1px solid var(--line); }
  li b { font-weight: 500; }
  li span { color: var(--mute); }
</style>
