import { describe, expect, it } from 'vitest';
import { paint } from '../src/lib/highlight';

const plain = (html: string) => html.replace(/<\/?i[^>]*>/g, '').replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&quot;', '"').replaceAll('&amp;', '&');

describe('coloured code', () => {
  it('never changes the text and lets no markup through', () => {
    for (const code of ['def a(x):\n    return "b" # c & d', "it's fine, don't", '<img src=x onerror=alert(1)>', '`${a}` /* open', 'x = 0xFF + 1_000.5e3 // end', '', '"never closed\nnext']) {
      expect(plain(paint(code))).toBe(code);
      expect(paint(code)).not.toMatch(/<(?!\/?i[ >])/);
    }
  });
  it('finds comments, texts, numbers, keywords and calls', () => {
    const out = paint('const n = load("a", 12); // why');
    for (const part of ['<i class="k">const</i>', '<i class="f">load</i>', '<i class="s">&quot;a&quot;</i>', '<i class="n">12</i>', '<i class="c">// why</i>']) expect(out).toContain(part);
    expect(paint("it's")).toBe("it's");
  });
});
