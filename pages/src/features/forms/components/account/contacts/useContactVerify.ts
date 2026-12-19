import {useCallback} from 'react';
import {
  deleteContactEmail,
  deleteContactPhone,
  requestContactEmailVerification,
  requestContactPhoneVerification,
  verifyContactEmailCode,
  verifyContactPhoneCode,
} from '@/features/auth';
import {useFormExtension, useInstanceState} from '../../extensions/extensionContext';
import {requestErrorMessage} from '../../verification/requestErrors';
import {useCodeFlow, type SentCode} from '../../verification/useCodeFlow';

export type ContactKind = 'email' | 'phone';

/** Sends a code to one of the member's own contacts with the account's contact verification API. */
export async function sendContactCode(kind: ContactKind, contactId: string): Promise<SentCode> {
  if (kind === 'email') {
    await requestContactEmailVerification(contactId);
    return {};
  }
  const sent = await requestContactPhoneVerification(contactId);
  return {challengeId: sent.challenge_id ?? null};
}

/** Checks the code; the account marks that exact contact verified. */
export async function checkContactCode(kind: ContactKind, contactId: string, code: string, challengeId: string | null) {
  if (kind === 'email') await verifyContactEmailCode(contactId, code);
  else await verifyContactPhoneCode(contactId, code, challengeId ?? undefined);
}

interface ContactVerifyOptions {
  /** Instance memory key of this verification. */
  storeKey: string;
  kind: ContactKind;
  /** The contact to verify (null until a new one exists). */
  contactId: string | null;
  /** Creates the contact first when it does not exist yet (adding a new one); returns its id. */
  create?: () => Promise<{id: string; sent: SentCode}>;
  onVerified: (contactId: string) => void | Promise<void>;
}

/**
 * Verifying one of the member's contacts inline: send (or create and send), code, verify, resend, cancel. The result
 * is shown at once in every selector of this form and the other forms on the page re-read the account. A preview
 * sends nothing and changes nothing.
 */
export function useContactVerify({storeKey, kind, contactId, create, onVerified}: ContactVerifyOptions) {
  const {preview, patchMember, refreshAccount} = useFormExtension();

  const send = useCallback(async (): Promise<SentCode> => {
    if (!contactId && create) {
      const created = await create();
      return created.sent;
    }
    if (preview || !contactId) return {};
    return sendContactCode(kind, contactId);
  }, [contactId, create, kind, preview]);

  const verify = useCallback(
    async (code: string, challengeId: string | null): Promise<string | null> => {
      if (!contactId) return null;
      if (!preview) await checkContactCode(kind, contactId, code, challengeId);
      return contactId;
    },
    [contactId, kind, preview],
  );

  const verified = useCallback(
    async (id: string | null) => {
      if (!id) return;
      patchMember(kind === 'email' ? {emails: {verified: [id]}} : {phones: {verified: [id]}});
      await onVerified(id);
      await refreshAccount();
    },
    [kind, onVerified, patchMember, refreshAccount],
  );

  return useCodeFlow<string | null>({storeKey, send, verify, onVerified: verified});
}

interface RemovalState {
  removingId: string | null;
  error: string | null;
}

/**
 * Removing an unverified contact that was added from this form (the account's own delete API). Contacts the member
 * already had are never removed from a form.
 */
export function useContactRemoval(itemId: string, kind: ContactKind, onRemoved: (contactId: string) => void) {
  const {preview, patchMember, refreshAccount} = useFormExtension();
  const [state, setState] = useInstanceState<RemovalState>(`account:remove:${itemId}`, {removingId: null, error: null});

  const remove = async (contactId: string) => {
    setState({removingId: contactId, error: null});
    try {
      if (!preview) await (kind === 'email' ? deleteContactEmail(contactId) : deleteContactPhone(contactId));
    } catch (error: unknown) {
      setState({removingId: null, error: requestErrorMessage(error, "We couldn't remove it. Please try again.")});
      return;
    }
    patchMember(kind === 'email' ? {emails: {removed: [contactId]}} : {phones: {removed: [contactId]}});
    setState({removingId: null, error: null});
    onRemoved(contactId);
    await refreshAccount();
  };

  return {...state, remove};
}
