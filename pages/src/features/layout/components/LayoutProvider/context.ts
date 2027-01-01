import type {FooterContentResponse, HeaderLink, Menu} from '@/features/layout/api';
import {useLayout, type LayoutLoadState} from '@/hooks/useLayout';

export {defaultLayoutContext, LayoutContext, useLayout, useSiteName} from '@/hooks/useLayout';
export type {LayoutContextValue, LayoutLoadState} from '@/hooks/useLayout';

export const selectHeaderMenu = (menus: Menu[], id?: string | null): Menu | null => {
  // Even a null choice is authoritative. Only older servers omit the field altogether.
  if (id !== undefined || menus.length < 2) {
    return menus.find(menu => menu.id === id) ?? menus[0] ?? null;
  }

  // Mirror the one-time selection in CMS migration 0039 during a rolling upgrade.
  for (const name of ['main-nav', 'main_nav', 'main', 'default']) {
    const match = menus.find(menu => menu.name?.toLowerCase() === name);
    if (match) return match;
  }
  const sorted = [...menus].sort((a, b) => (a.name ?? '').localeCompare(b.name ?? ''));
  return sorted.find(menu => !/footer|sidebar|side[-_]nav/i.test(menu.name)) ?? sorted[0];
};

export const useMenu = (): { menu: Menu | null; state: LayoutLoadState; error: string | null } => {
  const { menus, headerMenuId, state, error } = useLayout();

  const menu = selectHeaderMenu(menus, headerMenuId);

  return {
    menu,
    state,
    error,
  };
};

export const useFooter = (): { footer: FooterContentResponse | null; state: LayoutLoadState; error: string | null } => {
  const { footer, state, error } = useLayout();
  return { footer, state, error };
};

export const useHeaderLinks = (): readonly HeaderLink[] => useLayout().headerLinks ?? [];
