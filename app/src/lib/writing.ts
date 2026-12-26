/** What a button or the Enter key does to a text: replace `from` to `to` by `put`, then select `start` to `end`. */
export type Change = { from: number; to: number; put: string; start: number; end: number };
export type Mark = 'heading' | 'list' | 'check';

const LINE = /^(\s*)(?:(#{1,6})\s+|([-*+]|\d+[.)])\s+(?:\[([ xX])\](?:\s+|$))?)?(.*)$/;
const ITEM = /^(\s*)(?:([-*+])|(\d+)([.)]))(\s+)(\[[ xX]\](?:\s+|$))?(.*)$/;
const BOX = /^((?:\s*>)*\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])(?=\s|$)/;
const FENCE = /^\s*(?:```|~~~)/;

function whole(text: string, start: number, end: number): [number, number] {
  const last = end > start && text[end - 1] === '\n' ? end - 1 : end;
  const next = text.indexOf('\n', last);
  return [start === 0 ? 0 : text.lastIndexOf('\n', start - 1) + 1, next < 0 ? text.length : next];
}

/** Makes the chosen lines headings, points or things to tick, or plain again when they all are that already. */
export function mark(text: string, start: number, end: number, kind: Mark): Change {
  const [from, to] = whole(text, start, end);
  const lines = text.slice(from, to).split('\n').map((line) => {
    const [, space, head, point, box, words] = line.match(LINE)!;
    return { line, space, box, words, is: head ? 'heading' : box ? 'check' : point ? 'list' : '' };
  });
  const meant = lines.length > 1 ? lines.filter((l) => l.line.trim()) : lines;
  const off = meant.length > 0 && meant.every((l) => l.is === kind);
  const put = lines.map((l) => {
    if (!meant.includes(l)) return l.line;
    if (off) return l.space + l.words;
    return kind === 'heading' ? `## ${l.words}` : `${l.space}- ${kind === 'check' ? `[${l.box ?? ' '}] ` : ''}${l.words}`;
  }).join('\n');
  const caret = Math.max(from, from + put.length - (to - end));
  return { from, to, put, start: start === end ? caret : from, end: start === end ? caret : from + put.length };
}

export function bold(text: string, start: number, end: number): Change {
  while (start < end && /\s/.test(text[start])) start++;
  while (end > start && /\s/.test(text[end - 1])) end--;
  if (start === end) {
    if (text.slice(start - 2, start) === '**' && text.slice(end, end + 2) === '**') return { from: start - 2, to: end + 2, put: '', start: start - 2, end: start - 2 };
    return { from: start, to: end, put: '****', start: start + 2, end: start + 2 };
  }
  const chosen = text.slice(start, end);
  if (text.slice(Math.max(0, start - 2), start) === '**' && text.slice(end, end + 2) === '**') return { from: start - 2, to: end + 2, put: chosen, start: start - 2, end: end - 2 };
  // Bold ends with its line, so every line gets its own.
  const lines = chosen.split('\n').map((line) => {
    const words = line.match(LINE)![5].trimEnd();
    return { line, words, at: words ? line.lastIndexOf(words) : 0 };
  });
  const is = (w: string) => w.length > 4 && w.startsWith('**') && w.endsWith('**');
  const off = lines.every((l) => !l.words || is(l.words));
  const put = lines.map(({ line, words, at }) => (!words || (!off && is(words)) ? line
    : line.slice(0, at) + (off ? words.slice(2, -2) : `**${words}**`) + line.slice(at + words.length))).join('\n');
  return { from: start, to: end, put, start, end: start + put.length };
}

/** Enter in a list begins its next point; on an empty point it ends the list. Null: an ordinary new line. */
export function enter(text: string, at: number): Change | null {
  const [from, to] = whole(text, at, at), item = text.slice(from, to).match(ITEM);
  if (!item) return null;
  const [line, space, point, number, dot, gap, box, words] = item;
  if (at - from < line.length - words.length) return null;
  // Without the empty line, what follows would still belong to the last point.
  if (!words.trim()) { const put = from > 1 && text[from - 2] !== '\n' ? '\n' : ''; return { from, to, put, start: from + put.length, end: from + put.length }; }
  const put = `\n${space}${point ?? `${+number + 1}${dot}`}${gap}${box ? '[ ] ' : ''}`;
  return { from: at, to: at, put, start: at + put.length, end: at + put.length };
}

/** Ticks what stands on that line, or takes the tick away. A line without a box stays as it is. */
export const tick = (text: string, line: number): string =>
  text.split('\n').map((l, n) => (n === line ? l.replace(BOX, (_, a, x, b) => a + (x === ' ' ? 'x' : ' ') + b) : l)).join('\n');

/** The text with `sign(line)` behind every box, so that the drawn box knows its line. */
export const signed = (text: string, sign: (line: number) => string): string =>
  text.split('\n').map((l, n) => l.replace(BOX, (all) => `${all} ${sign(n)}`)).join('\n');

export function ticked(text: string): { done: number; all: number } {
  let code = false, done = 0, all = 0;
  for (const line of text.split('\n')) {
    if (FENCE.test(line)) code = !code;
    const box = code ? null : line.match(BOX);
    if (box) { all++; if (box[2] !== ' ') done++; }
  }
  return { done, all };
}

/** Whether a note has anything that looks different when it is read. */
export const shaped = (text: string): boolean =>
  /^\s*(?:#{1,6}\s+\S|(?:[-*+]|\d+[.)])\s+\S|>|```|~~~|\|.+\|)/m.test(text) || /\*\*\S[^\n]*?\*\*|https?:\/\/\S/.test(text);

/** The words alone, for lists and search. */
export const plain = (text: string): string => text.split('\n').filter((l) => !FENCE.test(l))
  .map((l) => l.replace(/^(?:\s*>)+\s?/, '').match(LINE)![5].replace(/\[([^\]]+)\]\([^)\s]+\)/g, '$1').replace(/\*\*(\S[^\n]*?)\*\*/g, '$1').replace(/(^|\s)\*(\S[^*\n]*?)\*(?=\W|$)/g, '$1$2').replace(/`([^`]+)`/g, '$1').trim())
  .filter(Boolean).join('\n');
