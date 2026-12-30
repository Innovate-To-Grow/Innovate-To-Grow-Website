import type {FooterContentResponse, HeaderLink, Menu} from '@/features/layout/api';
import {useLayout, type LayoutLoadState} from '@/hooks/useLayout';

export {defaultLayoutContext, LayoutContext, useLayout, useSiteName} from '@/hooks/useLayout';
export type {LayoutContextValue, LayoutLoadState} from '@/hooks/useLayout';

// The server chooses an active menu. Old layout payloads still have the ordered list.
export const selectHeaderMenu = (menus: Menu[], id?: string | null): Menu | null =>
  menus.find(menu => menu.id === id) ?? menus[0] ?? null;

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
