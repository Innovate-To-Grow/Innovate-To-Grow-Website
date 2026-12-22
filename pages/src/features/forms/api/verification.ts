import {authApi, withVerifiedSend} from '@/features/auth';
import {formPath} from './definition';
import {ensureFormSession} from './session';

// The code endpoints read a valid Bearer token but treat an expired one as a guest (soft JWT), and a proof is bound
// to whoever asked for it. Refreshing first keeps a signed-in member's send, check and submission the same person.
const MEMBER_AWARE = {requireFreshIdentity: true} as const;

export type FormCodeKind = 'email' | 'phone';

export interface SendFormCodeInput {
  version_id: string;
  field_id: string;
  /** The value typed into the question (email address, or phone number as 10 digits). */
  destination: string;
  kind: FormCodeKind;
}

export interface SendFormCodeResult {
  detail: string;
  challenge_id: string;
}

export interface VerifyFormCodeInput {
  version_id: string;
  field_id: string;
  destination: string;
  challenge_id: string;
  code: string;
}

/** The proof a verified answer carries: the challenge id, plus a token for email addresses. */
export interface VerifyFormCodeResult {
  verified: boolean;
  challenge_id: string;
  verification_token?: string;
}

/**
 * Sends a form-scoped code to a typed email address or phone number (guests too). It never touches an account:
 * the proof is bound to this form, version, question and visitor, and only counts for this form's submission.
 */
export async function sendFormCode(slug: string, input: SendFormCodeInput): Promise<SendFormCodeResult> {
  await ensureFormSession(slug);
  return withVerifiedSend({
    operation: input.kind === 'phone' ? 'dynamic_form.send_phone_code' : 'dynamic_form.send_email_code',
    destinationKind: input.kind,
    destination: input.destination,
    extraChallenge: {form_slug: slug, field_id: input.field_id},
    execute: async (verification) => {
      const response = await authApi.post<SendFormCodeResult>(formPath(slug, 'verification/send/'), {
        version_id: input.version_id,
        field_id: input.field_id,
        destination: input.destination,
        ...verification,
      }, MEMBER_AWARE);
      return response.data;
    },
  });
}

/** Checks a form-scoped code; the result goes into the answer (never into storage). */
export async function verifyFormCode(slug: string, input: VerifyFormCodeInput): Promise<VerifyFormCodeResult> {
  const response = await authApi.post<VerifyFormCodeResult>(formPath(slug, 'verification/verify/'), input, MEMBER_AWARE);
  return response.data;
}
