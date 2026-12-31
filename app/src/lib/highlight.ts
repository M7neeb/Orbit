/** Colours for code. One set of rules for all languages: comments, texts, numbers and the common keywords. */
const WORDS = new Set(('abstract and as assert async await begin bool boolean break case catch char class const constructor continue def default defer del delete do done double echo elif else elsif end ensure enum except export extends '
  + 'extern false fi final finally float fn for foreach from func function global go goto if implements impl import in include instanceof int interface is lambda let long loop match mod module mut namespace new nil None not null '
  + 'operator or override package pass private protected protocol pub public raise readonly ref require return self Self short signal sizeof static string struct super switch template then this throw throws trait true True False try '
  + 'type typedef typeof union unless unsafe unsigned until use using val var virtual void volatile when where while with yield select insert update join on group order by table create into values set limit').split(' '));
const PART = /(\/\*[\s\S]*?(?:\*\/|$)|<!--[\s\S]*?(?:-->|$)|"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|(?:\/\/|--|#(?![0-9a-fA-F]{3,8}\b|include|define|if|end|else))[^\n]*)|("(?:\\[\s\S]|[^"\\\n])*"?|'(?:\\[\s\S]|[^'\\\n])*'?|`(?:\\[\s\S]|[^`\\])*`?)|(\b(?:0x[\da-fA-F]+|\d[\d_]*(?:\.\d+)?(?:e[+-]?\d+)?)\b)|([A-Za-z_$][\w$]*)(\s*\()?/g;
const safe = (text: string) => text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);

export function paint(code: string): string {
  let out = '', at = 0;
  for (const m of code.matchAll(PART)) {
    // An apostrophe inside a word begins no text.
    if (m[2]?.startsWith("'") && /\w/.test(code[m.index - 1] ?? '')) continue;
    out += safe(code.slice(at, m.index));
    const [all, comment, text, number, word, call] = m;
    const kind = comment ? 'c' : text ? 's' : number ? 'n' : word && WORDS.has(word) ? 'k' : word && call ? 'f' : '';
    out += !kind ? safe(all) : kind === 'f' || (kind === 'k' && call) ? `<i class="${kind}">${safe(word)}</i>${safe(call)}` : `<i class="${kind}">${safe(all)}</i>`;
    at = m.index + all.length;
  }
  return out + safe(code.slice(at));
}
