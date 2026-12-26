import { api, unknown } from './api';

const read = (key: string) => { try { return localStorage.getItem(key); } catch { return null; } };

/** What only concerns the device this page runs on. */
class Device {
  /** A calmer brain for a weak graphics card or a phone that gets warm. */
  low = $state(read('orbit.low') === '1');
  /** True on a phone: accounts, keys and the model are changed at the PC only. Null until the server has said so. */
  remote = $state<boolean | null>(null);

  /** False on a phone the PC does not know (yet). */
  paired = $state(false);
  /** The PC did not answer. It is asked again every few seconds. */
  offline = $state(false);
  /** Opened under another name than the PC's own, so probably on a phone. Then nothing is drawn before the PC has answered. */
  readonly away = !['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  private timer = 0;

  constructor() {
    unknown.phone = () => { if (this.remote && this.paired) { this.paired = false; location.reload(); } };
    void this.ask();
  }
  async ask(): Promise<void> {
    clearTimeout(this.timer);
    try {
      const me = await api<{ remote: boolean; paired: boolean }>('/api/phone/me');
      [this.remote, this.paired, this.offline] = [me.remote, me.paired, false];
    } catch {
      this.offline = true;
      this.timer = window.setTimeout(() => void this.ask(), 3000);
    }
  }
  setLow(on: boolean): void {
    this.low = on;
    try { localStorage.setItem('orbit.low', on ? '1' : '0'); } catch { /* then it lasts until the page closes */ }
  }
}
export const device = new Device();
