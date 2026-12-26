import { expect, it } from 'vitest';
import { hours, side } from '../src/lib/day';
import { week } from '../src/lib/dates';
import type { Appointment } from '../src/lib/plan.svelte';

const event = (title: string, time: string | null, end_time: string | null = null) => ({ title, time, end_time }) as Appointment;
const places = (list: Appointment[]) => Object.fromEntries(side(list).map((s) => [s.event.title, `${s.lane + 1}/${s.of}`]));

it('puts what overlaps next to each other and nothing else', () => {
  expect(places([event('a', '09:00', '11:00'), event('b', '10:00', '12:00'), event('c', '11:00', '12:00'), event('d', '12:00'), event('whole day', null)]))
    .toEqual({ a: '1/2', b: '2/2', c: '1/2', d: '1/1' });
  expect(places([event('a', '08:00', '08:10'), event('b', '08:15', '09:00')])).toEqual({ a: '1/2', b: '2/2' });
  expect(side([])).toEqual([]);
});

it('ends at midnight when something goes on into the next day', () => {
  expect(side([event('party', '22:00', '02:00')])[0]).toMatchObject({ from: 1320, to: 1440 });
  expect(side([event('late', '23:30')])[0].to).toBe(1440);
});

it('shows the working day, and more when needed', () => {
  expect(hours(side([]))).toEqual([8, 20]);
  expect(hours(side([event('train', '06:12'), event('film', '20:15', '22:30')]))).toEqual([6, 23]);
});

it('knows the week of a day, over the new year too', () => {
  expect(week('2026-12-31')).toEqual(['2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03']);
  expect(week('2027-01-03')[0]).toBe('2026-12-28');
});
