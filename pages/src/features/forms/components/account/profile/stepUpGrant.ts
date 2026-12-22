import {getStoredSession} from '@/features/auth';

// The step-up grant lives in this tab's memory only (never in storage), for its short lifetime, so further profile
// edits on the page need no new code. It belongs to one member and one sign-in: a different member, a new sign-in
// or a sign-out makes it unusable, and the server re-checks it on every use.

/** Stop using a grant this long before the server says it expires (a request takes a moment to arrive). */
export const GRANT_SAFETY_MS = 15_000;

interface HeldGrant {
  owner: string;
  secret: string;
  expiresAt: number;
}

let held: HeldGrant | null = null;

const ownerOf = (memberId: string): string => `${memberId}:${getStoredSession()?.generation ?? ''}`;

/** The grant for `memberId` in this sign-in, if it is still valid. */
export function readStepUpGrant(memberId: string | null, now: number = Date.now()): string | null {
  if (!held || !memberId) return null;
  if (held.owner !== ownerOf(memberId) || now >= held.expiresAt - GRANT_SAFETY_MS) {
    held = null;
    return null;
  }
  return held.secret;
}

export function keepStepUpGrant(memberId: string, secret: string, expiresAt: string): void {
  const expires = Date.parse(expiresAt);
  held = Number.isFinite(expires) ? {owner: ownerOf(memberId), secret, expiresAt: expires} : null;
}

/** Forget the grant (the server refused it, or the member signed out). */
export function dropStepUpGrant(): void {
  held = null;
}
