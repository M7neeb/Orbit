export type Command = { name: string; what: string; /** What may follow the name. */ more?: string; /** Also works while ORBIT is answering. */ always?: boolean };
export const COMMANDS: Command[] = [
  { name: 'compact', what: 'Sum up this chat so ORBIT has room again', more: 'what to keep' },
  { name: 'new', what: 'Start a new chat', always: true },
  { name: 'context', what: 'Show how full this chat is', always: true },
  { name: 'brains', what: 'Choose the brains and repos for this chat', always: true },
  { name: 'project', what: 'Choose the repo to work on in this chat', always: true },
  { name: 'internet', what: 'Turn the internet on or off for this chat', always: true },
  { name: 'think', what: 'Turn thinking first on or off', always: true },
  { name: 'model', what: 'Choose the model and its context', always: true },
  { name: 'retry', what: 'Write the last answer again' },
  { name: 'rename', what: 'Give this chat a name', more: 'name' },
];

/** "/compact the dates" is a command with the rest behind it. Anything else is a message. */
export function parse(text: string): { command: Command; rest: string } | null {
  const [, name, rest = ''] = /^\/([a-z]+)(?:\s+([\s\S]*))?$/i.exec(text.trim()) ?? [];
  const command = COMMANDS.find((c) => c.name === name?.toLowerCase());
  return command && (command.more || !rest) ? { command, rest: rest.trim() } : null;
}

/** What fits while the name is still being typed. Skills are asked for in the same way. */
export function offers(text: string, skills: Command[]): Command[] {
  const typed = /^\/([\w-]*)$/.exec(text)?.[1].toLowerCase();
  if (typed === undefined) return [];
  const all = [...COMMANDS, ...skills.filter((s) => !COMMANDS.some((c) => c.name === s.name))];
  return all.filter((c) => c.name.startsWith(typed));
}

const short = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));
export function fullness(stats: { prompt_tokens: number; output_tokens: number; context: number } | null | undefined): string {
  if (!stats?.context || !stats.prompt_tokens) return 'Nothing to show yet. Ask something first.';
  const used = stats.prompt_tokens + stats.output_tokens;
  return `The last answer took ${short(used)} of ${short(stats.context)} tokens, ${Math.round((used / stats.context) * 100)}%. ORBIT sums the chat up by itself before it runs out of room.`;
}
