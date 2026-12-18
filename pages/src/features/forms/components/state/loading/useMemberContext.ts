import {useCallback, useEffect, useState} from 'react';
import {fetchFormMemberContext, type FormMemberContext} from '@/features/forms/api';

export type MemberLoad =
  | {status: 'idle'}
  | {status: 'loading'}
  | {status: 'ready'; context: FormMemberContext}
  | {status: 'error'};

/** What previews show for "the signed-in member": synthetic, never a real account. */
export const PREVIEW_MEMBER_CONTEXT: FormMemberContext = {
  eligibility: {eligible: true, code: '', detail: ''},
  existing_response: null,
  draft: null,
  profile: {
    first_name: 'Alex',
    middle_name: '',
    last_name: 'Example',
    organization: 'Example Organization',
    job_title: 'Project Lead',
  },
  emails: [
    {id: 'preview-email-1', address: 'alex@example.edu', type: 'primary', is_primary: true, verified: true},
    {id: 'preview-email-2', address: 'alex.example@example.com', type: 'secondary', is_primary: false, verified: false},
  ],
  phones: [
    {id: 'preview-phone-1', e164: '+12095550100', display: '(209) 555-0100', verified: true, is_default: true},
    {id: 'preview-phone-2', e164: '+12095550101', display: '(209) 555-0101', verified: false, is_default: false},
  ],
  trusted_channels: [],
};

const IDLE: MemberLoad = {status: 'idle'};
const LOADING: MemberLoad = {status: 'loading'};

/**
 * The signed-in member's private context for this form, fetched once per member (and on retry). It stays
 * available after a sign-out so answers typed so far are not thrown away; another member gets a fresh fetch.
 * `reload` refreshes it in place (after the server reported a changed account value).
 */
export function useMemberContext(slug: string | null, memberId: string | null, enabled: boolean, preview: boolean) {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<{key: string; load: MemberLoad} | null>(null);
  const key = enabled && !preview && slug && memberId ? `${slug}:${memberId}:${attempt}` : null;

  useEffect(() => {
    if (!key || !slug) return;
    const controller = new AbortController();
    fetchFormMemberContext(slug, controller.signal).then(
      (context) => {
        if (!controller.signal.aborted) setLoaded({key, load: {status: 'ready', context}});
      },
      () => {
        if (!controller.signal.aborted) setLoaded({key, load: {status: 'error'}});
      },
    );
    return () => controller.abort();
  }, [key, slug]);

  // Resolves once the context is back (account questions wait for it after changing the account).
  const reload = useCallback(async (): Promise<void> => {
    if (!key || !slug) return;
    try {
      const context = await fetchFormMemberContext(slug);
      setLoaded({key, load: {status: 'ready', context}});
    } catch {
      // Keep showing what was loaded; the submission error already tells the member what to review.
    }
  }, [key, slug]);

  const retry = useCallback(() => setAttempt((current) => current + 1), []);

  let load: MemberLoad = IDLE;
  if (preview) load = {status: 'ready', context: PREVIEW_MEMBER_CONTEXT};
  else if (key) load = loaded?.key === key ? loaded.load : LOADING;
  return {load, reload, retry};
}
