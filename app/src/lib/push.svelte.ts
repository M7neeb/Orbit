import { api } from './api';

const possible = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
export const iphone = /iPhone|iPad/.test(navigator.userAgent);
const bytes = (key: string) => Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (key.length % 4)) % 4)), (c) => c.charCodeAt(0));
const text = (key: ArrayBuffer | null) => btoa(String.fromCharCode(...new Uint8Array(key ?? new ArrayBuffer(0)))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

/** Notifications on this phone. */
class Push {
  state = $state<NotificationPermission | 'impossible'>(possible ? Notification.permission : 'impossible');
  /** The PC has this phone's address. Allowed alone is not enough. */
  on = $state(false);

  private worker: Promise<unknown> | null = null;
  /** The part that receives notifications and keeps ORBIT's page for when the PC is off. Wanted before a phone is connected. */
  register(): Promise<unknown> {
    return (this.worker ??= navigator.serviceWorker ? navigator.serviceWorker.register('/sw.js').catch((error) => { this.worker = null; throw error; }) : Promise.resolve());
  }

  /** Once per start of the page, on a connected phone. */
  start(): () => void {
    void this.sync().catch(() => {});
    // While ORBIT is on the screen, the PC does not send what can be seen anyway.
    const tell = () => void api('/api/phone/active', { visible: !document.hidden }, undefined, true).catch(() => {});
    tell();
    const timer = setInterval(() => { if (!document.hidden) tell(); }, 30_000);
    document.addEventListener('visibilitychange', tell);
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', tell); };
  }

  /** Phones only show the question after a tap. */
  async ask(): Promise<void> {
    if (!possible) return;
    this.state = await Notification.requestPermission();
    await this.sync();
  }
  /** Tells the PC where to send them. Done at every start, because phones change the address by themselves. */
  async sync(): Promise<void> {
    if (!possible || Notification.permission !== 'granted') return;
    await this.register();
    const worker = await navigator.serviceWorker.ready, { key } = await api<{ key: string }>('/api/push/key');
    let there = await worker.pushManager.getSubscription();
    if (there && text(there.options.applicationServerKey) !== key) {
      await there.unsubscribe();
      there = null;
    }
    there ??= await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
    await api('/api/push/subscribe', there.toJSON());
    this.on = true;
  }
}
export const push = new Push();
