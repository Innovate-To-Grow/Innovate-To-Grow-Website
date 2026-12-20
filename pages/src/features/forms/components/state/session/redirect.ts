import {getSafeInternalRedirectPath} from '@/features/auth';

export type RedirectTarget = {kind: 'internal'; path: string} | {kind: 'external'; url: string};

/**
 * Where a confirmation redirect may go: a site-relative path (router navigation) or an absolute https URL
 * without credentials. Anything else (other schemes, protocol-relative, malformed) is refused.
 */
export function resolveRedirect(raw: unknown): RedirectTarget | null {
  if (typeof raw !== 'string') return null;
  const value = raw.trim();
  if (!value) return null;
  if (value.startsWith('/')) {
    const path = getSafeInternalRedirectPath(value);
    return path ? {kind: 'internal', path} : null;
  }
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || !url.hostname || url.username || url.password) return null;
    return {kind: 'external', url: url.href};
  } catch {
    return null;
  }
}

/**
 * Follows a confirmation redirect: in-site paths through the router, https URLs through the browser.
 * Returns false (show the confirmation message instead) when the target is not safe.
 */
export function followRedirect(raw: unknown, navigate: (path: string) => void): boolean {
  const target = resolveRedirect(raw);
  if (!target) return false;
  if (target.kind === 'internal') {
    navigate(target.path);
    return true;
  }
  // Re-validated right before leaving the site: only the normalized https URL is ever assigned.
  const checked = resolveRedirect(target.url);
  if (checked?.kind !== 'external') return false;
  window.location.assign(checked.url);
  return true;
}
