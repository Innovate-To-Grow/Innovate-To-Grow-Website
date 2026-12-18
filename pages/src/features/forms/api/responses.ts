import {authApi} from '@/features/auth';
import {formPath} from './definition';
import type {
  FormDraft,
  OwnResponse,
  SaveDraftPayload,
  SubmitPayload,
  SubmitResult,
  UpdateResponsePayload,
} from './types';

/**
 * Submits a response. Works signed out too: authApi then sends no Authorization header, and its
 * credentials carry the guest session cookie that form-scoped proofs and uploads are bound to.
 * The endpoint reads an expired Bearer token as a guest (soft JWT), so a signed-in member's token is
 * refreshed first: the submission must run as the same principal as the member's uploads and proofs.
 */
export async function submitFormResponse(slug: string, payload: SubmitPayload): Promise<SubmitResult> {
  const response = await authApi.post<SubmitResult>(formPath(slug, 'responses/'), payload, {requireFreshIdentity: true});
  return response.data;
}

/** The signed-in member's own submitted response (404 for anyone else). */
export async function fetchOwnResponse(slug: string, responseId: string, signal?: AbortSignal): Promise<OwnResponse> {
  const response = await authApi.get<OwnResponse>(
    formPath(slug, `responses/${encodeURIComponent(responseId)}/`),
    {signal},
  );
  return response.data;
}

/** Replaces the answers of the member's own response while the form allows editing. */
export async function updateOwnResponse(
  slug: string,
  responseId: string,
  payload: UpdateResponsePayload,
): Promise<SubmitResult> {
  const response = await authApi.put<SubmitResult>(
    formPath(slug, `responses/${encodeURIComponent(responseId)}/`),
    payload,
  );
  return response.data;
}

/** The member's saved progress, or null when there is none. */
export async function fetchDraft(slug: string, signal?: AbortSignal): Promise<FormDraft | null> {
  try {
    const response = await authApi.get<FormDraft>(formPath(slug, 'draft/'), {signal});
    return response.data;
  } catch (error: unknown) {
    if ((error as {response?: {status?: number}}).response?.status === 404) return null;
    throw error;
  }
}

export async function saveDraft(slug: string, payload: SaveDraftPayload): Promise<FormDraft> {
  const response = await authApi.put<FormDraft>(formPath(slug, 'draft/'), payload);
  return response.data;
}

export async function deleteDraft(slug: string): Promise<void> {
  await authApi.delete(formPath(slug, 'draft/'));
}
