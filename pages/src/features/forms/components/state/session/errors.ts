import type {FormVersionRef} from '@/features/forms/api';
import {isRateLimited, rateLimitMessage} from '@/lib/api/rateLimit';

export interface ParsedFormError {
  /** HTTP status, or null when no answer arrived (network failure). */
  status: number | null;
  code: string;
  detail: string;
  fieldErrors: Record<string, string[]>;
  version: FormVersionRef | null;
  responseId: string | null;
}

/** Server text shown to visitors must be short plain text. */
const isSafeText = (value: unknown): value is string =>
  typeof value === 'string' && value.trim().length > 0 && value.length <= 300 && !/[<>]/.test(value);

function safeFieldErrors(raw: unknown): Record<string, string[]> {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
  const errors: Record<string, string[]> = {};
  for (const [id, messages] of Object.entries(raw as Record<string, unknown>)) {
    const list = (Array.isArray(messages) ? messages : [messages]).filter(isSafeText);
    if (list.length) errors[id] = list;
  }
  return errors;
}

export function parseFormError(error: unknown): ParsedFormError {
  const response = (error as {response?: {status?: unknown; data?: unknown}} | null)?.response;
  const body = (response?.data && typeof response.data === 'object' ? response.data : {}) as Record<string, unknown>;
  const version = body.version as Partial<FormVersionRef> | undefined;
  return {
    status: typeof response?.status === 'number' ? response.status : null,
    code: typeof body.code === 'string' ? body.code : '',
    detail: isSafeText(body.detail) ? body.detail : '',
    fieldErrors: safeFieldErrors(body.field_errors),
    version: version && typeof version.id === 'string' ? {id: version.id, number: Number(version.number) || 0} : null,
    responseId: typeof body.response_id === 'string' ? body.response_id : null,
  };
}

const CODE_MESSAGES: Record<string, string> = {
  form_closed: 'This form is no longer accepting responses.',
  form_full: 'This form is no longer accepting responses.',
  form_not_open: 'This form is not open for responses yet.',
  already_submitted: 'You have already submitted this form.',
  login_required: 'Your session has ended. Sign in again to submit your answers.',
  not_eligible: 'Your account is not eligible to respond to this form.',
  invalid_answers: 'Some answers need your attention.',
  verification_required: 'Verify the highlighted answers before submitting.',
  account_value_changed: 'Your account information changed. Please review the highlighted answers.',
  submission_conflict: 'Your response could not be saved because of a conflict. Please try again.',
};

export const NETWORK_MESSAGE = "We couldn't reach the server. Check your connection and try again.";
export const GENERIC_MESSAGE = "We couldn't submit your response. Please try again.";

/** What to tell the visitor about a failed request. */
export function failureMessage(error: unknown, parsed: ParsedFormError): string {
  if (isRateLimited(error)) return rateLimitMessage(error);
  if (parsed.status === null) return NETWORK_MESSAGE;
  if (parsed.code === 'not_eligible' && parsed.detail) return parsed.detail;
  return CODE_MESSAGES[parsed.code] ?? (parsed.status < 500 && parsed.detail ? parsed.detail : GENERIC_MESSAGE);
}
