import {createContext} from 'react';
import type {OwnResponseFile} from '@/features/forms/api';
import {FAILED_UPLOAD, PENDING_UPLOAD} from '../extensions/extensionRules';
import type {InstanceStore} from '../extensions/extensionContext';
import type {FieldValue, FormState} from '../state/model/formState';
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

type FileAnswers = Pick<FormState, 'answers' | 'attachedFiles' | 'draftFiles'>;

/** Metadata belongs to this form instance only, and is reset with the answers. */
export const FileAnswersContext = createContext<FileAnswers | null>(null);

function uncountedBytes(saved: FileAnswers | null, counted: Set<string>): number {
  if (!saved) return 0;
  let total = 0;
  for (const [id, files] of Object.entries(saved.draftFiles ?? saved.attachedFiles ?? {})) {
    const answer = saved.answers[id];
    if (!Array.isArray(answer)) continue;
    for (const file of files) {
      if (!counted.has(file.upload_id) && answer.includes(file.upload_id)) total += file.size;
    }
  }
  return total;
}

/** Include restored files on unvisited pages, without counting an upload twice. */
export function heldBytes(store: InstanceStore, saved: FileAnswers | null): number {
  let total = 0;
  const counted = new Set<string>();
  for (const [key, value] of store.values) {
    if (!key.startsWith(STORE_PREFIX)) continue;
    const answer = saved?.answers[key.slice(STORE_PREFIX.length)];
    for (const entry of value as UploadEntry[]) {
      if (entry.status === 'failed') continue;
      if (saved && (!Array.isArray(answer) || !answer.includes(answerToken(entry)))) continue;
      total += entry.size;
      if (entry.uploadId) counted.add(entry.uploadId);
    }
  }
  return total + uncountedBytes(saved, counted);
}

/** A failed upload worth retrying: the network, a busy server or a rate limit (not a refused file). */
export const retryableError = (error: unknown): boolean => {
  const status = errorStatus(error);
  return status === null || status === 429 || status >= 500;
};

/** List restored uploads alongside new ones. Only submitted attachments are removed locally. */
export function restoredEntries(value: FieldValue, entries: UploadEntry[], files?: OwnResponseFile[], temporary = false): UploadEntry[] {
  const known = new Set(entries.map(answerToken));
  const ids = [...new Set(Array.isArray(value) ? value : [])].filter((id) => !known.has(id) && !MARKER.test(id));
  const already = entries.filter((entry) => entry.kept).length;
  let unnamed = already;
  return ids.map((id) => {
    const meta = files?.find((file) => file.upload_id === id);
    const name = typeof meta?.name === 'string' && meta.name.trim() ? meta.name : `Previously uploaded file ${(unnamed += 1)}`;
    return restoredEntry(id, name, meta, temporary);
  });
}

function restoredEntry(id: string, name: string, meta: OwnResponseFile | undefined, temporary: boolean): UploadEntry {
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
    kept: !temporary,
  };
}
