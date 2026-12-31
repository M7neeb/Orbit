/** Photos and files on their way into a message. */
import { ApiError, OFFLINE } from './api';

export type Sent = { id: string; name: string; kind: 'picture' | 'text'; size: number };
export const MOST = 8;
/** Longer edges bring a model nothing, and a phone photo would take minutes over a slow line. */
const EDGE = 1600, SMALL = 1_200_000;
const PLAIN = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];

/** A photo in a size and kind every model takes. The place where it was taken does not go along. */
async function smaller(file: File): Promise<Blob> {
  if (!file.type.startsWith('image/') || file.type === 'image/gif') return file;
  let picture: ImageBitmap;
  try { picture = await createImageBitmap(file); } catch { return file; }
  const k = Math.min(1, EDGE / Math.max(picture.width, picture.height));
  if (k === 1 && file.size < SMALL && file.type === 'image/png') { picture.close(); return file; }
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [Math.round(picture.width * k), Math.round(picture.height * k)];
  const draw = canvas.getContext('2d')!;
  // Clear parts of a picture would turn black.
  draw.fillStyle = '#fff';
  draw.fillRect(0, 0, canvas.width, canvas.height);
  draw.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  const made = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', 0.88));
  return made && (made.size < file.size || !PLAIN.includes(file.type)) ? made : file;
}

export async function upload(file: File): Promise<Sent> {
  const body = await smaller(file);
  let response: Response;
  try {
    response = await fetch(`/api/chat/files?name=${encodeURIComponent(file.name || 'Photo')}`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream' }, body });
  } catch { throw new ApiError(OFFLINE, 0); }
  const answer = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(typeof answer?.detail === 'string' ? answer.detail : `This file could not be added (error ${response.status}).`, response.status);
  return answer;
}
export const link = (file: Sent) => `/api/chat/files/${encodeURIComponent(file.id)}`;
