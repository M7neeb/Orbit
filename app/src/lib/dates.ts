/** Days are "2026-12-26", the way ORBIT stores them. Noon keeps clock changes from moving a day. */
export const at = (day: string) => new Date(day + 'T12:00');
export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export function add(day: string, n: number): string {
  const d = at(day);
  d.setDate(d.getDate() + n);
  return iso(d);
}
export const between = (from: string, to: string) => Math.round((at(to).getTime() - at(from).getTime()) / 864e5);
export const long = (day: string) => at(day).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });

/** "Tomorrow", "Friday", "Mon 4 Jan" or "Mon 4 Jan 2027". */
export function say(day: string, today: string): string {
  const n = between(today, day);
  if (n === 0) return 'Today';
  if (n === 1) return 'Tomorrow';
  if (n === -1) return 'Yesterday';
  if (n > 1 && n < 7) return at(day).toLocaleDateString('en-GB', { weekday: 'long' });
  return at(day).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', ...(day.slice(0, 4) !== today.slice(0, 4) && { year: 'numeric' }) }).replace(',', '');
}

/** The weeks a month touches, Monday first. */
export function weeks(month: string): string[][] {
  const first = month + '-01', start = add(first, -((at(first).getDay() + 6) % 7)), out: string[][] = [];
  for (let day = start; day.slice(0, 7) <= month; day = add(day, 7)) out.push(Array.from({ length: 7 }, (_, i) => add(day, i)));
  return out;
}
/** The seven days around `day`, from Monday. */
export const week = (day: string) => Array.from({ length: 7 }, (_, i) => add(day, i - ((at(day).getDay() + 6) % 7)));
export function addMonths(month: string, n: number): string {
  const [y, m] = month.split('-').map(Number), d = new Date(y, m - 1 + n, 1, 12);
  return iso(d).slice(0, 7);
}
/** The same day in another month, or its last day when the month is shorter. */
export function inMonth(day: string, month: string): string {
  const last = add(addMonths(month, 1) + '-01', -1);
  return [month + day.slice(7), last].sort()[0];
}

/** Where something from that day stands in a list with the newest first. */
export function since(day: string, today: string): string {
  const n = between(day, today);
  if (n <= 0) return 'Today';
  if (n === 1) return 'Yesterday';
  if (n < 7) return 'Last 7 days';
  return at(day).toLocaleDateString('en-GB', { month: 'long', ...(day.slice(0, 4) !== today.slice(0, 4) && { year: 'numeric' }) });
}

export const GROUPS = ['Late', 'Today', 'Tomorrow', 'Next 7 days', 'Later', 'No date'] as const;
export function groupOf(day: string | null, today: string): (typeof GROUPS)[number] {
  if (!day) return 'No date';
  const n = between(today, day);
  return n < 0 ? 'Late' : n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : n <= 7 ? 'Next 7 days' : 'Later';
}
