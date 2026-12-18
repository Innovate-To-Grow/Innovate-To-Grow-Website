import {useCallback, useEffect, useLayoutEffect} from 'react';
import {
  sendFormCode,
  verifyFormCode,
  type FormQuestionItem,
  type VerifiedValueAnswer,
  type VerifyFormCodeResult,
} from '@/features/forms/api';
import {useFormExtension, useInstanceState} from '../extensions/extensionContext';
import type {FieldValue} from '../state/model/formState';
import {textError} from '../state/rules/textRules';
import {destinationOf, hasProof} from './contactMatch';
import {useCodeFlow, type SentCode} from './useCodeFlow';

interface FormVerificationOptions {
  item: FormQuestionItem;
  answer: Partial<VerifiedValueAnswer>;
  /** When supplied the answer references a selected account contact instead of carrying a typed value. */
  contactId?: string;
  onChange: (value: FieldValue) => void;
}

interface ProofOwner {
  principal: string;
  destination: string | null;
}

const PREVIEW_CHALLENGE = 'preview';

/**
 * Form-scoped verification of a typed or selected email address or phone number. The proof is bound by the server to
 * this form, version, question and visitor; it is kept in the answer only, and dropped when the value changes or
 * someone else signs in or out. Nothing here touches an account.
 */
export function useFormVerification({item, answer, contactId, onChange}: FormVerificationOptions) {
  const {slug, versionId, preview, memberId, available} = useFormExtension();
  const principal = memberId ?? 'guest';
  const base = `${versionId}:${item.id}`;
  const isEmail = item.type !== 'phone';
  const typed = answer.value ?? '';
  const destination = destinationOf(item, typed);
  const [proofOwner, setProofOwner] = useInstanceState<ProofOwner | null>(`proof:${base}`, null);

  const send = useCallback(async (): Promise<SentCode> => {
    if (preview || !destination) return {destination: destination ?? ''};
    const sent = await sendFormCode(slug, {
      version_id: versionId,
      field_id: item.id,
      destination,
      kind: isEmail ? 'email' : 'phone',
    });
    return {challengeId: sent.challenge_id, destination};
  }, [destination, isEmail, item.id, preview, slug, versionId]);

  const verify = useCallback(
    async (code: string, challengeId: string | null): Promise<VerifyFormCodeResult> => {
      if (preview) {
        return {verified: true, challenge_id: PREVIEW_CHALLENGE, ...(isEmail ? {verification_token: PREVIEW_CHALLENGE} : {})};
      }
      return verifyFormCode(slug, {
        version_id: versionId,
        field_id: item.id,
        destination: destination ?? '',
        challenge_id: challengeId ?? '',
        code,
      });
    },
    [destination, isEmail, item.id, preview, slug, versionId],
  );

  const onVerified = useCallback(
    (result: VerifyFormCodeResult) => {
      setProofOwner({principal, destination});
      onChange({
        ...(contactId ? {contact_id: contactId} : {value: typed}),
        challenge_id: result.challenge_id,
        ...(result.verification_token ? {verification_token: result.verification_token} : {}),
      });
    },
    [contactId, destination, onChange, principal, setProofOwner, typed],
  );

  const flow = useCodeFlow({storeKey: `verify:${base}:${principal}`, send, verify, onVerified});

  // An account selector can switch to another row, to None, or to an account verification step.
  // Discard its pending code and ignore responses that arrive after the switch.
  const {reset} = flow;
  useLayoutEffect(() => {
    if (contactId) return reset;
  }, [contactId, destination, reset]);

  // A refreshed account can change a selected address while retaining its contact id.
  useEffect(() => {
    if (!hasProof(answer)) return;
    if (proofOwner?.principal !== principal) onChange(contactId ? {contact_id: null} : {value: typed});
    else if (contactId && proofOwner.destination !== destination) onChange({contact_id: contactId});
  }, [answer, contactId, destination, onChange, principal, proofOwner, typed]);

  /** A new value needs a new proof: the proof and any pending code are dropped. */
  const edit = (next: string) => {
    onChange({value: next});
    if (flow.state.phase !== 'idle' || flow.state.error) flow.reset();
  };

  const start = () => {
    const problem = typed.trim()
      ? textError(item, typed)
      : `Enter ${isEmail ? 'an email address' : 'a phone number'} first.`;
    if (problem) flow.fail(problem);
    else if (available) void flow.sendCode();
  };

  // A code sent for an earlier value is not offered for the current one.
  const pending = flow.state.phase !== 'idle' && flow.state.phase !== 'verified' && flow.state.destination === destination;
  return {flow, edit, start, pending, destination, canSend: available && Boolean(typed.trim())};
}
