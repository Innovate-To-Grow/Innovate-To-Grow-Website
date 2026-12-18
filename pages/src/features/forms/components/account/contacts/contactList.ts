import type {ContactEmail, ContactPhone} from '@/features/auth';
import type {
  ContactAnswer,
  FormMemberContext,
  FormMemberEmail,
  FormMemberPhone,
  FormQuestionItem,
} from '@/features/forms/api';
import {formatE164ForDisplay} from '@/lib/format/phoneInput';
import type {FieldValue} from '../../state/model/formState';
import {usPhoneDigits} from '../../state/model/encode';
import {emailError} from '../../state/rules/textRules';

/** One of the member's own emails or phones, as the selector lists it. */
export interface ContactRow {
  id: string;
  /** The address, or the formatted number. */
  text: string;
  /** The actual address or E.164 number, independent of its display formatting. */
  destination: string;
  /** "Secondary" / "Other" for emails that are not primary; phones have no type. */
  typeLabel: string | null;
  /** Emails only: phones never claim to be primary. */
  primary: boolean;
  verified: boolean;
  /** Why this contact cannot answer the question (outside its allowed domains, not a US number), or null. */
  ineligible: string | null;
}

const TYPE_LABELS: Record<string, string> = {secondary: 'Secondary', other: 'Other'};

export const isEmailQuestion = (item: FormQuestionItem): boolean => item.type === 'email';

function emailRow(item: FormQuestionItem, email: FormMemberEmail): ContactRow {
  const primary = email.is_primary;
  return {
    id: email.id,
    text: email.address,
    destination: email.address,
    typeLabel: primary ? null : (TYPE_LABELS[email.type] ?? null),
    primary,
    verified: email.verified,
    ineligible: emailError(item, email.address.trim().toLowerCase()) ? 'Not accepted for this question.' : null,
  };
}

function phoneRow(phone: FormMemberPhone): ContactRow {
  return {
    id: phone.id,
    text: phone.display || formatE164ForDisplay(phone.e164),
    destination: phone.e164,
    typeLabel: null,
    primary: false,
    verified: phone.verified,
    ineligible: usPhoneDigits(phone.e164) ? null : 'Only US phone numbers can be used.',
  };
}

/** Every email (or phone) on the member's account, verified or not, in the server's order. */
export function contactRows(item: FormQuestionItem, member: FormMemberContext | null): ContactRow[] {
  if (isEmailQuestion(item)) return (member?.emails ?? []).map((email) => emailRow(item, email));
  return (member?.phones ?? []).map(phoneRow);
}

export function selectedContactId(value: FieldValue): string | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const id = (value as Partial<ContactAnswer>).contact_id;
  return typeof id === 'string' && id ? id : null;
}

/** A contact the account API just created, in the member context's shape. */
export function memberEmailOf(created: ContactEmail): FormMemberEmail {
  return {
    id: created.id,
    address: created.email_address,
    type: created.email_type,
    is_primary: created.email_type === 'primary',
    verified: created.verified,
  };
}

export function memberPhoneOf(created: ContactPhone): FormMemberPhone {
  return {
    id: created.id,
    e164: created.phone_number,
    display: formatE164ForDisplay(created.phone_number),
    verified: created.verified,
    is_default: false,
  };
}
