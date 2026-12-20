import {authApi} from '@/features/auth';
import {formPath} from './definition';
import {ensureFormSession} from './session';

// The upload endpoints read a valid Bearer token but treat an expired one as a guest (soft JWT). Refreshing first
// keeps a signed-in member's uploads bound to the member, as the submission that attaches them will be.
const MEMBER_AWARE = {requireFreshIdentity: true} as const;

/** `POST dynamic-forms/<slug>/uploads/` (201): a temporary upload, bound to this form, version, question and visitor. */
export interface FormUpload {
  id: string;
  /** The sanitized file name (plain text). */
  name: string;
  size: number;
  content_type: string;
  expires_at: string;
  scan_status: string;
}

export interface UploadFormFileInput {
  version_id: string;
  field_id: string;
  file: File;
}

/**
 * Uploads one file for a file question. Works signed out too: the guest session cookie (authApi sends credentials)
 * is who the upload belongs to, as for the submission that later attaches it. `onProgress` receives 0..1.
 */
export async function uploadFormFile(
  slug: string,
  {version_id, field_id, file}: UploadFormFileInput,
  onProgress?: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<FormUpload> {
  await ensureFormSession(slug);
  const body = new FormData();
  body.append('version_id', version_id);
  body.append('field_id', field_id);
  body.append('file', file);
  const response = await authApi.post<FormUpload>(formPath(slug, 'uploads/'), body, {
    ...MEMBER_AWARE,
    signal,
    onUploadProgress: (event) => {
      if (onProgress && event.total) onProgress(Math.min(1, event.loaded / event.total));
    },
  });
  return response.data;
}

/** Removes one of the visitor's temporary uploads (204). */
export async function deleteFormUpload(slug: string, uploadId: string): Promise<void> {
  await authApi.delete(formPath(slug, `uploads/${encodeURIComponent(uploadId)}/`), MEMBER_AWARE);
}
