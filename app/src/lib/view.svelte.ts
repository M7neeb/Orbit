/** Which screen is open, and what in it. It lives in the address, so a reload and the back button work. */
const SCREENS = ['brain', 'chat', 'calendar', 'tasks', 'notes', 'mail', 'web', 'memory', 'pc', 'settings'] as const;
export type Screen = (typeof SCREENS)[number];
/** These two show the open chat; every other screen has its own things to open. */
export const showsChat = (screen: Screen) => screen === 'brain' || screen === 'chat';

const read = (): { screen: Screen; item: string | null } => {
  const [, name, id] = location.hash.match(/^#\/([a-z]+)(?:\/(.+))?$/) ?? [];
  const screen = SCREENS.find((s) => s === name);
  if (!screen) return { screen: 'brain', item: null };
  try {
    return { screen, item: id ? decodeURIComponent(id) : null };
  } catch {
    return { screen, item: null };
  }
};

/** Where the thing behind a dot of the brain is shown: its screen, what to open there, and what that is called. */
export function placeOf(id: string): [Screen, string, string] | null {
  const [group, key] = id.split(/:(.*)/);
  if (group === 'chats') return ['chat', key, 'Open chat'];
  if (group === 'notes' && /^b\d+:/.test(key)) return ['memory', key, 'Read note'];
  if (group === 'notes') return ['notes', key, 'Open note'];
  if (group === 'facts') return ['memory', key, 'Open in Memory'];
  if (group === 'projects') return ['tasks', 'p' + key, 'Show its tasks'];
  if (group === 'plans') return key[0] === 't' ? ['tasks', key.slice(1), 'Open task'] : ['calendar', key, 'Open appointment'];
  return null;
}

class View {
  screen = $state<Screen>(read().screen);
  /** The open note, day or task. Null on the brain and the chat. */
  item = $state<string | null>(showsChat(read().screen) ? null : read().item);
  readonly start = showsChat(read().screen) ? read().item : null;
  onBack: (chat: string | null) => void = () => {};

  constructor() {
    addEventListener('popstate', () => {
      const now = read();
      this.screen = now.screen;
      this.item = showsChat(now.screen) ? null : now.item;
      if (showsChat(now.screen)) this.onBack(now.item);
    });
  }

  /** `replace` changes the address without adding a step to the history. */
  go(screen: Screen, item: string | null = null, replace = false): void {
    this.screen = screen;
    this.item = showsChat(screen) ? null : item;
    const hash = `#/${screen}${item ? '/' + encodeURIComponent(item) : ''}`;
    if (location.hash === hash) return;
    if (replace) history.replaceState(history.state, '', hash);
    else history.pushState({ inside: true }, '', hash);
  }
  /** One step back; an address that was opened directly has nothing of ORBIT behind it. */
  back(): void {
    if (history.state?.inside) history.back();
    else this.go(this.screen, null, true);
  }
}
export const view = new View();
