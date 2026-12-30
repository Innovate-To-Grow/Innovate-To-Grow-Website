import {useEffect} from 'react';
import {useLocation, useMatches} from 'react-router';
import {useLayout, useSiteName} from '@/hooks/useLayout';
import type {AppPageRoute} from '@/hooks/useAppPage';
import {installSiteIcon, setCanonicalUrl, setOpenGraphSiteName} from '@/lib/document/documentHead';
import {safeHref} from '@/lib/security';
import {useDocumentHead} from '@/hooks/usePageTitle';

export interface RouteHandle {
  /** CMS copy for an interactive page, including its alternate URL if it has one. */
  appPage?: AppPageRoute;
  /** Browser tab title while the layout loads or for routes without editable copy. */
  title?: string;
  /** The page's meta description, until the page states its own. */
  description?: string;
  /** Keeps every page under this route out of search indexes (user-made content). */
  noindex?: boolean;
}

/**
 * Sets the tab title, meta description and robots tag from the matched routes' `handle`s (the deepest
 * title and description win; any noindex applies), and the canonical URL from the location. Rendered
 * before the layout, so its effects run before the page's own: a page that names or describes itself
 * from its data (CMS pages, news stories, projects) still has the last word.
 */
export const RouteDocumentTitle = () => {
  const {site} = useLayout();
  const siteName = useSiteName();
  const iconUrl = safeHref(site?.site_icon_url);
  useEffect(() => {
    if (iconUrl !== '#') return installSiteIcon(iconUrl);
  }, [iconUrl]);
  useEffect(() => setOpenGraphSiteName(siteName), [siteName]);
  useDocumentHead(null, {description: site?.meta_description}, 'site');

  const handles = useMatches().map((match) => match.handle as RouteHandle | undefined);
  const appPage = handles.map((handle) => handle?.appPage).filter(Boolean).at(-1);
  const copy = appPage && site?.app_pages?.[appPage];
  const title = copy?.title ?? handles.map((handle) => handle?.title).filter(Boolean).at(-1);
  const description = copy?.meta_description ?? handles.map((handle) => handle?.description).filter(Boolean).at(-1);
  const noindex = handles.some((handle) => handle?.noindex);
  useDocumentHead(title, {description, noindex}, 'route');

  const {pathname} = useLocation();
  useEffect(() => {
    setCanonicalUrl(new URL(pathname, window.location.origin).href);
  }, [pathname]);
  return null;
};
