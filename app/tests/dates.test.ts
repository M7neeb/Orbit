import { expect, it } from 'vitest';
import { add, addMonths, groupOf, inMonth, say, since, weeks } from '../src/lib/dates';

it('names days the way people do', () => {
  const today = '2026-12-26';
  expect(['2026-12-26', '2026-12-27', '2026-12-25', '2026-12-31', '2026-12-20', '2027-01-04'].map((d) => say(d, today)))
    .toEqual(['Today', 'Tomorrow', 'Yesterday', 'Thursday', 'Sun 20 Dec', 'Mon 4 Jan 2027']);
});

it('puts older things under their month', () => {
  expect(['2026-12-27', '2026-12-26', '2026-12-25', '2026-12-20', '2026-12-19', '2026-11-30', '2025-12-26'].map((d) => since(d, '2026-12-26')))
    .toEqual(['Today', 'Today', 'Yesterday', 'Last 7 days', 'December', 'November', 'December 2025']);
});

it('lays out whole weeks from Monday, also over a year and a clock change', () => {
  const december = weeks('2026-12');
  expect(december[0][0]).toBe('2026-11-30');
  expect(december.at(-1)!.at(-1)).toBe('2027-01-03');
  expect(weeks('2027-02')).toHaveLength(4);
  for (const month of ['2026-03', '2026-10', '2028-02']) {
    const days = weeks(month).flat();
    expect(new Set(days).size).toBe(days.length);
    expect(days.filter((d) => d.startsWith(month))).toHaveLength(new Date(+month.slice(0, 4), +month.slice(5), 0).getDate());
  }
});

it('moves by days and months', () => {
  expect(add('2026-12-31', 1)).toBe('2027-01-01');
  expect(addMonths('2026-12', 1)).toBe('2027-01');
  expect(addMonths('2027-01', -1)).toBe('2026-12');
  expect(inMonth('2027-01-31', '2027-02')).toBe('2027-02-28');
});

it('sorts tasks into groups', () => {
  expect([null, '2026-12-01', '2026-12-26', '2026-12-27', '2027-01-02', '2027-01-03'].map((d) => groupOf(d, '2026-12-26')))
    .toEqual(['No date', 'Late', 'Today', 'Tomorrow', 'Next 7 days', 'Later']);
});
