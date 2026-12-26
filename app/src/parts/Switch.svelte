<script lang="ts">
  let { label, what = '', on, off = false, onset }: { label: string; what?: string; on: boolean; off?: boolean; onset: (on: boolean) => void } = $props();
</script>

<button type="button" class="switch" role="switch" aria-checked={on} disabled={off} onclick={() => onset(!on)}><span><b>{label}</b>{#if what}<small>{what}</small>{/if}</span><i>{on ? 'On' : 'Off'}</i></button>

<style>
  .switch { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; width: 100%; text-align: left; padding: 13px 0; border-bottom: 1px solid var(--line); }
  span { display: grid; gap: 2px; }
  b { font-weight: 500; }
  small { color: var(--mute); font-size: 14px; }
  i { flex: none; font-style: normal; font-weight: 500; min-width: 52px; text-align: center; border: 1px solid var(--edge); padding: 4px 0; color: var(--mute); }
  [aria-checked='true'] i { background: #fff; border-color: #fff; color: #000; }
  .switch:hover:not(:disabled) i { border-color: #fff; }
</style>
