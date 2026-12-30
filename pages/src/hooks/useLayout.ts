import { createContext, useContext } from 'react';
import type { FooterContentResponse, HeaderLink, Menu, PublicSite } from '@/types/layout';

export type LayoutLoadState = 'loading' | 'ready' | 'error';

export interface LayoutContextValue {
  state: LayoutLoadState;
  menus: Menu[];
  headerMenuId?: string | null;
  site?: PublicSite;
  /** Null/absent until the layout has loaded (or when the backend does not send header links). */
  headerLinks?: HeaderLink[] | null;
  footer: FooterContentResponse | null;
  error: string | null;
}

export const defaultLayoutContext: LayoutContextValue = {
  state: 'loading',
  menus: [],
  headerLinks: null,
  footer: null,
  error: null,
};

export const LayoutContext = createContext<LayoutContextValue>(defaultLayoutContext);

export const useLayout = () => useContext(LayoutContext);

// Capture the HTML fallback before a route updates Open Graph.
const htmlSiteName = typeof document === 'undefined' ? '' :
  document.head.querySelector<HTMLMetaElement>('meta[property="og:site_name"]')?.content;

export const DEFAULT_SITE_NAME = htmlSiteName || 'Innovate to Grow';

export const siteNameFor = (site?: PublicSite) => site?.site_name?.trim() || DEFAULT_SITE_NAME;

export const useSiteName = () => siteNameFor(useLayout().site);

export const useSiteShortName = () => {
  const {site} = useLayout();
  const fullName = siteNameFor(site);
  return (site?.site_short_name ?? 'I2G').trim() || fullName;
};
