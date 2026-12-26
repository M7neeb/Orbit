import { api } from './api';

const read = (key: string) => { try { return localStorage.getItem(key); } catch { return null; } };

/** What only concerns the device this page runs on. */
class Device {
  /** A calmer brain for a weak graphics card or a phone that gets warm. */
  low = $state(read('orbit.low') === '1');
  /** True on a phone: accounts, keys and the model are changed at the PC only. Null until the server has said so. */
  remote = $state<boolean | null>(null);

  constructor() {
    void this.ask();
  }
  private async ask(): Promise<void> {
    try {
      this.remote = (await api<{ remote: boolean }>('/api/phone/me')).remote;
    } catch {
      setTimeout(() => void this.ask(), 3000);
    }
  }
  setLow(on: boolean): void {
    this.low = on;
    try { localStorage.setItem('orbit.low', on ? '1' : '0'); } catch { /* then it lasts until the page closes */ }
  }
}
export const device = new Device();
