import {describe, expect, it} from 'vitest';
import type {Menu} from '@/features/layout/api';
import {selectHeaderMenu} from '@/features/layout/components/LayoutProvider/context';

const menu = (name: string, display_name: string): Menu =>
  ({id: name, name, display_name, description: '', items: [], created_at: '', updated_at: ''}) as Menu;

describe('selectHeaderMenu', () => {
  it('does not pick a footer menu just because it sorts first', () => {
    const menus = [menu('alumni-footer', 'Alumni Footer'), menu('default', 'Default')];
    expect(selectHeaderMenu(menus)?.name).toBe('default');
  });

  it('prefers main-nav over default', () => {
    const menus = [menu('default', 'Default'), menu('main-nav', 'Main')];
    expect(selectHeaderMenu(menus)?.name).toBe('main-nav');
  });

  it('skips footer/sidebar names in the fallback and is order independent', () => {
    const a = [menu('footer-links', 'A'), menu('site', 'B'), menu('other', 'C')];
    expect(selectHeaderMenu(a)?.name).toBe('other');
    expect(selectHeaderMenu([...a].reverse())?.name).toBe('other');
  });

  it('returns null for no menus', () => {
    expect(selectHeaderMenu([])).toBeNull();
  });
});
