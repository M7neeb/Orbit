import { expect, it } from 'vitest';
import { dayOf, isOver } from '../src/lib/day';
import type { Appointment, Task } from '../src/lib/plan.svelte';

const today = '2026-12-26';
const event = (title: string, date: string, time: string | null = null, more: Partial<Appointment> = {}) => ({ title, date, time, end_time: null, status: null, ...more }) as Appointment;
const task = (title: string, due_date: string | null, due_time: string | null = null, done_at: string | null = null) => ({ title, due_date, due_time, done_at }) as Task;
const names = (list: { title: string }[]) => list.map((x) => x.title);

it('shows what is still to come today, whole days first', () => {
  const day = dayOf([event('Late film', today, '20:15'), event('Dentist', today, '09:30'), event('Holiday', today), event('Lunch', today, '12:00'), event('Off', today, '15:00', { status: 'cancelled' }), event('Trip', '2026-12-28')], [], today, '12:40');
  expect(names(day.events)).toEqual(['Holiday', 'Lunch', 'Late film']);
  expect(day.next?.title).toBe('Trip');
});

it('knows when something is over', () => {
  expect(isOver(event('a', today, '09:00', { end_time: '09:45' }), '09:44')).toBe(false);
  expect(isOver(event('a', today, '09:00', { end_time: '09:45' }), '09:45')).toBe(true);
  expect(isOver(event('a', today, '09:00'), '09:59')).toBe(false);
  expect(isOver(event('past midnight', today, '22:00', { end_time: '01:00' }), '22:30')).toBe(false);
  expect(isOver(event('all day', today), '23:59')).toBe(false);
});

it('puts late tasks first and leaves out the rest', () => {
  const day = dayOf([], [task('no time', today), task('evening', today, '18:00'), task('late', '2026-12-24'), task('older', '2026-12-01'), task('tomorrow', '2026-12-27'), task('some day', null), task('done', today, null, '2026-12-26T08:00')], today, '10:00');
  expect(names(day.late)).toEqual(['older', 'late']);
  expect(names(day.due)).toEqual(['evening', 'no time']);
});

it('looks two weeks ahead for the next appointment, past cancelled ones', () => {
  expect(dayOf([event('off', '2026-12-27', '08:00', { status: 'cancelled' }), event('b', '2027-01-02', '10:00'), event('a', '2027-01-02', '08:00')], [], today, '10:00').next?.title).toBe('a');
  expect(dayOf([event('far', '2027-02-01')], [], today, '10:00').next).toBeNull();
});
