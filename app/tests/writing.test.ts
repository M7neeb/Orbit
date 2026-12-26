// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { render } from '../src/lib/markdown';
import { bold, enter, mark, plain, shaped, tick, ticked, type Change } from '../src/lib/writing';

/** `|` marks the caret, two of them a selection. */
function on(shown: string, how: (text: string, start: number, end: number) => Change | null): string | null {
  const start = shown.indexOf('|'), last = shown.lastIndexOf('|'), end = last === start ? start : last - 1;
  const text = shown.replaceAll('|', ''), c = how(text, start, end);
  if (!c) return null;
  const now = text.slice(0, c.from) + c.put + text.slice(c.to);
  return c.start === c.end ? `${now.slice(0, c.start)}|${now.slice(c.start)}` : `${now.slice(0, c.start)}|${now.slice(c.start, c.end)}|${now.slice(c.end)}`;
}
const as = (kind: 'heading' | 'list' | 'check') => (t: string, a: number, b: number) => mark(t, a, b, kind);

it.each([
  ['|', 'check', '- [ ] |'], ['Mi|lk', 'check', '- [ ] Mi|lk'], ['- [ ] Mi|lk', 'check', 'Mi|lk'], ['- [x] Mi|lk', 'list', '- Mi|lk'],
  ['- Mi|lk', 'check', '- [ ] Mi|lk'], ['a\n|b\nc', 'heading', 'a\n## |b\nc'], ['# b|', 'heading', 'b|'], ['\n|a', 'list', '\n- |a'], ['|\na', 'list', '- |\na'],
  ['|a\n\nb|', 'list', '|- a\n\n- b|'], ['|- a\n- b|', 'list', '|a\nb|'], ['|a\n|b', 'check', '|- [ ] a|\nb'], ['|- [x] a\nb|', 'check', '|- [x] a\n- [ ] b|'],
  ['  1. a|', 'list', '  a|'],
] as const)('%j as %s', (before, kind, after) => { expect(on(before, as(kind))).toBe(after); });

it.each([
  ['|', '**|**'], ['**|**', '|'], ['a |word| b', 'a |**word**| b'], ['a **|word|** b', 'a |word| b'], ['a |**word**| b', 'a |word| b'], ['a| word |b', 'a |**word**| b'],
  ['|- a\n- b|', '|- **a**\n- **b**|'], ['|- **a**\n- **b**|', '|- a\n- b|'], ['|a\n\nb|', '|**a**\n\n**b**|'],
])('bold %j', (before, after) => { expect(on(before, bold)).toBe(after); });

it.each([
  ['- a|', '- a\n- |'], ['- [x] a|', '- [x] a\n- [ ] |'], ['9. a|', '9. a\n10. |'], ['  * a|b', '  * a\n  * |b'], ['x\n- |', 'x\n\n|'], ['- a\n- [ ] |', '- a\n\n|'], ['- a\n\n- |', '- a\n\n|'], ['- |', '|'],
  ['words|', null], ['|- a', null], ['---|', null], ['', null],
])('enter on %j', (before, after) => { expect(on(before || '|', (t, a) => enter(t, a))).toBe(after); });

describe('ticking', () => {
  const text = '- [ ] a\n```\n- [ ] code\n```\n  - [x] deep\n1. [ ] n\n\n> - [ ] quoted\n\n- [ ]\n- [ ]no\n- [ ] **b** [l](https://a.test)\n\n    - [ ] far in';

  it('changes the line whose box was pressed, and only that', () => {
    const box = document.createElement('div');
    box.innerHTML = render(text);
    const lines = [...box.querySelectorAll('input')].map((i) => +i.value);
    expect(lines).toEqual([0, 4, 5, 7, 9, 11, 13]);
    expect(box.textContent).toContain('- [ ] code');
    expect(box.innerHTML).not.toMatch(/[\uE000\uE001]/);
    for (const line of lines) {
      const now = tick(text, line).split('\n'), was = text.split('\n');
      expect(now.map((l, n) => (l === was[n] ? -1 : n)).filter((n) => n >= 0)).toEqual([line]);
      expect(tick(now.join('\n'), line)).toBe(text);
    }
    expect(tick(text, 10)).toBe(text);
  });
  it('counts without the code', () => { expect(ticked(text)).toEqual({ done: 1, all: 7 }); });
  it('lets no other field into a page', () => {
    const box = document.createElement('div');
    box.innerHTML = render('<input type="password" name="p"> <input> <input type="checkbox" onclick="x()" autofocus> <form action="https://evil.test"><button>go</button></form>');
    expect([...box.querySelectorAll('input')].map((i) => [i.type, i.disabled])).toEqual([['checkbox', true]]);
    expect(box.querySelectorAll('form, button, [onclick]')).toHaveLength(0);
  });
});

it('knows which notes look different when read', () => {
  for (const t of ['# A', 'a\n- b', '1. a', 'x **b** y', 'see https://a.test', '- [ ] a', '> q', '| a | b |']) expect(shaped(t), t).toBe(true);
  for (const t of ['', 'Milk, bread', '#tag', '2 * 3 ** 2', '-5 degrees', '3.5 litres']) expect(shaped(t), t).toBe(false);
});

it('shows the words alone in lists', () => {
  expect(plain('## To **pack**\n\n- [x] Charger\n1. [Map](https://a.test)\n> `quoted`\n```\ncode\n```')).toBe('To pack\nCharger\nMap\nquoted\ncode');
  expect(plain('back on *Friday*, or *Sat day*')).toBe('back on Friday, or Sat day');
  expect(plain('2 * 3 and #tag, 2 *3* 4*5')).toBe('2 * 3 and #tag, 2 3 4*5');
});
