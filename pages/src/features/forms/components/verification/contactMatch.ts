import type {FormMemberContext, FormQuestionItem, VerifiedValueAnswer} from '@/features/forms/api';
import type {FieldValue} from '../state/model/formState';
import {usPhoneDigits} from '../state/model/encode';

type EditableContact = Partial<VerifiedValueAnswer> & {verifiedValue?: string};

export function previouslyVerified(answer: EditableContact): boolean {
  return Boolean(answer.value && answer.value === answer.verifiedValue);
}

/** A verified-question answer as held in state: `{value}`, plus the proof once a code was checked. */
export function verifiedAnswer(value: FieldValue): EditableContact {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Partial<VerifiedValueAnswer>) : {};
}

/** The typed value as the server compares it: a lower-case email address or 10 phone digits (null if unusable). */
export function destinationOf(item: FormQuestionItem, raw: string): string | null {
  const value = raw.trim();
  if (!value) return null;
  return item.type === 'phone' ? usPhoneDigits(value) : value.toLowerCase();
}

export function hasProof(answer: Partial<VerifiedValueAnswer>): boolean {
  return typeof answer.challenge_id === 'string' && answer.challenge_id !== '';
}

/** The account badge alone is insufficient when a form asks for its own proof. */
export function hasContactProof(item: FormQuestionItem, answer: Partial<VerifiedValueAnswer>): boolean {
  return hasProof(answer) && (item.type === 'phone' || Boolean(answer.verification_token));
}

/** Whether the member context lists the member's contacts of the question's kind (it does only when the form asks). */
export function knowsContacts(item: FormQuestionItem, member: FormMemberContext | null): boolean {
  return Boolean(member && (item.type === 'phone' ? member.phones : member.emails));
}

/**
 * The typed value is a VERIFIED contact of the signed-in member and the question accepts account verification:
 * no code is needed (the server checks the account again at submission).
 */
export function verifiedOnAccount(item: FormQuestionItem, raw: string, member: FormMemberContext | null): boolean {
  if (!member || !item.verification?.accept_account_verified) return false;
  const wanted = destinationOf(item, raw);
  if (!wanted) return false;
  if (item.type === 'phone') {
    return (member.phones ?? []).some((phone) => phone.verified && usPhoneDigits(phone.e164) === wanted);
  }
  return (member.emails ?? []).some((email) => email.verified && email.address.trim().toLowerCase() === wanted);
}

/**
 * Before submitting: a supplied answer to a question that requires verification needs a proof, unless it is a
 * verified account contact. When the member's contacts are not known here the server decides (it may accept one).
 */
export function verificationError(item: FormQuestionItem, value: FieldValue, member: FormMemberContext | null): string | null {
  const answer = verifiedAnswer(value);
  const raw = typeof answer.value === 'string' ? answer.value : '';
  if (!raw.trim() || previouslyVerified(answer) || hasProof(answer) || verifiedOnAccount(item, raw, member)) return null;
  if (member && item.verification?.accept_account_verified && !knowsContacts(item, member)) return null;
  return item.type === 'phone'
    ? 'Verify this phone number with a code before you submit.'
    : 'Verify this email address with a code before you submit.';
}
