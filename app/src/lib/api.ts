export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly detail: unknown = null) { super(message); }
}
/** Called when the PC does not know this phone, or no longer. */
export const unknown = { phone: () => {} };
export const OFFLINE = 'ORBIT does not answer. Is the PC on and ORBIT running?';

async function send(path: string, body?: unknown, method?: string, signal?: AbortSignal, keepalive = false, headers: Record<string, string> = {}): Promise<Response> {
  let response: Response;
  const text = body === undefined ? undefined : JSON.stringify(body);
  try {
    response = await fetch(path, {
      method: method ?? (body === undefined ? 'GET' : 'POST'), signal, credentials: 'same-origin', cache: 'no-store',
      headers: body === undefined ? headers : { ...headers, 'Content-Type': 'application/json' }, body: text,
      // Browsers finish such a request after the page is gone, but refuse more than 64 kB of them.
      keepalive: keepalive && (text?.length ?? 0) < 20_000,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError(OFFLINE, 0);
  }
  if (response.ok || response.status === 304) return response;
  if (response.status === 401) unknown.phone();
  if (response.status === 401) throw new ApiError('This phone is not connected to ORBIT yet.', 401);
  const detail = await response.json().then((b) => b?.detail, () => null);
  throw new ApiError(typeof detail === 'string' ? detail : `ORBIT could not do that (error ${response.status}).`, response.status, detail);
}

export const api = async <T>(path: string, body?: unknown, method?: string, keepalive = false): Promise<T> => (await send(path, body, method, undefined, keepalive)).json();

const seen = new Map<string, { path: string; tag: string; data: unknown }>();
/** For long lists that are asked for often. Gives back the very same object when nothing has changed, so nothing is drawn again. */
export async function again<T>(path: string): Promise<T> {
  const place = path.split('?')[0], before = seen.get(place), known = before?.path === path ? before : undefined;
  const response = await send(path, undefined, undefined, undefined, false, known && { 'If-None-Match': known.tag });
  if (known && response.status === 304) return known.data as T;
  const data: T = await response.json(), tag = response.headers.get('etag');
  if (tag) seen.set(place, { path, tag, data });
  return data;
}

/** Reads one JSON object per line. The server sends something at least every ten seconds, so silence means the line is dead. */
export async function* lines<T>(path: string, body: unknown, signal: AbortSignal, silence = 30_000): AsyncGenerator<T> {
  const response = await send(path, body, undefined, signal);
  const reader = response.body!.getReader(), decoder = new TextDecoder();
  let rest = '';
  try {
    for (;;) {
      let timer = 0;
      const quiet = new Promise<never>((_, fail) => { timer = window.setTimeout(() => fail(new ApiError(OFFLINE, 0)), silence); });
      const { done, value } = await Promise.race([reader.read(), quiet]).finally(() => clearTimeout(timer));
      if (done) return;
      const parts = (rest + decoder.decode(value, { stream: true })).split('\n');
      rest = parts.pop()!;
      for (const part of parts) if (part) yield JSON.parse(part) as T;
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}
