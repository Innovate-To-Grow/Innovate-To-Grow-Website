import {useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode} from 'react';
import type {FormMemberContext} from '@/features/forms/api';
import {dropStepUpGrant} from '../account/profile/stepUpGrant';
import {notifyAccountChange, useAccountChangeListener} from './accountSync';
import {
  createInstanceStore,
  FormExtensionContext,
  resetInstanceStore,
  type FormExtensionContextValue,
} from './extensionContext';
import {applyMemberPatch, mergePatches, type MemberPatch} from './memberOverlay';
import './extensions.css';
import './uploads.css';

interface FormExtensionProviderProps {
  slug: string;
  versionId: string;
  preview: boolean;
  instanceId: string;
  /** Who is signed in now (null: nobody). */
  memberId: string | null;
  maxTotalUploadMb: number;
  /** The member context as loaded (synthetic in previews). */
  member: FormMemberContext | null;
  /** Re-reads this instance's member context (resolves once it is back). */
  reloadMember: () => unknown;
  /** Renders the session with the member context this instance shows (its own account changes applied). */
  children: (member: FormMemberContext | null) => ReactNode;
}

interface Overlay {
  base: FormMemberContext | null;
  patch: MemberPatch;
}

/**
 * Gives the account, verification and upload questions of one form instance what they need: where to send, who is
 * signed in, per-instance memory, and a way to refresh every form on the page after an account change. When the
 * signed-in member changes (sign-out, sign-in), everything bound to the previous one is forgotten: account flows,
 * codes, the step-up grant and uploads in flight.
 */
export const FormExtensionProvider = ({
  slug,
  versionId,
  preview,
  instanceId,
  memberId,
  maxTotalUploadMb,
  member,
  reloadMember,
  children,
}: FormExtensionProviderProps) => {
  const [store] = useState(createInstanceStore);
  const [overlay, setOverlay] = useState<Overlay | null>(null);
  const [principal, setPrincipal] = useState(memberId);
  if (principal !== memberId) {
    resetInstanceStore(store);
    setPrincipal(memberId);
    setOverlay(null);
  }

  // Requests of the previous member are cancelled; their grant is forgotten (it is never reused by anyone else).
  const previousMember = useRef(memberId);
  useEffect(() => {
    if (previousMember.current === memberId) return;
    previousMember.current = memberId;
    for (const controller of store.controllers) controller.abort();
    store.controllers.clear();
    dropStepUpGrant();
  }, [memberId, store]);

  // Uploads still in flight when the form goes away are cancelled.
  useEffect(
    () => () => {
      for (const controller of store.controllers) controller.abort();
      store.controllers.clear();
    },
    [store],
  );

  useAccountChangeListener(instanceId, reloadMember);

  const refreshAccount = useCallback(async () => {
    if (preview) return;
    notifyAccountChange(instanceId);
    await reloadMember();
  }, [instanceId, preview, reloadMember]);

  // A change finishing after a request (an account save, a new contact) applies to the member context shown NOW,
  // which may have been re-read meanwhile, not to the one shown when the request started.
  const latestMember = useRef(member);
  useLayoutEffect(() => {
    latestMember.current = member;
  }, [member]);
  const patchMember = useCallback(
    (patch: MemberPatch) =>
      setOverlay((current) => {
        const base = latestMember.current;
        return {base, patch: current && current.base === base ? mergePatches(current.patch, patch) : patch};
      }),
    [],
  );

  const shown = useMemo(
    () => (overlay && overlay.base === member ? applyMemberPatch(member, overlay.patch) : member),
    [member, overlay],
  );

  const value = useMemo<FormExtensionContextValue>(
    () => ({
      available: true,
      slug,
      versionId,
      preview,
      instanceId,
      memberId,
      maxTotalUploadMb,
      refreshAccount,
      patchMember,
      store,
    }),
    [instanceId, maxTotalUploadMb, memberId, patchMember, preview, refreshAccount, slug, store, versionId],
  );
  return <FormExtensionContext.Provider value={value}>{children(shown)}</FormExtensionContext.Provider>;
};
