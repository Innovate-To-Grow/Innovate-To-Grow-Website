import {VerificationFlowError} from '@/features/auth';
import {isRateLimited, rateLimitMessage, retryAfterMs} from '@/lib/api/rateLimit';

export const NETWORK_ERROR = "We couldn't reach the server. Check your connection and try again.";
export const GENERIC_ERROR = 'Something went wrong. Please try again.';

// Fields of an error body that carry data, never a sentence for the visitor.
const DATA_KEYS = new Set(['code', 'retry_after', 'request_id', 'challenge_id', 'current', 'version', 'response_id']);

/** Server text shown to visitors must be short plain text. */
export const isSafeText = (value: unknown): value is string =>
  typeof value === 'string' && value.trim().length > 0 && value.length <= 300 && !/[<>]/.test(value);

interface ErrorShape {
  response?: {status?: number; data?: unknown};
  code?: string;
  name?: string;
}

const shape = (error: unknown): ErrorShape => (error && typeof error === 'object' ? (error as ErrorShape) : {});

/** The request was cancelled on purpose (the visitor cancelled, or the form went away): nothing to report. */
export const isCancelled = (error: unknown): boolean =>
  shape(error).code === 'ERR_CANCELED' || shape(error).name === 'CanceledError' || shape(error).name === 'AbortError';

export const errorStatus = (error: unknown): number | null => shape(error).response?.status ?? null;

/** The machine-readable `code` of an API error body ('' when there is none). */
export function errorCode(error: unknown): string {
  const data = shape(error).response?.data;
  const code = data && typeof data === 'object' ? (data as {code?: unknown}).code : undefined;
  return typeof code === 'string' ? code : '';
}

function bodyMessage(data: unknown): string | null {
  if (!data || typeof data !== 'object') return null;
  const body = data as Record<string, unknown>;
  if (isSafeText(body.detail)) return body.detail;
  for (const [key, value] of Object.entries(body)) {
    if (DATA_KEYS.has(key) || key === 'detail') continue;
    const first = Array.isArray(value) ? value[0] : value;
    if (isSafeText(first)) return first;
  }
  return null;
}

/** What to tell the visitor about a failed account, verification or upload request. */
export function requestErrorMessage(error: unknown, fallback: string = GENERIC_ERROR): string {
  if (error instanceof VerificationFlowError && isSafeText(error.message)) return error.message;
  if (isRateLimited(error)) return rateLimitMessage(error);
  const response = shape(error).response;
  if (!response) return NETWORK_ERROR;
  return bodyMessage(response.data) ?? fallback;
}

/** When a refused send may be tried again (epoch ms), if the server said so. */
export function retryAt(error: unknown, now: number = Date.now()): number | null {
  if (!isRateLimited(error)) return null;
  const wait = retryAfterMs(error);
  return wait === null ? null : now + wait;
}
