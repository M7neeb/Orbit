// @vitest-environment jsdom
import { expect, it } from 'vitest';
import { render } from '../src/lib/markdown';

it('shows what models write', () => {
  const html = render('**Hi**\n\n- one\n- two\n\n```js\nif (a < b) {}\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |');
  for (const part of ['<strong>Hi</strong>', '<li>one</li>', 'a &lt; b', '<td>1</td>']) expect(html).toContain(part);
});

it('lets nothing through that runs or loads something', () => {
  const box = document.createElement('div');
  box.innerHTML = render(['<script>x()</script>', '<img src="https://evil.test/?q=secret" onerror="x()">', '![a](https://evil.test/b.png) [go](javascript:x())',
    '<a href="https://ok.test" onclick="x()">ok</a>', '<iframe src="x"></iframe>', '<style>*{}</style>', '<p style="background:url(https://evil.test)">t</p>'].join('\n\n'));
  expect(box.querySelectorAll('script, img, iframe, style, [onerror], [onclick], [style], [href^="javascript"]')).toHaveLength(0);
  expect(box.innerHTML).toContain('<a href="https://ok.test" target="_blank" rel="noopener noreferrer">ok</a>');
});

it('survives an answer that is cut in the middle', () => {
  const full = '# Title\n\nText with `code` and **bold**.\n\n```py\nprint(1)\n```\n\n1. a\n2. b';
  for (let i = 0; i <= full.length; i++) expect(typeof render(full.slice(0, i))).toBe('string');
});

it('keeps the number a list starts with and the side of a column', () => {
  expect(render('3. three\n4. four')).toContain('<ol start="3">');
  expect(render('| a |\n|--:|\n| 1 |')).toContain('<td align="right">');
});
