import type {VerifiedProfileField, VerifiedProfileValues} from '@/features/auth';
import type {FormMemberContext, FormProfileTextKey, FormQuestionItem, FormTrustedChannel} from '@/features/forms/api';
import {joinFullName, profileValue} from '../../state/model/items';

/** One account field an inline edit changes (a full name edits its parts separately). */
export interface ProfilePart {
  key: VerifiedProfileField;
  label: string;
  maxLength: number;
  required: boolean;
  autoComplete: string;
}

const FIRST: ProfilePart = {key: 'first_name', label: 'First name', maxLength: 150, required: true, autoComplete: 'given-name'};
const MIDDLE: ProfilePart = {key: 'middle_name', label: 'Middle name', maxLength: 255, required: false, autoComplete: 'additional-name'};
const LAST: ProfilePart = {key: 'last_name', label: 'Last name', maxLength: 150, required: true, autoComplete: 'family-name'};
const SINGLE: Record<string, ProfilePart> = {
  first_name: FIRST,
  middle_name: MIDDLE,
  last_name: LAST,
  organization: {key: 'organization', label: 'Organization', maxLength: 255, required: false, autoComplete: 'organization'},
  job_title: {key: 'title', label: 'Job title', maxLength: 255, required: false, autoComplete: 'organization-title'},
};

/** The account fields this question edits (only the allowlisted profile fields; never contacts or settings). */
export function editableParts(item: FormQuestionItem): ProfilePart[] {
  if (item.type === 'full_name') {
    if (item.config?.show_middle === false) return [FIRST, LAST];
    return [FIRST, {...MIDDLE, required: item.config?.require_middle === true}, LAST];
  }
  const part = item.account?.profile_field ? SINGLE[item.account.profile_field] : undefined;
  return part ? [part] : [];
}

/** The member context names the job title `job_title`; the account API calls it `title`. */
export const contextKeyOf = (key: VerifiedProfileField): FormProfileTextKey => (key === 'title' ? 'job_title' : key);

/** The account's current values of the edited fields ("" when empty). */
export function accountValues(parts: ProfilePart[], member: FormMemberContext | null): VerifiedProfileValues {
  const profile = member?.profile ?? {};
  return Object.fromEntries(parts.map((part) => [part.key, (profile[contextKeyOf(part.key)] ?? '').trim()]));
}

/** What the question shows: the account value, a full name joined. */
export function shownValue(item: FormQuestionItem, member: FormMemberContext | null): string {
  const value = profileValue(item, member);
  return (typeof value === 'string' ? value : joinFullName(value)).trim();
}

export function partsText(parts: ProfilePart[], values: VerifiedProfileValues): string {
  return parts.map((part) => (values[part.key] ?? '').trim()).filter(Boolean).join(' ');
}

/** The fields whose typed value differs from what the account had, with the values the server must still find. */
export function changesOf(parts: ProfilePart[], draft: VerifiedProfileValues, baseline: VerifiedProfileValues) {
  const changes: VerifiedProfileValues = {};
  const expected: VerifiedProfileValues = {};
  for (const part of parts) {
    const typed = (draft[part.key] ?? '').trim();
    const before = baseline[part.key] ?? '';
    if (typed !== before) {
      changes[part.key] = typed;
      expected[part.key] = before;
    }
  }
  return {changes, expected, changed: Object.keys(changes).length > 0};
}

/**
 * After a conflict: the member's own changes on top of the account's current values. A field the member left as it
 * was follows the account, so saving again never reverts a change made elsewhere meanwhile.
 */
export function rebaseDraft(
  parts: ProfilePart[],
  draft: VerifiedProfileValues,
  baseline: VerifiedProfileValues,
  latest: VerifiedProfileValues,
): VerifiedProfileValues {
  return Object.fromEntries(
    parts.map((part) => {
      const untouched = (draft[part.key] ?? '').trim() === (baseline[part.key] ?? '');
      return [part.key, untouched ? (latest[part.key] ?? '') : (draft[part.key] ?? '')];
    }),
  );
}

// eslint-disable-next-line no-control-regex -- control characters are exactly what is refused
const CONTROL = /[\u0000-\u001f\u007f]/;

/** Checks before anything is sent (the server applies the same account rules). */
export function draftProblem(parts: ProfilePart[], draft: VerifiedProfileValues): string | null {
  for (const part of parts) {
    const value = (draft[part.key] ?? '').trim();
    if (part.required && !value) return `Enter your ${part.label.toLowerCase()}.`;
    if (value.length > part.maxLength) return `${part.label} can be at most ${part.maxLength} characters.`;
    if (CONTROL.test(value)) return `${part.label} cannot contain control characters.`;
  }
  return null;
}

/** The profile as the member context names it, from the account API's answer. */
export function profileFromAccount(values: Partial<Record<VerifiedProfileField, unknown>>, parts: ProfilePart[]) {
  return Object.fromEntries(
    parts.map((part) => [contextKeyOf(part.key), typeof values[part.key] === 'string' ? (values[part.key] as string) : '']),
  );
}

const maskAddress = (address: string): string => {
  const at = address.indexOf('@');
  return at > 0 ? `${address[0]}•••${address.slice(at)}` : '•••';
};

/** A preview's stand-in for the member's trusted channels (its synthetic verified contacts, masked). */
export function previewChannels(member: FormMemberContext | null): FormTrustedChannel[] {
  const emails = (member?.emails ?? []).filter((email) => email.verified);
  const phones = (member?.phones ?? []).filter((phone) => phone.verified);
  return [
    ...emails.map((email) => ({kind: 'email' as const, contact_id: email.id, masked: maskAddress(email.address)})),
    ...phones.map((phone) => ({kind: 'phone' as const, contact_id: phone.id, masked: `(•••) •••-${phone.e164.slice(-4)}`})),
  ];
}
