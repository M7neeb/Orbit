export type Rights = { hosts: string[]; secrets: { name: string; host: string }[]; scripts: boolean };
export type Skill = {
  name: string; description: string; enabled: boolean; confirmed: boolean; source: string; broken: string | null;
  perms: Rights; files: number; secrets_set: string[];
};
export type FullSkill = Skill & { instructions: string; scripts: string[]; own: Rights; extra: { hosts: string[]; scripts: boolean } };
export type Preview = { staging: string; name: string; description: string; source: string; perms: Rights; files: number; update: boolean; grew: boolean };

const SOURCES: Record<string, string> = {
  file: 'From a file', own: 'Written by you', folder: 'From its folder',
  // How versions up to 0.14 saved it.
  Datei: 'From a file', eigen: 'Written by you', Ordner: 'From its folder',
};
export const from = (source: string) => SOURCES[source] ?? `From ${source}`;
export const files = (n: number) => (n === 1 ? '1 file' : `${n} files`);
export const words = (text: string) => text.split(/[\s,;]+/).filter(Boolean);

/** What a skill may do, in full sentences: this is what the owner agrees to. */
export function rights(p: Rights): string[] {
  const out: string[] = [];
  if (p.hosts.length) out.push(`It may read from these websites and send them what the job needs: ${p.hosts.join(', ')}.`);
  if (p.secrets.length) out.push(`It uses these secret keys: ${p.secrets.map((s) => `${s.name} (only for ${s.host})`).join(', ')}.${p.scripts ? ' Its scripts get them too.' : ''}`);
  if (p.scripts) out.push('It may run scripts on this PC. ORBIT asks at the PC every time. A script you allow can do anything a program on the PC can do.');
  return out.length ? out : ['Only its instructions and its own files. No websites, no scripts.'];
}
