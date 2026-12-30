import {useEffect} from 'react';
import {claimDocumentHead, setOpenGraphTitle, type HeadClaimLevel} from '@/lib/document/documentHead';

import {DEFAULT_SITE_NAME, useSiteName} from '@/hooks/useLayout';

export const formatDocumentTitle = (pageTitle: string, siteName = DEFAULT_SITE_NAME): string =>
  `${pageTitle} | ${siteName}`;

export interface PageMetaOptions {
  /** One or two sentences for search results; blank keeps the route's or the site's description. */
  description?: string | null;
  /** Keeps the page out of search indexes: not-found and unavailable states, user-made pages. */
  noindex?: boolean;
}

/** usePageTitle with the claim level: route defaults (RouteDocumentTitle) lose to the page's own. */
export function useDocumentHead(
  pageTitle: string | null | undefined,
  {description, noindex = false}: PageMetaOptions,
  level: HeadClaimLevel,
): void {
  const siteName = useSiteName();
  useEffect(() => {
    const trimmed = pageTitle?.trim();
    if (!trimmed) return;
    document.title = formatDocumentTitle(trimmed, siteName);
    setOpenGraphTitle(trimmed);
  }, [pageTitle, siteName]);

  useEffect(() => {
    if (!description?.trim() && !noindex) return;
    return claimDocumentHead({description, noindex}, level);
  }, [description, noindex, level]);
}

/**
 * Names the browser tab after the page. Pages whose title comes from their data (a news story, a
 * project) call this with that data; pages with a fixed name get it from their route's `handle`.
 * A blank title leaves the current one in place. `options` adds the page's meta description and marks
 * error and not-found states noindex (both are withdrawn when the page unmounts).
 */
export function usePageTitle(pageTitle: string | null | undefined, options: PageMetaOptions = {}): void {
  useDocumentHead(pageTitle, options, 'page');
}
