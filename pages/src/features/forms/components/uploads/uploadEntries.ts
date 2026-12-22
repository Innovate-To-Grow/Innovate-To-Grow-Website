import type {OwnResponseFile} from '@/features/forms/api';
import {FAILED_UPLOAD, PENDING_UPLOAD} from '../extensions/extensionRules';
import type {InstanceStore} from '../extensions/extensionContext';
import type {FieldValue} from '../state/model/formState';
import {errorStatus} from '../verification/requestErrors';

export type UploadStatus = 'uploading' | 'done' | 'failed' | 'removing';

/** One chosen file of a file question: its upload, progress, result or error (kept per form instance). */
export interface UploadEntry {
  key: string;
  name: string;
  size: number;
  type: string;
  status: UploadStatus;
  /** 0..1 while uploading. */
  progress: number;
  uploadId: string | null;
  error: string | null;
  /** A failed upload that may succeed when tried again (network trouble, a busy server). */
  retryable: boolean;
  /** Kept for a retry and for a local image preview; never sent anywhere else. */
  file: File | null;
  /**
   * A file the answer already held when the question was shown (an earlier response being edited): it is attached
   * to that response on the server, so removing it only takes it out of this answer.
   */
  kept?: boolean;
}

/** Instance memory key prefix of every file question's entries. */
export const STORE_PREFIX = 'uploads:';
const MARKER = /^(pending|failed):/;

/** What a file question's answer holds for one entry: its upload id once uploaded, else a marker. */
export function answerToken(entry: UploadEntry): string {
  if (entry.uploadId && (entry.status === 'done' || entry.status === 'removing')) return entry.uploadId;
  return `${entry.status === 'uploading' ? PENDING_UPLOAD : FAILED_UPLOAD}${entry.key}`;
}

export const sameList = (left: string[], right: FieldValue): boolean =>
  Array.isArray(right) && left.length === right.length && left.every((token, index) => token === right[index]);

/** Bytes held by every file question of this form instance (failed uploads hold none). */
export function heldBytes(store: InstanceStore): number {
  let total = 0;
  for (const [key, value] of store.values) {
    if (!key.startsWith(STORE_PREFIX)) continue;
    for (const entry of value as UploadEntry[]) if (entry.status !== 'failed') total += entry.size;
  }
  return total;
}

/** A failed upload worth retrying: the network, a busy server or a rate limit (not a refused file). */
export const retryableError = (error: unknown): boolean => {
  const status = errorStatus(error);
  return status === null || status === 429 || status >= 500;
};

/** Most kept-file descriptions remembered at once (only the member's own response files are ever added). */
const KEPT_LIMIT = 200;
const keptFiles = new Map<string, OwnResponseFile>();

/**
 * Remembers the names and sizes of an own response's files (from `GET …/responses/<id>/`), so the response's kept
 * files show their real names when it is edited. Only metadata the server sent for the signed-in owner.
 */
export function rememberKeptFiles(files: Record<string, OwnResponseFile[]> | undefined): void {
  for (const list of Object.values(files ?? {})) {
    for (const file of Array.isArray(list) ? list : []) {
      if (!file || typeof file.upload_id !== 'string' || !file.upload_id) continue;
      keptFiles.delete(file.upload_id);
      keptFiles.set(file.upload_id, file);
    }
  }
  while (keptFiles.size > KEPT_LIMIT) keptFiles.delete(keptFiles.keys().next().value as string);
}

/** Forgets every remembered kept-file description (tests; a visitor change). */
export const forgetKeptFiles = (): void => keptFiles.clear();

/**
 * Upload ids in the answer that no entry stands for, as kept files: an earlier response loaded for editing brings
 * its files back as ids only. Listing them lets the member see, count and remove them, and keeps them in the answer
 * when another file is added.
 */
export function keptEntries(value: FieldValue, entries: UploadEntry[]): UploadEntry[] {
  const known = new Set(entries.map(answerToken));
  const ids = [...new Set(Array.isArray(value) ? value : [])].filter((id) => !known.has(id) && !MARKER.test(id));
  const already = entries.filter((entry) => entry.kept).length;
  let unnamed = already;
  return ids.map((id) => {
    const meta = keptFiles.get(id);
    const name = typeof meta?.name === 'string' && meta.name.trim() ? meta.name : `Previously uploaded file ${(unnamed += 1)}`;
    return keptEntry(id, name, meta);
  });
}

function keptEntry(id: string, name: string, meta: OwnResponseFile | undefined): UploadEntry {
  return {
    key: `kept-${id}`,
    name,
    size: typeof meta?.size === 'number' && meta.size > 0 ? meta.size : 0,
    type: typeof meta?.content_type === 'string' ? meta.content_type : '',
    status: 'done',
    progress: 1,
    uploadId: id,
    error: null,
    retryable: false,
    file: null,
    kept: true,
  };
}
