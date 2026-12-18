import {createContext, useCallback, useContext, useState} from 'react';
import type {MemberPatch} from './memberOverlay';

/**
 * Per-instance memory of the extension fields: kept while the visitor moves between pages of the form (a question
 * unmounts when its page is left), dropped with the instance or whenever someone else signs in or out.
 */
export interface InstanceStore {
  values: Map<string, unknown>;
  /** Requests to cancel when the instance goes away or the visitor changes (uploads in flight). */
  controllers: Set<AbortController>;
  /** Bumped when the store is cleared for another visitor; work started under an older epoch is discarded. */
  epoch: number;
}

export const createInstanceStore = (): InstanceStore => ({values: new Map(), controllers: new Set(), epoch: 0});

/** Forgets everything the previous visitor left in the store (account flows, codes, uploads). */
export function resetInstanceStore(store: InstanceStore): void {
  store.values.clear();
  store.epoch += 1;
}

/** What account, verification and upload questions need from the form instance around them. */
export interface FormExtensionContextValue {
  /** False outside a form instance (a bare question): nothing may be sent then. */
  available: boolean;
  slug: string;
  versionId: string;
  preview: boolean;
  /** This instance's DOM id prefix (also how instances tell each other apart). */
  instanceId: string;
  /** Who is signed in now (null: nobody). Proofs, challenges and uploads belong to them. */
  memberId: string | null;
  maxTotalUploadMb: number;
  /** Re-reads this instance's member context and tells every other form on the page to do the same. */
  refreshAccount: () => Promise<void>;
  /** Shows an account change this instance just made (or simulated) until the next member context arrives. */
  patchMember: (patch: MemberPatch) => void;
  store: InstanceStore;
}

const NO_INSTANCE: FormExtensionContextValue = {
  available: false,
  slug: '',
  versionId: '',
  preview: false,
  instanceId: 'df',
  memberId: null,
  maxTotalUploadMb: 0,
  refreshAccount: async () => {},
  patchMember: () => {},
  store: createInstanceStore(),
};

export const FormExtensionContext = createContext<FormExtensionContextValue>(NO_INSTANCE);

export const useFormExtension = (): FormExtensionContextValue => useContext(FormExtensionContext);

type Update<T> = T | ((current: T) => T);

interface Held<T> {
  key: string;
  epoch: number;
  value: T;
}

/**
 * `useState` whose value outlives the component inside its form instance (under `key`). Functional updates read
 * the stored value, so an update that lands after the question unmounted (an upload finishing) is never lost.
 */
export function useInstanceState<T>(key: string, initial: T): [T, (update: Update<T>) => void] {
  const {store: shared, available} = useFormExtension();
  // A bare question (outside any form instance) keeps its own memory, never one shared with other bare questions.
  const [own] = useState(createInstanceStore);
  const store = available ? shared : own;
  const [fallback] = useState(initial);
  const read = useCallback(
    (name: string): T => (store.values.has(name) ? (store.values.get(name) as T) : fallback),
    [fallback, store],
  );
  const [held, setHeld] = useState<Held<T>>(() => ({key, epoch: store.epoch, value: read(key)}));
  const current = held.key === key && held.epoch === store.epoch;
  if (!current) setHeld({key, epoch: store.epoch, value: read(key)});
  const update = useCallback(
    (next: Update<T>) => {
      const value = typeof next === 'function' ? (next as (previous: T) => T)(read(key)) : next;
      store.values.set(key, value);
      setHeld({key, epoch: store.epoch, value});
    },
    [key, read, store],
  );
  return [current ? held.value : read(key), update];
}
