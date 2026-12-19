import type {FormAnswerPayload, FormItem} from '@/features/forms/api';
import type {FormAnswers} from '../model/formState';
import {encodeValue} from '../model/encode';
import {isMemberProfile, needsVerification, questionsOf} from '../model/items';

// Answers typed before a sign-in interruption survive the trip to /login in this tab only (sessionStorage),
// bound to who typed them, for 30 minutes. Account values, uploads and verification proofs are never kept.
const PREFIX = 'i2g_dynamic_form_stash:';
export const STASH_TTL_MS = 30 * 60 * 1000;
export const ANONYMOUS_PRINCIPAL = 'anonymous';

interface StoredStash {
  formSlug: string;
  placementKey: string;
  principal: string;
  savedAt: number;
  answers: Record<string, FormAnswerPayload>;
}

function sessionStore(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function stashKey(slug: string, placementKey: string): string {
  return `${PREFIX}${slug}:${placementKey}`;
}

/** The answers worth keeping across a sign-in, in the API encoding. */
export function stashableAnswers(items: FormItem[], answers: FormAnswers): Record<string, FormAnswerPayload> {
  const kept: Record<string, FormAnswerPayload> = {};
  for (const item of questionsOf(items)) {
    if (isMemberProfile(item) || item.type === 'file_upload' || item.type === 'consent') continue;
    const value = answers[item.id] ?? null;
    if (needsVerification(item)) {
      const typed = value && typeof value === 'object' && 'value' in value ? value.value : '';
      kept[item.id] = {value: typeof typed === 'string' ? typed : ''};
    } else {
      kept[item.id] = encodeValue(item, value, null);
    }
  }
  return kept;
}

export function writeStash(
  slug: string,
  placementKey: string,
  principal: string,
  items: FormItem[],
  answers: FormAnswers,
  now = Date.now(),
): void {
  const stash: StoredStash = {
    formSlug: slug,
    placementKey,
    principal,
    savedAt: now,
    answers: stashableAnswers(items, answers),
  };
  try {
    sessionStore()?.setItem(stashKey(slug, placementKey), JSON.stringify(stash));
  } catch {
    // Storage full or blocked: the answers are simply not kept.
  }
}

function parseStash(raw: string | null): StoredStash | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<StoredStash> | null;
    if (
      !parsed
      || typeof parsed.formSlug !== 'string'
      || typeof parsed.placementKey !== 'string'
      || typeof parsed.principal !== 'string'
      || typeof parsed.savedAt !== 'number'
      || !parsed.answers
      || typeof parsed.answers !== 'object'
    ) {
      return null;
    }
    return parsed as StoredStash;
  } catch {
    return null;
  }
}

/** Whoever reads a stash may use it: the same person, or the first member to sign in after an anonymous visitor. */
function mayRestore(stash: StoredStash, principal: string): boolean {
  if (stash.principal === principal) return true;
  return stash.principal === ANONYMOUS_PRINCIPAL && principal !== ANONYMOUS_PRINCIPAL;
}

function readRaw(key: string): string | null {
  try {
    return sessionStore()?.getItem(key) ?? null;
  } catch {
    return null;
  }
}

/** The stashed answers this principal may restore, or null (missing, expired, foreign or malformed). */
export function readStash(
  slug: string,
  placementKey: string,
  principal: string,
  now = Date.now(),
): Record<string, FormAnswerPayload> | null {
  const stash = parseStash(readRaw(stashKey(slug, placementKey)));
  if (!stash || stash.formSlug !== slug || stash.placementKey !== placementKey) return null;
  const age = now - stash.savedAt;
  if (age < 0 || age > STASH_TTL_MS) return null;
  return mayRestore(stash, principal) ? stash.answers : null;
}

/** Drops the stash once a session has read it, whether or not it could be used. */
export function clearStash(slug: string, placementKey: string): void {
  try {
    sessionStore()?.removeItem(stashKey(slug, placementKey));
  } catch {
    // Nothing to clear.
  }
}
