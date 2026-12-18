import {useCallback, useEffect, useMemo, useState} from 'react';
import {fetchFormDefinition, type FormDefinition} from '@/features/forms/api';
import {normalizeDefinition} from '../model/definition';

export type DefinitionLoad =
  | {status: 'loading'}
  | {status: 'ready'; definition: FormDefinition}
  | {status: 'not_found'}
  | {status: 'error'};

const LOADING: DefinitionLoad = {status: 'loading'};
const NOT_FOUND: DefinitionLoad = {status: 'not_found'};

const statusOf = (error: unknown) => (error as {response?: {status?: number}} | null)?.response?.status;

function toLoad(raw: unknown): DefinitionLoad {
  const definition = normalizeDefinition(raw);
  return definition ? {status: 'ready', definition} : {status: 'error'};
}

/**
 * The form's published definition (or the preview's draft one). `reload` fetches a fresh copy past the
 * browser cache and resolves to it (null when it could not be loaded) without passing through a loading state.
 */
export function useFormDefinition(slug: string | null, previewDefinition: unknown) {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<{key: string; load: DefinitionLoad} | null>(null);
  const preview = useMemo(
    () => (previewDefinition === undefined ? null : normalizeDefinition(previewDefinition)),
    [previewDefinition],
  );
  const key = `${slug ?? ''}:${attempt}`;
  const fetches = Boolean(slug) && !preview;

  useEffect(() => {
    if (!fetches || !slug) return;
    const controller = new AbortController();
    fetchFormDefinition(slug, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setLoaded({key, load: toLoad(data)});
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setLoaded({key, load: statusOf(error) === 404 ? NOT_FOUND : {status: 'error'}});
      },
    );
    return () => controller.abort();
  }, [fetches, key, slug]);

  const reload = useCallback(async (): Promise<FormDefinition | null> => {
    if (preview) return preview;
    if (!slug) return null;
    try {
      const load = toLoad(await fetchFormDefinition(slug, undefined, {fresh: true}));
      setLoaded({key, load});
      return load.status === 'ready' ? load.definition : null;
    } catch (error: unknown) {
      if (statusOf(error) === 404) setLoaded({key, load: NOT_FOUND});
      return null;
    }
  }, [key, preview, slug]);

  const retry = useCallback(() => setAttempt((current) => current + 1), []);

  let load: DefinitionLoad = LOADING;
  if (preview) load = {status: 'ready', definition: preview};
  else if (!slug) load = NOT_FOUND;
  else if (loaded?.key === key) load = loaded.load;
  return {load, reload, retry};
}
