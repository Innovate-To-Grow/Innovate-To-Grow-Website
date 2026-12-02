import { createContext, useContext } from 'react';
import type { FooterContentResponse, Menu } from '@/features/layout/api';

export type LayoutLoadState = 'loading' | 'ready' | 'error';

export interface LayoutContextValue {
  state: LayoutLoadState;
  menus: Menu[];
  footer: FooterContentResponse | null;
  error: string | null;
}

export const defaultLayoutContext: LayoutContextValue = {
  state: 'loading',
  menus: [],
  footer: null,
  error: null,
};

export const LayoutContext = createContext<LayoutContextValue>(defaultLayoutContext);

export const useLayout = () => useContext(LayoutContext);

const HEADER_MENU_NAMES = ['main-nav', 'main_nav', 'main', 'default'];
const NON_HEADER_NAME = /footer|sidebar|side-nav|side_nav/i;

/**
 * Pick the header menu. The API returns every active menu ordered by display name, so
 * position alone must not decide: documented names first (production's is "Default"),
 * then the first menu (by name, so the choice is stable) that is not obviously a
 * footer/sidebar menu, then the first menu.
 */
export const selectHeaderMenu = (menus: Menu[]): Menu | null => {
  for (const name of HEADER_MENU_NAMES) {
    const named = menus.find(m => m.name.toLowerCase() === name);
    if (named) return named;
  }
  const sorted = [...menus].sort((a, b) => a.name.localeCompare(b.name));
  return sorted.find(m => !NON_HEADER_NAME.test(m.name)) ?? sorted[0] ?? null;
};

export const useMenu = (): { menu: Menu | null; state: LayoutLoadState; error: string | null } => {
  const { menus, state, error } = useLayout();

  const menu = selectHeaderMenu(menus);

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
