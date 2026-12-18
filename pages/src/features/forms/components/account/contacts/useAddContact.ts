import {useCallback} from 'react';
import {createContactEmail, createContactPhone} from '@/features/auth';
import type {FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import {canSubmitNationalPhone, formatNationalInputDisplay, parsePhoneInputToNationalDigits} from '@/lib/format/phoneInput';
import {useFormExtension, useInstanceState} from '../../extensions/extensionContext';
import {usPhoneDigits} from '../../state/model/encode';
import {emailError} from '../../state/rules/textRules';
import {memberEmailOf, memberPhoneOf} from './contactList';
import {sendContactCode, useContactVerify} from './useContactVerify';

export const TERMS_REQUIRED = 'Please accept the Privacy/Legal Notice and Privacy Statement to continue.';

export interface AddContactState {
  input: string;
  termsAccepted: boolean;
  /** The contact created on the account and still waiting for its code (never treated as verified). */
  pendingId: string | null;
}

const EMPTY: AddContactState = {input: '', termsAccepted: false, pendingId: null};
let previewSequence = 0;

/** The typed address or number as the account stores it (email lower-cased, phone as 10 US digits). */
export function normalizeNewContact(kind: 'email' | 'phone', input: string): string {
  return kind === 'email' ? input.trim().toLowerCase() : parsePhoneInputToNationalDigits(input);
}

/** Why the typed contact cannot be added (checked before anything is sent), or null. */
export function newContactProblem(item: FormQuestionItem, state: AddContactState, member: FormMemberContext | null): string | null {
  const kind = item.type === 'phone' ? 'phone' : 'email';
  const value = normalizeNewContact(kind, state.input);
  if (kind === 'email') {
    if (!value) return 'Enter an email address.';
    const problem = emailError(item, value);
    if (problem) return problem;
    const existing = member?.emails?.find((email) => email.address.trim().toLowerCase() === value);
    return existing ? 'This email address is already on your account. Choose it above.' : null;
  }
  if (!canSubmitNationalPhone(value)) return 'Enter a 10-digit US phone number.';
  if (member?.phones?.some((phone) => usPhoneDigits(phone.e164) === value)) {
    return 'This phone number is already on your account. Choose it above.';
  }
  return state.termsAccepted ? null : TERMS_REQUIRED;
}

interface AddContactOptions {
  item: FormQuestionItem;
  member: FormMemberContext | null;
  /** Remembers a contact created here (it may be removed again while unverified). */
  onCreated: (contactId: string) => void;
  /** The new contact is verified: select it. */
  onAdded: (contactId: string) => void;
  onClose: () => void;
}

/**
 * Adding an email address or phone number to the member's account from a form: create it (never as primary, never
 * subscribed), verify it at the new destination, then select it. A contact that was created but not verified stays
 * on the account as unverified (listed so, and removable); it is never selected as verified.
 */
export function useAddContact({item, member, onCreated, onAdded, onClose}: AddContactOptions) {
  const {preview, patchMember, refreshAccount} = useFormExtension();
  const kind = item.type === 'phone' ? 'phone' : 'email';
  const [state, setState] = useInstanceState<AddContactState>(`account:add:${item.id}`, EMPTY);

  const create = useCallback(async () => {
    const value = normalizeNewContact(kind, state.input);
    let id: string;
    if (preview) {
      id = `preview-new-${(previewSequence += 1)}`;
      patchMember(
        kind === 'email'
          ? {emails: {added: [{id, address: value, type: 'other', is_primary: false, verified: false}]}}
          : {phones: {added: [{id, e164: `+1${value}`, display: formatNationalInputDisplay(value), verified: false, is_default: false}]}},
      );
    } else if (kind === 'email') {
      // One secondary address at most: further ones are "other". Never primary (the server makes only a first-ever
      // address primary), and never subscribed: adding an address for a form is not a marketing opt-in.
      const emailType = member?.emails?.some((email) => email.type === 'secondary') ? 'other' : 'secondary';
      const created = await createContactEmail({email_address: value, email_type: emailType, subscribe: false});
      id = created.id;
      patchMember({emails: {added: [memberEmailOf(created)]}});
    } else {
      const created = await createContactPhone({phone_number: value, region: '1-US', subscribe: false});
      id = created.id;
      patchMember({phones: {added: [memberPhoneOf(created)]}});
    }
    setState((current) => ({...current, pendingId: id}));
    onCreated(id);
    const shown = kind === 'email' ? value : formatNationalInputDisplay(value);
    // Creating an email sends its code; a phone's code is sent separately (a failure leaves it pending: Resend).
    const sent = kind === 'phone' && !preview ? await sendContactCode('phone', id) : {};
    void refreshAccount();
    return {id, sent: {...sent, destination: shown}};
  }, [kind, member, onCreated, patchMember, preview, refreshAccount, setState, state.input]);

  const flow = useContactVerify({
    storeKey: `account:add-code:${item.id}`,
    kind,
    contactId: state.pendingId,
    create,
    onVerified: (id) => {
      setState(EMPTY);
      onAdded(id);
    },
  });

  const start = () => {
    const problem = state.pendingId ? null : newContactProblem(item, state, member);
    if (problem) flow.fail(problem);
    else void flow.sendCode();
  };

  const cancel = () => {
    flow.reset();
    setState(EMPTY);
    onClose();
  };

  const update = (changes: Partial<AddContactState>) => {
    setState((current) => ({...current, ...changes}));
    if (flow.state.error) flow.fail('');
  };

  return {kind, state, flow, start, cancel, update};
}
