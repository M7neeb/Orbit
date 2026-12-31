import { expect, it } from 'vitest';
import { shortName } from '../src/lib/names';

it('calls models by the part a person says', () => {
  const names: [string, string][] = [
    ['Qwen4-35B-A3B-abliterated-UD-IQ4_XS', 'Qwen4-35B-A3B'], ['Qwen4-35B', 'Qwen4-35B'], ['coder', 'coder'], ['writer-best:latest', 'writer-best'],
    ['hf.co/TheDrummer/Rocinante-XL-16B-v1-GGUF:Q4_K_M', 'Rocinante-XL-16B-v1'], ['huihui_ai/gemma-4-abliterated:12b', 'gemma-4 12b'],
    ['huihui_ai/qwen3-vl-abliterated:8b-instruct-q4_K_M', 'qwen3-vl 8b'], ['huihui_ai/qwen3.5-abliterated:9b-OmniCoder', 'qwen3.5 9b-OmniCoder'], ['Q4', 'Q4'],
  ];
  for (const [long, short] of names) expect(shortName(long)).toBe(short);
});
