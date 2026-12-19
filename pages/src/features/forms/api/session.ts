import {authApi} from '@/features/auth';
import {formPath} from './definition';

let pending: Promise<void> | undefined;

/**
 * A first-time guest has no session cookie on the cacheable definition. Share one credentialed round trip
 * across simultaneous fields and embeds before starting requests that bind files or codes to the visitor.
 * Only coalesce in-flight requests so a failed attempt, expired cookie or account change can recover.
 */
export function ensureFormSession(slug: string): Promise<void> {
  pending ??= authApi.post<void>(formPath(slug, 'session/'), {}, {requireFreshIdentity: true})
    .then(() => undefined)
    .finally(() => { pending = undefined; });
  return pending;
}
