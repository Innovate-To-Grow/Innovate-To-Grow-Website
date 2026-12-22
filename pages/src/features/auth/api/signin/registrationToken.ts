/**
 * The token `/authn/register/` returns to the browser that chose the password.
 *
 * The backend applies the chosen password only when this token comes back with the verification code, so a
 * password someone else set for an address they do not own never survives the owner's verification. It is kept in
 * memory and in localStorage, so the emailed link opened in another tab of the same browser still completes the
 * registration with the password. Without it the account is still created, with no password.
 */

const STORAGE_KEY = 'i2g-registration-token';
// Longer than a code lives (10 minutes) so a later "resend code" from the same browser still applies the password.
const TOKEN_TTL_MS = 24 * 60 * 60 * 1000;

interface StoredRegistrationToken {
  email: string;
  token: string;
  expires_at: number;
}

let memoryToken: StoredRegistrationToken | null = null;

const normalizeEmail = (email: string): string => email.trim().toLowerCase();

const readStored = (): StoredRegistrationToken | null => {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredRegistrationToken>;
    if (typeof parsed.email !== 'string' || typeof parsed.token !== 'string' || typeof parsed.expires_at !== 'number') {
      return null;
    }
    return {email: parsed.email, token: parsed.token, expires_at: parsed.expires_at};
  } catch {
    return null;
  }
};

export const rememberRegistrationToken = (email: string, token: string): void => {
  memoryToken = {email: normalizeEmail(email), token, expires_at: Date.now() + TOKEN_TTL_MS};
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(memoryToken));
  } catch {
    // Storage blocked (private mode, quota): the in-memory copy still covers the in-app verify step.
  }
};

export const readRegistrationToken = (email: string): string | undefined => {
  const entry = memoryToken ?? readStored();
  if (!entry || entry.email !== normalizeEmail(email) || entry.expires_at <= Date.now()) return undefined;
  return entry.token;
};

export const forgetRegistrationToken = (): void => {
  memoryToken = null;
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Nothing stored.
  }
};
