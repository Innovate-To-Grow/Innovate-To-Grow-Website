import type {
  FormChoiceOption,
  FormItem,
  FormLayoutItem,
  FormMemberContext,
  FormQuestionItem,
  FullNameAnswer,
} from '@/features/forms/api';

const LAYOUT_TYPES = new Set<string>(['section', 'page_break', 'heading', 'description', 'divider']);

export function isLayoutItem(item: FormItem): item is FormLayoutItem {
  return LAYOUT_TYPES.has(item.type);
}

export function isQuestion(item: FormItem): item is FormQuestionItem {
  return !isLayoutItem(item);
}

export function questionsOf(items: FormItem[]): FormQuestionItem[] {
  return items.filter(isQuestion);
}

/** A question whose value is read from the signed-in member's account. */
export function isMemberProfile(item: FormQuestionItem): boolean {
  return item.source === 'member_profile';
}

/** A respondent-typed email/phone that must be verified before it is accepted. */
export function needsVerification(item: FormQuestionItem): boolean {
  return (
    item.source !== 'member_profile'
    && (item.type === 'email' || item.type === 'phone')
    && item.verification?.mode === 'required'
  );
}

/** A verified account contact also needs a code issued specifically for this question. */
export function needsFreshContactProof(item: FormQuestionItem): boolean {
  return (
    isMemberProfile(item)
    && (item.type === 'email' || item.type === 'phone')
    && item.verification?.mode === 'required'
    && item.verification.accept_account_verified === false
  );
}

export function optionsOf(item: FormQuestionItem): FormChoiceOption[] {
  const options = item.config?.options;
  return Array.isArray(options) ? options.filter((option) => option && typeof option.id === 'string') : [];
}

export function numberConfig(item: FormQuestionItem, key: 'min' | 'max' | 'min_length' | 'max_length'): number | null {
  const value = item.config?.[key];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** Inclusive bounds of a rating (1..max) or linear scale (min..max) question. */
export function scaleBounds(item: FormQuestionItem): {min: number; max: number} {
  if (item.type === 'rating') return {min: 1, max: numberConfig(item, 'max') ?? 5};
  return {min: numberConfig(item, 'min') ?? 1, max: numberConfig(item, 'max') ?? 5};
}

const NAME_DEFAULT_MAX = 150;
const LONG_DEFAULT_MAX = 255;

/** The longest accepted text for a text-like question (server defaults when unset). */
export function maxLengthOf(item: FormQuestionItem): number {
  const configured = numberConfig(item, 'max_length');
  if (configured !== null) return configured;
  switch (item.type) {
    case 'short_text':
      return 300;
    case 'paragraph':
      return 5000;
    case 'first_name':
    case 'middle_name':
    case 'last_name':
    case 'full_name':
      return NAME_DEFAULT_MAX;
    case 'url':
      return 2000;
    case 'email':
      return 254;
    default:
      return LONG_DEFAULT_MAX;
  }
}

/** The account value a `member_profile` text or full-name question shows (empty when the account has none). */
export function profileValue(item: FormQuestionItem, member: FormMemberContext | null): string | FullNameAnswer {
  const profile = member?.profile ?? {};
  const read = (key: keyof typeof profile) => (typeof profile[key] === 'string' ? profile[key] : '');
  if (item.type === 'full_name') {
    return {first: read('first_name'), middle: item.config?.show_middle === false ? '' : read('middle_name'), last: read('last_name')};
  }
  switch (item.account?.profile_field) {
    case 'first_name':
    case 'middle_name':
    case 'last_name':
    case 'organization':
    case 'job_title':
      return read(item.account.profile_field);
    default:
      return '';
  }
}

export function joinFullName(name: FullNameAnswer): string {
  return [name.first, name.middle, name.last].map((part) => part.trim()).filter(Boolean).join(' ');
}
