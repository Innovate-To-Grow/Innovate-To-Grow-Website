import type {
  ContactAnswer,
  FormAnswerPayload,
  FormAnswersPayload,
  FormItem,
  FormMemberContext,
  FormQuestionItem,
  FullNameAnswer,
  VerifiedValueAnswer,
} from '@/features/forms/api';
import type {FieldValue, FormAnswers} from './formState';
import {isMemberProfile, needsFreshContactProof, needsVerification, profileValue, questionsOf} from './items';

const isRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);
const trimmed = (value: unknown): string => (typeof value === 'string' ? value.trim() : '');

/** Digits of a typed phone number by the server's rules: spaces, (), - and . ignored, one leading + allowed. */
export const phoneDigitsOf = (value: string): string => {
  const cleaned = value.trim().replace(/[\s().-]/g, '');
  return cleaned.startsWith('+') ? cleaned.slice(1) : cleaned;
};

/** Ten US national digits ("+1 (209) 555-0100" -> "2095550100"), or null when the number is not one. */
export function usPhoneDigits(value: string): string | null {
  let digits = phoneDigitsOf(value);
  if (!/^[0-9]+$/.test(digits)) return null;
  if (digits.length === 11 && digits.startsWith('1')) digits = digits.slice(1);
  return digits.length === 10 ? digits : null;
}

/** A phone number as 10 national digits when it parses as one, else as typed (the server reports the error). */
export function normalizePhone(value: string): string {
  return usPhoneDigits(value) ?? value.trim();
}

function encodeVerified(item: FormQuestionItem, value: FieldValue): FormAnswerPayload {
  const answer = isRecord(value) ? (value as Partial<VerifiedValueAnswer>) : {};
  const raw = trimmed(answer.value);
  if (!raw) return null;
  const encoded: VerifiedValueAnswer = {value: item.type === 'phone' ? normalizePhone(raw) : raw};
  if (answer.challenge_id) encoded.challenge_id = answer.challenge_id;
  if (answer.verification_token) encoded.verification_token = answer.verification_token;
  return encoded;
}

function encodeAccountContact(value: FieldValue, withProof: boolean): ContactAnswer {
  const answer = isRecord(value) ? (value as Partial<ContactAnswer>) : {};
  const contact_id = typeof answer.contact_id === 'string' && answer.contact_id ? answer.contact_id : null;
  const encoded: ContactAnswer = {contact_id};
  if (contact_id && withProof && answer.challenge_id) {
    encoded.challenge_id = answer.challenge_id;
    if (answer.verification_token) encoded.verification_token = answer.verification_token;
  }
  return encoded;
}

function encodeFullName(value: FieldValue, item: FormQuestionItem): FormAnswerPayload {
  const name = isRecord(value) ? (value as Partial<FullNameAnswer>) : {};
  const encoded = {
    first: trimmed(name.first),
    middle: item.config?.show_middle === false ? '' : trimmed(name.middle),
    last: trimmed(name.last),
  };
  return encoded.first || encoded.middle || encoded.last ? encoded : null;
}

function encodeNumber(value: FieldValue): FormAnswerPayload {
  const raw = trimmed(value);
  if (!raw) return null;
  const number = Number(raw);
  return Number.isFinite(number) ? number : raw;
}

type Encoder = (item: FormQuestionItem, value: FieldValue) => FormAnswerPayload;

const encodeList: Encoder = (_, value) => (Array.isArray(value) && value.length ? value : null);
const encodeScale: Encoder = (_, value) => (typeof value === 'number' ? value : null);
// Uploads still in flight or failed (E2's `pending:` / `failed:` markers) are not files yet: never sent, not even in
// a draft. Upload ids are UUIDs.
const encodeFiles: Encoder = (item, value) =>
  encodeList(item, Array.isArray(value) ? value.filter((id) => !/^(pending|failed):/.test(id)) : null);

const ENCODERS: Partial<Record<FormQuestionItem['type'], Encoder>> = {
  file_upload: encodeFiles,
  checkboxes: encodeList,
  full_name: (item, value) => encodeFullName(value, item),
  yes_no: (_, value) => (typeof value === 'boolean' ? value : null),
  consent: (_, value) => (value === true ? true : null),
  rating: encodeScale,
  linear_scale: encodeScale,
  number: (_, value) => encodeNumber(value),
  phone: (_, value) => {
    const raw = trimmed(value);
    return raw ? normalizePhone(raw) : null;
  },
};

function encodeUserInput(item: FormQuestionItem, value: FieldValue): FormAnswerPayload {
  const encoder = ENCODERS[item.type];
  if (encoder) return encoder(item, value);
  return trimmed(value) || null;
}

/** The API encoding of one answer (contract section 5): null when unanswered. */
export function encodeValue(item: FormQuestionItem, value: FieldValue, member: FormMemberContext | null): FormAnswerPayload {
  if (isMemberProfile(item)) {
    if (item.type === 'email' || item.type === 'phone') {
      return encodeAccountContact(value, needsFreshContactProof(item));
    }
    return {expected: profileValue(item, member)};
  }
  if (needsVerification(item)) return encodeVerified(item, value);
  return encodeUserInput(item, value);
}

/** Every question's answer in the API encoding; layout items produce none. */
export function encodeAnswers(
  items: FormItem[],
  answers: FormAnswers,
  member: FormMemberContext | null,
): FormAnswersPayload {
  return Object.fromEntries(
    questionsOf(items).map((item) => [item.id, encodeValue(item, answers[item.id] ?? null, member)]),
  );
}

/**
 * Saved progress (a private draft): what the member typed and chose, in the API encoding, without
 * verification proofs (a draft never carries one; a resumed answer is verified again) and without the
 * account values on display (the account is read again whenever the form is opened).
 */
export function encodeDraftAnswers(
  items: FormItem[],
  answers: FormAnswers,
  member: FormMemberContext | null,
): FormAnswersPayload {
  const encoded: FormAnswersPayload = {};
  for (const item of questionsOf(items)) {
    if (isMemberProfile(item)) {
      if (item.type === 'email' || item.type === 'phone') encoded[item.id] = encodeAccountContact(answers[item.id], false);
      continue;
    }
    const value = encodeValue(item, answers[item.id] ?? null, member);
    encoded[item.id] = needsVerification(item) && isRecord(value) ? {value: String(value.value ?? '')} : value;
  }
  return encoded;
}
