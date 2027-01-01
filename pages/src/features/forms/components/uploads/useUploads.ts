import {useCallback, useContext, useEffect, useMemo} from 'react';
import {deleteFormUpload, uploadFormFile, type FormQuestionItem} from '@/features/forms/api';
import {useFormExtension, useInstanceState} from '../extensions/extensionContext';
import type {FieldValue} from '../state/model/formState';
import {errorStatus, isCancelled, requestErrorMessage} from '../verification/requestErrors';
import {
  answerToken,
  FileAnswersContext,
  heldBytes,
  restoredEntries,
  retryableError,
  sameList,
  STORE_PREFIX,
  type UploadEntry,
} from './uploadEntries';
import {checkFiles, uploadLimits} from './uploadRules';

export type {UploadEntry, UploadStatus} from './uploadEntries';

const MB = 1024 * 1024;
let sequence = 0;

/**
 * The files of one file question: checked before upload, each uploaded as soon as it is chosen with its own progress
 * (cancelled when removed or when the form goes away), retried or removed (a temporary upload is deleted on the
 * server). Previews upload nothing.
 */
export function useUploads(item: FormQuestionItem, value: FieldValue, onChange: (value: FieldValue) => void) {
  const {slug, versionId, preview, store, available, maxTotalUploadMb} = useFormExtension();
  const saved = useContext(FileAnswersContext);
  const attached = saved?.attachedFiles?.[item.id];
  const temporary = saved?.draftFiles?.[item.id];
  const [entries, setEntries] = useInstanceState<UploadEntry[]>(`${STORE_PREFIX}${item.id}`, []);
  const [problems, setProblems] = useInstanceState<string[]>(`upload-problems:${item.id}`, []);
  const limits = useMemo(() => uploadLimits(item), [item]);
  const maxTotalBytes = maxTotalUploadMb > 0 ? maxTotalUploadMb * MB : 0;

  /** Changes the entries and, when that changes what is uploaded, the answer. */
  const commit = useCallback(
    (update: (current: UploadEntry[]) => UploadEntry[]) => {
      let next: UploadEntry[] = [];
      let before: string[] = [];
      setEntries((current) => {
        before = current.map(answerToken);
        next = update(current);
        return next;
      });
      const after = next.map(answerToken);
      if (!sameList(after, before)) onChange(after);
    },
    [onChange, setEntries],
  );

  const patch = useCallback(
    (key: string, changes: Partial<UploadEntry>) =>
      commit((current) => current.map((entry) => (entry.key === key ? {...entry, ...changes} : entry))),
    [commit],
  );
  const drop = useCallback((key: string) => commit((current) => current.filter((entry) => entry.key !== key)), [commit]);

  const start = useCallback(
    (entry: UploadEntry) => {
      if (preview || !entry.file) {
        patch(entry.key, {status: 'done', progress: 1, uploadId: `preview-${entry.key}`});
        return;
      }
      const controller = new AbortController();
      const epoch = store.epoch;
      const current = () => store.epoch === epoch;
      store.controllers.add(controller);
      store.values.set(`upload-controller:${entry.key}`, controller);
      const progress = (fraction: number) => {
        if (current()) setEntries((list) => list.map((one) => (one.key === entry.key ? {...one, progress: fraction} : one)));
      };
      uploadFormFile(slug, {version_id: versionId, field_id: item.id, file: entry.file}, progress, controller.signal)
        .then((upload) => {
          if (current()) patch(entry.key, {status: 'done', progress: 1, uploadId: upload.id, error: null});
        })
        .catch((error: unknown) => {
          if (!current() || isCancelled(error)) return;
          const message = requestErrorMessage(error, `We couldn't upload ${entry.name}. Please try again.`);
          patch(entry.key, {status: 'failed', error: message, retryable: retryableError(error)});
        })
        .finally(() => {
          store.controllers.delete(controller);
          store.values.delete(`upload-controller:${entry.key}`);
        });
    },
    [item.id, patch, preview, setEntries, slug, store, versionId],
  );

  const add = useCallback(
    (files: File[]) => {
      if (!files.length || (!available && !preview)) return;
      const check = checkFiles({files, limits, held: entries.length, usedBytes: heldBytes(store, saved), maxTotalBytes});
      setProblems(check.problems);
      const added = check.accepted.map<UploadEntry>((file) => ({
        key: `upload-${(sequence += 1)}`,
        name: file.name,
        size: file.size,
        type: file.type,
        status: 'uploading',
        progress: 0,
        uploadId: null,
        error: null,
        retryable: true,
        file,
      }));
      if (!added.length) return;
      commit((current) => [...current, ...added]);
      added.forEach(start);
    },
    [available, commit, entries.length, limits, maxTotalBytes, preview, saved, setProblems, start, store],
  );

  const retry = useCallback(
    (entry: UploadEntry) => {
      const again = {...entry, status: 'uploading' as const, progress: 0, error: null};
      patch(entry.key, again);
      start(again);
    },
    [patch, start],
  );

  const remove = useCallback(
    async (entry: UploadEntry) => {
      setProblems([]);
      if (entry.status === 'uploading') (store.values.get(`upload-controller:${entry.key}`) as AbortController | undefined)?.abort();
      // Nothing to delete on the server: not uploaded, a preview, or a kept file attached to the earlier response.
      if (entry.status !== 'done' || !entry.uploadId || preview || entry.kept) {
        drop(entry.key);
        return;
      }
      patch(entry.key, {status: 'removing', error: null});
      try {
        await deleteFormUpload(slug, entry.uploadId);
      } catch (error: unknown) {
        // Already gone (expired or removed elsewhere): it is not part of the answer either way.
        if (errorStatus(error) !== 404) {
          patch(entry.key, {status: 'done', error: requestErrorMessage(error, "We couldn't remove this file. Please try again.")});
          return;
        }
      }
      drop(entry.key);
    },
    [drop, patch, preview, setProblems, slug, store],
  );

  // An upload can become an attachment without a remount of the form store (submit, then edit).
  useEffect(() => {
    const tokens = new Set(Array.isArray(value) ? value : []);
    const keep = (entry: UploadEntry) => tokens.has(answerToken(entry))
      && (entry.kept || !attached?.some((file) => file.upload_id === entry.uploadId));
    const missing = (list: UploadEntry[]) => restoredEntries(value, list, temporary ?? attached, Boolean(temporary));
    if (!entries.every(keep) || missing(entries).length) {
      setEntries((current) => {
        const held = current.filter(keep);
        return [...held, ...missing(held)];
      });
    }
  }, [attached, entries, setEntries, temporary, value]);

  return {entries, problems, limits, maxTotalBytes, add, retry, remove};
}
