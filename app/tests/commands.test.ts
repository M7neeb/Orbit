import { expect, it } from 'vitest';
import { fullness, offers, parse } from '../src/lib/commands';

it('tells commands from messages', () => {
  expect(parse('/compact')).toMatchObject({ command: { name: 'compact' }, rest: '' });
  expect(parse(' /Compact  the dates\nand names ')).toMatchObject({ command: { name: 'compact' }, rest: 'the dates\nand names' });
  for (const text of ['/new idea for the garden', '/etc/hosts', 'use /compact', '/', '/pdf make one', '/compactor']) expect(parse(text)).toBeNull();
});

it('offers what fits, with skills behind the commands', () => {
  const skills = [{ name: 'pdf-tools', what: '' }, { name: 'new', what: 'a skill of the same name' }];
  expect(offers('/', skills)).toHaveLength(11);
  expect(offers('/re', skills).map((c) => c.name)).toEqual(['retry', 'rename']);
  expect(offers('/pdf-', skills).map((c) => c.name)).toEqual(['pdf-tools']);
  for (const text of ['', 'hello', '/compact ', '/compact the', '/zzz']) expect(offers(text, skills)).toEqual([]);
});

it('says how full the chat is', () => {
  expect(fullness({ prompt_tokens: 3000, output_tokens: 1096, context: 8192 })).toContain('4.1k of 8.2k tokens, 50%');
  expect(fullness(null)).toContain('Ask something first');
});
