/** "hf.co/someone/Qwen4-35B-A3B-abliterated-UD-IQ4_XS" is "Qwen4-35B-A3B" to a person. */
export function shortName(name: string): string {
  const last = name.split('/').at(-1)!.replace(/ \(Ollama\)$|\.gguf$|:latest$/i, ''), [base, tag = ''] = last.split(':');
  const plain = base.replace(/[-_.](?:gguf|abliterated|uncensored|instruct|ud|i?q\d\w*|bf?16|f(?:16|32))(?=$|[-_.])/gi, '');
  const kept = tag.replace(/[-_.]?(?:instruct|i?q\d\w*)/gi, '').replace(/^[-_.]+/, '');
  return (plain || base) + (kept ? ` ${kept}` : '');
}
