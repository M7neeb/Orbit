<script lang="ts">
  import { untrack } from 'svelte';
  import { Setting } from '../lib/setting.svelte';
  import Switch from '../parts/Switch.svelte';

  type Reminders = { enabled: boolean; morning: string; event_lead_min: number };
  const LEADS: [number, string][] = [[0, 'When it starts'], [5, '5 minutes before'], [10, '10 minutes before'], [15, '15 minutes before'], [30, '30 minutes before'], [60, '1 hour before'], [120, '2 hours before'], [1440, '1 day before']];
  const reminders = new Setting<Reminders>('/api/settings/reminders');
  $effect(() => { untrack(() => void reminders.load()); });
  const set = (change: Partial<Reminders>) => reminders.change('/api/settings/reminders', { ...reminders.data!, ...change }, { whole: true });
</script>

{#if reminders.waiting}<p class="quiet wait">Loading</p>{/if}
{#if reminders.data}
  {const r = $derived(reminders.data)}
  <Switch label="Remind me" what="On the PC, and on your phone and in Telegram once those are connected." on={r.enabled} off={reminders.busy} onset={(enabled) => set({ enabled })} />
  {#key reminders.refused}
  <div class="edit">
    <label>Tasks and mails without a time, at<input class="in short" type="time" value={r.morning} disabled={!r.enabled || reminders.busy} onchange={(e) => { if (e.currentTarget.value) void set({ morning: e.currentTarget.value }); else e.currentTarget.value = r.morning; }}></label>
    <label>Appointments<select class="in short" value={r.event_lead_min} disabled={!r.enabled || reminders.busy} onchange={(e) => set({ event_lead_min: +e.currentTarget.value })}>
      {#each LEADS as [min, name] (min)}<option value={min}>{name}</option>{/each}
      {#if !LEADS.some(([min]) => min === r.event_lead_min)}<option value={r.event_lead_min}>{r.event_lead_min} minutes before</option>{/if}
    </select></label>
  </div>
  {/key}
{/if}
{#if reminders.problem}<p class="bad" role="alert">{reminders.problem}</p>{/if}
