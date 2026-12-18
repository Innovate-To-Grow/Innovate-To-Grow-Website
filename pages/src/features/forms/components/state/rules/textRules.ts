import type {FormQuestionItem, FullNameAnswer} from '@/features/forms/api';
import {phoneDigitsOf, usPhoneDigits} from '../model/encode';
import {maxLengthOf, numberConfig} from '../model/items';

// Mirrors the server's preset rules (normalize/text.py; no custom regular expressions are ever accepted).
const PATTERNS: Record<string, {test: RegExp; message: string}> = {
  letters: {test: /^[\p{L} ]+$/u, message: 'Use letters and spaces only.'},
  digits: {test: /^[0-9]+$/, message: 'Use digits (0-9) only.'},
  alphanumeric: {test: /^[\p{L}\p{N} ]+$/u, message: 'Use letters, digits and spaces only.'},
  no_spaces: {test: /^\S+$/, message: 'Do not use spaces.'},
};

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
// "mailto:", "javascript:"... but not "example.com:8080"; an address without a scheme is taken as https.
const SCHEME_RE = /^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)/;
const NAME_PART_LIMITS = {first: 150, middle: 255, last: 150} as const;

function lengthError(item: FormQuestionItem, value: string): string | null {
  const max = maxLengthOf(item);
  const min = numberConfig(item, 'min_length');
  if (min !== null && value.length < min) return `Enter at least ${min} characters.`;
  if (value.length > max) return `Enter no more than ${max} characters.`;
  return null;
}

export function emailError(item: FormQuestionItem, value: string): string | null {
  if (value.length > 254 || !EMAIL_RE.test(value)) return 'Enter a valid email address.';
  const domains = (item.config?.allowed_domains ?? []).map((domain) => domain.toLowerCase());
  if (!domains.length) return null;
  // The domain itself or any subdomain of it, as the server allows.
  const domain = value.slice(value.lastIndexOf('@') + 1).toLowerCase();
  if (domains.some((allowed) => domain === allowed || domain.endsWith(`.${allowed}`))) return null;
  return `Use an email address ending in ${domains.map((allowed) => `@${allowed}`).join(', ')}.`;
}

export function phoneError(value: string): string | null {
  if (!/^[0-9]+$/.test(phoneDigitsOf(value))) return 'Enter a US phone number using digits only.';
  return usPhoneDigits(value) ? null : 'Enter a 10-digit US phone number.';
}

const URL_MESSAGE = 'Enter a valid web address starting with http:// or https://.';

export function urlError(value: string): string | null {
  if (/\s/.test(value)) return URL_MESSAGE;
  const candidate = SCHEME_RE.test(value) ? value : `https://${value}`;
  if (candidate.length > 2000) return 'Use a web address of at most 2000 characters.';
  try {
    const url = new URL(candidate);
    const host = url.hostname;
    const validHost = host === 'localhost' || (host.includes('.') && !host.startsWith('.') && !host.endsWith('.'));
    if ((url.protocol === 'http:' || url.protocol === 'https:') && validHost) return null;
  } catch {
    // Not a URL at all.
  }
  return URL_MESSAGE;
}

/** Format and length rules of a non-empty text-like answer. */
export function textError(item: FormQuestionItem, raw: string): string | null {
  const value = raw.trim();
  switch (item.type) {
    case 'email':
      return emailError(item, value);
    case 'phone':
      return phoneError(value);
    case 'url':
      return urlError(value);
    case 'short_text': {
      const pattern = item.config?.pattern ? PATTERNS[item.config.pattern] : undefined;
      if (pattern && !pattern.test.test(value)) return pattern.message;
      return lengthError(item, value);
    }
    default:
      return lengthError(item, value);
  }
}

/** A partly filled name needs its first and last parts (and a middle one when the form asks for it). */
export function fullNameError(item: FormQuestionItem, name: FullNameAnswer): string | null {
  const showMiddle = item.config?.show_middle !== false;
  const first = name.first.trim();
  const middle = showMiddle ? name.middle.trim() : '';
  const last = name.last.trim();
  const parts = {first, middle, last};
  const tooLong = (Object.keys(parts) as Array<keyof typeof parts>).find((key) => parts[key].length > NAME_PART_LIMITS[key]);
  if (tooLong) return `Each part of the name must be at most ${NAME_PART_LIMITS[tooLong]} characters.`;
  if (!first || !last) return 'Enter both a first name and a last name.';
  if (showMiddle && item.config?.require_middle && !middle) return 'Enter a middle name.';
  return null;
}
