<script lang="ts">
  // What the model is doing right now. A percent shows only when the program really reports one.
  import type { Live } from '../lib/chat.svelte';
  let { live }: { live: Live } = $props();
  let now = $state(performance.now());
  $effect(() => {
    const timer = setInterval(() => { now = performance.now(); }, 200);
    return () => clearInterval(timer);
  });

  const count = (n: number) => n.toLocaleString('en-GB');
  const short = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
  const clock = $derived.by(() => {
    const s = Math.max(0, Math.floor((now - live.since) / 1000));
    return s < 60 ? `${s} s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} min`;
  });
  const names = { start: 'Starting', searching: 'Searching my memory', waiting: 'Waiting for another task', loading: 'Getting the model ready', reading: 'Reading', thinking: 'Thinking', writing: 'Writing', working: 'Working' };
  const percent = $derived(live.phase === 'reading' && live.total > 0 ? Math.round((live.done / live.total) * 100) : null);
  const speed = $derived((live.phase === 'writing' || live.phase === 'thinking') && live.stats?.write_per_s ? live.stats.write_per_s.toFixed(1) : null);
  const big = $derived(live.lost ? 'Reconnecting' : live.stopping ? 'Stopping' : percent !== null ? `${percent}%` : speed ? `${speed} tokens/s` : live.compact && live.phase !== 'waiting' && live.phase !== 'loading' ? 'Summing up' : names[live.phase]);
  const more = $derived.by(() => {
    if (live.lost) return 'ORBIT keeps working on the PC';
    if (live.phase === 'working') return `${live.steps.findLast((s) => s.state === 'running')?.label ?? ''} ${clock}`.trim();
    if (percent !== null) return `Reading ${count(live.done)} of ${count(live.total)} tokens, ${clock}`;
    if (speed) {
      const s = live.stats!, full = s.prompt_tokens + s.output_tokens;
      return `${live.compact ? 'Summing up, ' : live.phase === 'thinking' ? 'Thinking, ' : ''}${count(s.output_tokens)} tokens, ${clock}${s.context && s.prompt_tokens ? `, ${short(full)} of ${short(s.context)} context` : ''}`;
    }
    return clock;
  });
</script>

<div class="meter" role="status">
  <strong>{big}</strong>
  <div class={["track", { unsure: percent === null && !speed }]}><i style:width={percent !== null ? `${percent}%` : speed ? '100%' : '30%'}></i></div>
  <span>{more}</span>
</div>

<style>
  .meter { display: grid; grid-template-columns: auto 1fr auto; gap: 0 16px; align-items: center; min-height: 34px; text-shadow: 0 1px 6px #000; }
  strong { font-size: 27px; font-weight: 500; line-height: 1.2; letter-spacing: -.02em; }
  span { color: var(--soft); font-size: 14px; max-width: 46ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .track { height: 2px; background: #333a42; overflow: hidden; }
  i { display: block; height: 100%; background: #fff; transition: width .25s linear; }
  .unsure i { animation: run 1.6s linear infinite; transition: none; }
  @keyframes run { from { transform: translateX(-100%); } to { transform: translateX(340%); } }
  @media (max-width: 760px) {
    .meter { grid-template-columns: 1fr auto; }
    .track { grid-column: 1 / -1; order: 3; margin-top: 6px; }
    strong { font-size: 20px; }
    span { font-size: 13px; }
  }
</style>
