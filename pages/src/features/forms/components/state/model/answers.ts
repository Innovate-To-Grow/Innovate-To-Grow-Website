import type {FormAnswerPayload, FormItem, FormMemberContext, FormQuestionItem} from '@/features/forms/api';
import type {FieldValue, FormAnswers} from './formState';
import {emailError} from '../rules/textRules';
import {isMemberProfile, needsFreshContactProof, needsVerification, optionsOf, questionsOf} from './items';

const isRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const text = (value: unknown): string => (typeof value === 'string' ? value : '');
const hasOption = (item: FormQuestionItem, id: unknown): id is string =>
  typeof id === 'string' && optionsOf(item).some((option) => option.id === id);

/**
 * The contact a member_profile email/phone question starts on: the primary email when the question accepts it
 * (allowed domains), or the default phone.
 */
export function defaultContactId(item: FormQuestionItem, member: FormMemberContext | null): string | null {
  if (item.type === 'email') {
    const primary = member?.emails?.find((email) => email.is_primary);
    return primary && !emailError(item, primary.address.trim().toLowerCase()) ? primary.id : null;
  }
  return member?.phones?.find((phone) => phone.is_default)?.id ?? null;
}

function ownsContact(item: FormQuestionItem, member: FormMemberContext | null, id: unknown): id is string {
  const contacts = item.type === 'email' ? member?.emails : member?.phones;
  return typeof id === 'string' && Boolean(contacts?.some((contact) => contact.id === id));
}

type Starter = (item: FormQuestionItem, fallback: FormQuestionItem['default']) => FieldValue;

const emptyList: Starter = () => [];
const scaleStart: Starter = (_, fallback) => (typeof fallback === 'number' ? fallback : null);
const optionStart: Starter = (item, fallback) => (hasOption(item, fallback) ? fallback : '');

const STARTERS: Partial<Record<FormQuestionItem['type'], Starter>> = {
  file_upload: emptyList,
  checkboxes: (item, fallback) => (Array.isArray(fallback) ? fallback.filter((id) => hasOption(item, id)) : []),
  full_name: () => ({first: '', middle: '', last: ''}),
  yes_no: (_, fallback) => (typeof fallback === 'boolean' ? fallback : null),
  consent: () => false,
  rating: scaleStart,
  linear_scale: scaleStart,
  number: (_, fallback) => (typeof fallback === 'number' ? String(fallback) : ''),
  single_choice: optionStart,
  dropdown: optionStart,
};

/** A question's starting value: its configured default, or empty. Account-linked text holds no value. */
export function initialValue(item: FormQuestionItem, member: FormMemberContext | null): FieldValue {
  if (isMemberProfile(item)) {
    return item.type === 'email' || item.type === 'phone' ? {contact_id: defaultContactId(item, member)} : null;
  }
  if (needsVerification(item)) return {value: ''};
  const starter = STARTERS[item.type];
  return starter ? starter(item, item.default) : text(item.default);
}

export function initialAnswers(items: FormItem[], member: FormMemberContext | null): FormAnswers {
  return Object.fromEntries(questionsOf(items).map((item) => [item.id, initialValue(item, member)]));
}

export interface DecodeOptions {
  /** Keep verification proofs (challenge id / token): only for answers of the same form version. */
  keepProofs: boolean;
  /** Consent is meaningful only on the exact version the respondent saw. */
  keepConsent?: boolean;
  editing?: boolean;
  verifiedFields?: string[];
  /** Previously attached files can be reused across versions. Temporary uploads cannot. */
  keepFiles: boolean;
}

function decodeVerified(raw: unknown, keepProofs: boolean): FieldValue {
  if (typeof raw === 'string') return {value: raw};
  if (!isRecord(raw)) return {value: ''};
  if (!keepProofs) return {value: text(raw.value)};
  const proof = {challenge_id: text(raw.challenge_id), verification_token: text(raw.verification_token)};
  return {value: text(raw.value), ...Object.fromEntries(Object.entries(proof).filter(([, value]) => value))};
}

type Decoder = (item: FormQuestionItem, raw: unknown, options: DecodeOptions) => FieldValue | undefined;

const decodeScale: Decoder = (_, raw) => (typeof raw === 'number' ? raw : undefined);
const decodeBool: Decoder = (_, raw) => (typeof raw === 'boolean' ? raw : undefined);
const decodeOption: Decoder = (item, raw) => (hasOption(item, raw) ? raw : undefined);
// A contact typed while the question still required verification ({value, ...proof}) keeps its value.
const decodeContact: Decoder = (_, raw) => {
  if (typeof raw === 'string') return raw;
  return isRecord(raw) && typeof raw.value === 'string' ? raw.value : undefined;
};

const DECODERS: Partial<Record<FormQuestionItem['type'], Decoder>> = {
  file_upload: (_, raw, options) =>
    options.keepFiles && Array.isArray(raw) ? raw.filter((id): id is string => typeof id === 'string') : [],
  checkboxes: (item, raw) => (Array.isArray(raw) ? raw.filter((id) => hasOption(item, id)) : undefined),
  full_name: (_, raw) => (isRecord(raw) ? {first: text(raw.first), middle: text(raw.middle), last: text(raw.last)} : undefined),
  yes_no: decodeBool,
  consent: (item, raw, options) => options.keepConsent ? decodeBool(item, raw, options) : undefined,
  rating: decodeScale,
  linear_scale: decodeScale,
  number: (_, raw) => (typeof raw === 'number' ? String(raw) : typeof raw === 'string' ? raw : undefined),
  single_choice: decodeOption,
  dropdown: decodeOption,
  email: decodeContact,
  phone: decodeContact,
};

function decodeTyped(item: FormQuestionItem, raw: unknown, options: DecodeOptions): FieldValue | undefined {
  const decoder = DECODERS[item.type];
  if (decoder) return decoder(item, raw, options);
  return typeof raw === 'string' ? raw : undefined;
}

/** One stored answer (API encoding) back into the editable value; undefined when it no longer fits. */
export function decodeValue(
  item: FormQuestionItem,
  raw: FormAnswerPayload | undefined,
  member: FormMemberContext | null,
  options: DecodeOptions,
): FieldValue | undefined {
  if (raw === undefined) return undefined; // Only missing answers inherit a configured default.
  if (raw === null) return isMemberProfile(item) ? undefined : initialValue({...item, default: null}, member);
  if (isMemberProfile(item)) {
    if (item.type !== 'email' && item.type !== 'phone') return undefined;
    const contactId = isRecord(raw) ? raw.contact_id : undefined;
    if (contactId === null) return {contact_id: null};
    return ownsContact(item, member, contactId) ? {contact_id: contactId} : undefined;
  }
  if (needsVerification(item)) {
    if (options.editing && typeof raw === 'string' && options.verifiedFields?.includes(item.id)) {
      return {value: raw, verifiedValue: raw};
    }
    return decodeVerified(raw, options.keepProofs);
  }
  return decodeTyped(item, raw, options);
}

/** Stored answers (a draft, an own response, a stash) decoded over the form's starting values. */
export function decodeAnswers(
  items: FormItem[],
  payload: Record<string, FormAnswerPayload | undefined>,
  member: FormMemberContext | null,
  options: DecodeOptions,
): FormAnswers {
  const answers = initialAnswers(items, member);
  for (const item of questionsOf(items)) {
    const decoded = decodeValue(item, payload[item.id], member, options);
    if (decoded !== undefined) answers[item.id] = decoded;
    else if (isMemberProfile(item) && (item.type === 'email' || item.type === 'phone') && (options.editing || item.id in payload)) {
      answers[item.id] = {contact_id: null};
    }
  }
  return answers;
}

/**
 * After the form changed under the visitor: keep each answer whose question still exists with the same id
 * and type (choices it no longer offers dropped). Drop temporary uploads, consent and version-bound proofs.
 */
export function keepCompatibleAnswers(
  previousItems: FormItem[],
  nextItems: FormItem[],
  answers: FormAnswers,
  member: FormMemberContext | null,
  attachedIds?: Set<string>,
): FormAnswers {
  const previousTypes = new Map(questionsOf(previousItems).map((item) => [item.id, item.type]));
  const compatible: Record<string, FormAnswerPayload> = {};
  const verifiedFields: string[] = [];
  for (const item of questionsOf(nextItems)) {
    if (previousTypes.get(item.id) !== item.type || !(item.id in answers)) continue;
    const value = answers[item.id];
    // An unchanged verification on the submitted response survives a refresh. Temporary codes do not.
    if (value && typeof value === 'object' && 'verifiedValue' in value && value.verifiedValue === value.value) {
      verifiedFields.push(item.id);
      compatible[item.id] = value.value;
      continue;
    }
    compatible[item.id] = item.type === 'file_upload' && Array.isArray(value)
      ? value.filter((id) => attachedIds?.has(id)) : value;
  }
  return decodeAnswers(nextItems, compatible, member, {keepProofs: false, keepFiles: true, editing: Boolean(attachedIds), verifiedFields});
}

/**
 * Labels of the questions `keepCompatibleAnswers` kept but emptied of version-bound work: files chosen (uploaded
 * or not) and contacts already verified. The visitor is told to add those files and verify those contacts again.
 */
export function clearedByUpdate(previousItems: FormItem[], nextItems: FormItem[], answers: FormAnswers, attachedIds?: Set<string>): string[] {
  const previous = new Map(questionsOf(previousItems).map((item) => [item.id, item]));
  return questionsOf(nextItems).flatMap((item) => {
    const before = previous.get(item.id);
    if (!before || before.type !== item.type) return [];
    const raw = answers[item.id];
    const hadFiles = item.type === 'file_upload' && Array.isArray(raw) && raw.some((id) => !attachedIds?.has(id));
    const hadProof = (needsVerification(item) || needsFreshContactProof(item))
      && isRecord(raw) && Boolean(raw.challenge_id || raw.verification_token);
    return hadFiles || hadProof ? [item.label.trim() || 'Untitled question'] : [];
  });
}
