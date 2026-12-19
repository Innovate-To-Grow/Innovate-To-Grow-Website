import type {
  ContactAnswer,
  FormItem,
  FormMemberContext,
  FormQuestionItem,
  FullNameAnswer,
  VerifiedValueAnswer,
} from '@/features/forms/api';
import {pendingWorkError, proofError} from '../../extensions/extensionRules';
import {hasContactProof} from '../../verification/contactMatch';
import type {FieldValue, FormAnswers} from '../model/formState';
import {isMemberProfile, joinFullName, needsFreshContactProof, needsVerification, profileValue, questionsOf} from '../model/items';
import {fullNameError, textError} from './textRules';
import {checkboxesError, choiceError, filesError, numberError, scaleError, temporalError} from './valueRules';

export const REQUIRED_MESSAGE = 'This question is required.';
const CONSENT_MESSAGE = 'You must agree to continue.';

const asRecord = <T>(value: FieldValue): Partial<T> =>
  value && typeof value === 'object' && !Array.isArray(value) ? (value as unknown as Partial<T>) : {};

function isEmpty(item: FormQuestionItem, value: FieldValue): boolean {
  if (value === null) return true;
  if (typeof value === 'string') return value.trim() === '';
  if (Array.isArray(value)) return value.length === 0;
  if (item.type === 'consent') return value !== true;
  if (item.type === 'full_name') {
    const name = asRecord<FullNameAnswer>(value);
    return ![name.first, name.middle, name.last].some((part) => typeof part === 'string' && part.trim());
  }
  return false;
}

function accountContactError(item: FormQuestionItem, value: FieldValue, member: FormMemberContext | null): string | null {
  const isEmail = item.type === 'email';
  const answer = asRecord<ContactAnswer>(value);
  const contactId = answer.contact_id;
  const choose = `Choose ${isEmail ? 'an email address' : 'a phone number'} from your account.`;
  if (!contactId) return item.required ? choose : null;
  const contacts: Array<{id: string; verified: boolean}> = (isEmail ? member?.emails : member?.phones) ?? [];
  const contact = contacts.find((candidate) => candidate.id === contactId);
  if (!contact) return choose;
  return accountProofError(item, answer, contact.verified);
}

function accountProofError(item: FormQuestionItem, answer: Partial<ContactAnswer>, verified: boolean): string | null {
  const noun = item.type === 'email' ? 'email address' : 'phone number';
  if (item.verification?.mode === 'required' && !verified) {
    return `This ${noun} must be verified before you submit.`;
  }
  if (needsFreshContactProof(item) && !hasContactProof(item, answer)) {
    return `Verify this ${noun} with a new code for this form.`;
  }
  return null;
}

function memberProfileError(item: FormQuestionItem, value: FieldValue, member: FormMemberContext | null): string | null {
  if (item.type === 'email' || item.type === 'phone') return accountContactError(item, value, member);
  const shown = profileValue(item, member);
  const filled = typeof shown === 'string' ? shown.trim() : joinFullName(shown);
  if (!filled && item.required) return 'Your account does not include this information yet. Add it to your account to continue.';
  return filled && typeof shown !== 'string' ? fullNameError(item, shown) : null;
}

function userInputError(item: FormQuestionItem, value: FieldValue): string | null {
  switch (item.type) {
    case 'full_name':
      return fullNameError(item, {first: '', middle: '', last: '', ...asRecord<FullNameAnswer>(value)});
    case 'number':
      return numberError(item, String(value));
    case 'single_choice':
    case 'dropdown':
      return choiceError(item, String(value));
    case 'checkboxes':
      return checkboxesError(item, value as string[]);
    case 'rating':
    case 'linear_scale':
      return scaleError(item, value as number);
    case 'date':
    case 'time':
    case 'datetime':
      return temporalError(item, String(value));
    case 'file_upload':
      return filesError(item, value as string[]);
    case 'yes_no':
    case 'consent':
      return null;
    default:
      return textError(item, String(value));
  }
}

function baseError(item: FormQuestionItem, value: FieldValue, member: FormMemberContext | null): string | null {
  if (isMemberProfile(item)) return memberProfileError(item, value, member);
  const effective = needsVerification(item) ? (asRecord<VerifiedValueAnswer>(value).value ?? '') : value;
  if (isEmpty(item, effective)) {
    if (!item.required) return null;
    return item.type === 'consent' ? CONSENT_MESSAGE : REQUIRED_MESSAGE;
  }
  return userInputError(item, effective);
}

/** The client-side error of one question (its custom error text when the form sets one), or null. */
export function validateQuestion(item: FormQuestionItem, value: FieldValue, member: FormMemberContext | null): string | null {
  // Unfinished uploads or account edits come first, in their own words (E2).
  const pending = pendingWorkError(item, value);
  if (pending) return pending;
  const message = baseError(item, value, member) ?? proofError(item, value, member);
  if (!message) return null;
  return item.error_message?.trim() || message;
}

/** Question id -> error message, for every question that fails its rules. */
export function validateAnswers(items: FormItem[], answers: FormAnswers, member: FormMemberContext | null): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const item of questionsOf(items)) {
    const message = validateQuestion(item, answers[item.id] ?? null, member);
    if (message) errors[item.id] = message;
  }
  return errors;
}
