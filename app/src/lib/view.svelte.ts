/** Which screen is open. It lives in the address, so a reload and the back button work. */
export type Screen = 'brain' | 'chat';

const read = (): { screen: Screen; chat: string | null } => {
  const [, screen, id] = location.hash.match(/^#\/(brain|chat)(?:\/(.+))?$/) ?? [];
  return { screen: (screen as Screen) ?? 'brain', chat: id ? decodeURIComponent(id) : null };
};

class View {
  screen = $state<Screen>(read().screen);
  readonly start = read().chat;
  onBack: (chat: string | null) => void = () => {};

  constructor() {
    addEventListener('popstate', () => {
      const now = read();
      this.screen = now.screen;
      this.onBack(now.chat);
    });
  }

  /** Remembers the open chat without adding a step to the history when only its number became known. */
  go(screen: Screen, chat: string | null, replace = false): void {
    this.screen = screen;
    const hash = `#/${screen}${chat ? '/' + encodeURIComponent(chat) : ''}`;
    if (location.hash !== hash) history[replace ? 'replaceState' : 'pushState'](null, '', hash);
  }
}
export const view = new View();
