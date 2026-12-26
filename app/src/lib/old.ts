import { api } from './api';

const list = (key: string): Record<string, unknown>[] => {
  const found = JSON.parse(localStorage.getItem(key) ?? '[]');
  return Array.isArray(found) ? found : [];
};
/** Before 0.4 appointments and tasks were kept in the browser only. They move into the database once. */
export async function importOld(): Promise<void> {
  const keys = ['orbit.appts.v1', 'orbit.tasks'];
  try {
    if (keys.every((k) => localStorage.getItem(k) === null)) return;
    // The examples of that time were saved together with the first own entry.
    const events = list(keys[0]).filter((a) => !['1 Team-Check-in', '2 Projekt-Review', '3 Zahnarzt', '4 Messe-Besuch'].includes(`${a.id} ${a.t}`));
    const tasks = list(keys[1]).filter((t) => !['Projektidee skizzieren', 'E-Mails durchsehen', 'Backup prüfen'].includes(String(t.t)));
    await api('/api/plan/import', { events, tasks });
    for (const k of keys) {
      // A copy stays behind, in case an entry was too odd to be taken over.
      localStorage.setItem(`${k}.moved`, localStorage.getItem(k) ?? '');
      localStorage.removeItem(k);
    }
  } catch { /* nothing is removed, and it is tried again at the next start */ }
}
