import { api, ApiError } from './api';

export type Weather = { now: { temp: number; text: string }; days: { date: string; min: number; max: number; rain: number; text: string }[]; place: string | null };
const KEY = 'orbit.geo';
const stored = () => { try { return JSON.parse(localStorage.getItem(KEY) ?? 'null') as string | null; } catch { return null; } };
const store = (value: string) => { try { localStorage.setItem(KEY, JSON.stringify(value)); } catch { /* then it is asked again next time */ } };
// The browser only gives a place on a safe address, such as the PC itself or the Tailscale one.
export const canLocate = () => !!navigator.geolocation && isSecureContext;

class Sky {
  data = $state.raw<Weather | null>(null);
  problem = $state('');
  /** ORBIT needs to know where this device is, or a city. */
  placeless = $state(false);
  denied = $state(stored() === 'denied');
  looking = $state(false);
  private asked = 0;

  /** At the start, so that a question about the weather finds the place already there. */
  start(): void { if (stored() === 'ok') void this.load(); }

  async load(): Promise<void> {
    const mine = ++this.asked;
    try {
      const data = await api<Weather>('/api/weather');
      if (mine !== this.asked) return;
      this.data = data;
      this.problem = '';
      this.placeless = false;
      // Allowed before: a trip shows up without asking again.
      if (!this.data.place && stored() === 'ok') void this.locate(false);
    } catch (error) {
      if (mine !== this.asked) return;
      this.placeless = error instanceof ApiError && error.status === 409;
      if (this.placeless) this.data = null;
      this.problem = this.placeless ? '' : error instanceof Error ? error.message : String(error);
    }
  }

  /** Sends where this device is, rounded to about a kilometre before it leaves the browser. */
  async locate(show = true): Promise<boolean> {
    if (!canLocate()) return false;
    this.looking = show;
    const found = await new Promise<GeolocationPosition | GeolocationPositionError>((done) => navigator.geolocation.getCurrentPosition(done, done, { maximumAge: 1_800_000, timeout: 15_000 }));
    this.looking = false;
    if (!('coords' in found)) {
      if (found.code === 1) { store('denied'); this.denied = true; }
      else if (show) this.problem = 'The place could not be found right now.';
      return false;
    }
    store('ok');
    this.denied = false;
    const round = (x: number) => Math.round(x * 100) / 100;
    const mine = ++this.asked;
    try {
      await api('/api/weather/location', { lat: round(found.coords.latitude), lon: round(found.coords.longitude) });
      const data = await api<Weather>('/api/weather');
      if (mine !== this.asked) return true;
      this.data = data;
      this.problem = '';
      this.placeless = false;
      return true;
    } catch (error) {
      if (show) this.problem = error instanceof Error ? error.message : String(error);
      return false;
    }
  }
}
export const sky = new Sky();
