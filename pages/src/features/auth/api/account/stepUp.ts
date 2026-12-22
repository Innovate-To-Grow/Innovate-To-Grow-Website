// The account step-up: one code to an already verified email address or phone number of the member's choice
// buys a short-lived grant, which authorizes ordinary profile changes (name, organization, job title).

import { withVerifiedSend } from '@/features/auth/verification';
import { authApi } from '../session/client';
import { getStoredSession, updateStoredUser } from '../session/storage';
import type { ProfileResponse } from '../contracts/types';

export type StepUpContactKind = 'email' | 'phone';

/** One of the member's verified contacts, named by kind and id (the server resolves the address). */
export interface StepUpTarget {
  contact_kind: StepUpContactKind;
  contact_id: string;
}

export interface StepUpCodeResponse {
  detail: string;
  challenge_id: string;
  channel: 'email' | 'sms';
  /** Masked destination, e.g. "j•••@ucmerced.edu". */
  destination: string;
}

export interface StepUpGrantResponse {
  detail: string;
  /** Short-lived secret: keep it in memory only, never in storage. */
  grant: string;
  expires_at: string;
}

/** The profile fields a verified update may change (`title` is the member's job title). */
export type VerifiedProfileField = 'first_name' | 'middle_name' | 'last_name' | 'organization' | 'title';
export type VerifiedProfileValues = Partial<Record<VerifiedProfileField, string>>;

export interface VerifiedProfileUpdate {
  grant: string;
  changes: VerifiedProfileValues;
  /** The value each changed field had when the member started editing (optimistic concurrency). */
  expected: VerifiedProfileValues;
}

/** Sends the step-up code to the chosen verified contact (ALTCHA-protected like every code send). */
export const requestStepUpCode = async (target: StepUpTarget): Promise<StepUpCodeResponse> =>
  withVerifiedSend({
    operation: 'account_update.request_code',
    destinationKind: target.contact_kind,
    destination: target.contact_id,
    extraChallenge: { contact_kind: target.contact_kind, contact_id: target.contact_id },
    execute: async (verification) => {
      const response = await authApi.post<StepUpCodeResponse>('/authn/profile/step-up/request-code/', {
        contact_kind: target.contact_kind,
        contact_id: target.contact_id,
        ...verification,
      });
      return response.data;
    },
  });

/** Checks the code (single use) and returns the grant. */
export const verifyStepUpCode = async (
  target: StepUpTarget & { challenge_id: string; code: string },
): Promise<StepUpGrantResponse> => {
  const response = await authApi.post<StepUpGrantResponse>('/authn/profile/step-up/verify-code/', {
    contact_kind: target.contact_kind,
    contact_id: target.contact_id,
    challenge_id: target.challenge_id,
    code: target.code,
  });
  return response.data;
};

/**
 * Applies a verified profile change. Like `updateProfileFields`, the stored copy of the member's name (the header's
 * account button) is refreshed and the other React roots are told through `i2g-auth-state-change`; the unverified
 * `PATCH /authn/profile/` is never called.
 */
export const applyVerifiedProfileUpdate = async (update: VerifiedProfileUpdate): Promise<ProfileResponse> => {
  const session = getStoredSession();
  const response = await authApi.patch<ProfileResponse>('/authn/profile/verified-update/', update);
  if (
    session &&
    updateStoredUser(
      (user) => ({ ...user, first_name: response.data.first_name, last_name: response.data.last_name }),
      session.generation,
    )
  ) {
    window.dispatchEvent(new Event('i2g-auth-state-change'));
  }
  return response.data;
};
