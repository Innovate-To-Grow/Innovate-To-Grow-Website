import {api} from '@/lib/api';
import {authApi} from '@/features/auth';
import type {FormDefinition, FormMemberContext} from './types';

/** `/dynamic-forms/<slug>/` plus an optional sub-path (`me/`, `responses/`, ...). */
export function formPath(slug: string, suffix = ''): string {
  return `/dynamic-forms/${encodeURIComponent(slug)}/${suffix}`;
}

interface DefinitionOptions {
  /**
   * Skip the browser's HTTP cache (the definition is public with `max-age=15`): used after the server
   * reports a newer version, which a cached copy would hide.
   */
  fresh?: boolean;
}

/** The published definition of a form; public and anonymous, so it never carries a session. */
export async function fetchFormDefinition(
  slug: string,
  signal?: AbortSignal,
  {fresh = false}: DefinitionOptions = {},
): Promise<FormDefinition> {
  const response = await api.get<FormDefinition>(formPath(slug), {
    signal,
    ...(fresh ? {params: {fresh: Date.now()}} : {}),
  });
  return response.data;
}

/** The signed-in member's private view of a form: eligibility, own response, draft and account values. */
export async function fetchFormMemberContext(slug: string, signal?: AbortSignal): Promise<FormMemberContext> {
  const response = await authApi.get<FormMemberContext>(formPath(slug, 'me/'), {
    signal,
    requireFreshIdentity: true,
  });
  return response.data;
}
