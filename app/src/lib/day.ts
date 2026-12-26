import { between, groupOf } from './dates';
import type { Appointment, Task } from './plan.svelte';

/** "09:05" as minutes. */
export const minutes = (clock: string) => +clock.slice(0, 2) * 60 + +clock.slice(3, 5);

/** An appointment without an end counts as an hour. */
export const isOver = (e: Appointment, now: string) => e.time !== null && (e.end_time && e.end_time > e.time ? minutes(e.end_time) : minutes(e.time) + 60) <= minutes(now);

/** What is still to come today, and the next thing after it. `now` is a time like "14:30". */
export function dayOf(events: Appointment[], tasks: Task[], today: string, now: string) {
  const real = events.filter((e) => e.status !== 'cancelled');
  const start = (x: { time?: string | null; due_time?: string | null }) => x.time ?? x.due_time ?? '';
  const open = tasks.filter((t) => t.due_date && !t.done_at);
  return {
    events: real.filter((e) => e.date === today && !isOver(e, now)).sort((a, b) => start(a).localeCompare(start(b))),
    late: open.filter((t) => groupOf(t.due_date, today) === 'Late').sort((a, b) => a.due_date!.localeCompare(b.due_date!)),
    due: open.filter((t) => t.due_date === today).sort((a, b) => (start(a) || '99').localeCompare(start(b) || '99')),
    next: real.filter((e) => between(today, e.date) > 0 && between(today, e.date) <= 14).sort((a, b) => (a.date + start(a)).localeCompare(b.date + start(b)))[0] ?? null,
  };
}

export type Spot = { event: Appointment; from: number; to: number; lane: number; of: number };
/** Where the appointments of one day stand next to each other: `lane` of `of` columns, in minutes of the day. */
export function side(events: Appointment[]): Spot[] {
  const spots = events.filter((e) => e.time !== null).map((event) => {
    const from = minutes(event.time!), end = event.end_time ? minutes(event.end_time) : from + 60;
    return { event, from, to: end > from ? Math.min(end, 1440) : 1440, lane: 0, of: 1 };
  }).sort((a, b) => a.from - b.from || b.to - a.to);
  let group: Spot[] = [], free: number[] = [];
  const close = () => { for (const s of group) s.of = free.length; [group, free] = [[], []]; };
  for (const s of spots) {
    if (free.every((t) => t <= s.from)) close();
    // Very short ones still need the height of a line, so they count as half an hour.
    const until = Math.max(s.to, s.from + 30), lane = free.findIndex((t) => t <= s.from);
    s.lane = lane < 0 ? free.length : lane;
    free[s.lane] = until;
    group.push(s);
  }
  close();
  return spots;
}

/** The hours a week needs: the working day, and more when something is earlier or later. */
export function hours(spots: Spot[]): [number, number] {
  return [Math.min(8, ...spots.map((s) => Math.floor(s.from / 60))), Math.max(20, ...spots.map((s) => Math.ceil(s.to / 60)))];
}
