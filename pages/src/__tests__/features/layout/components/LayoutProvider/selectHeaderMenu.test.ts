import {describe, expect, it} from 'vitest';
import type {Menu} from '@/features/layout/api';
import {selectHeaderMenu} from '@/features/layout/components/LayoutProvider/context';

const menu = (name: string, display_name: string): Menu =>
  ({id: name, name, display_name, description: '', items: [], created_at: '', updated_at: ''}) as Menu;

describe('selectHeaderMenu', () => {
  it('accepts any menu name and keeps its choice across renames and reordering', () => {
    const chosen = menu('2027-season', 'Events');
    const menus = [menu('main-nav', 'Home'), chosen];
    expect(selectHeaderMenu(menus, chosen.id)).toBe(chosen);
    chosen.name = 'sidebar-special';
    expect(selectHeaderMenu([...menus].reverse(), chosen.id)).toBe(chosen);
  });

  it('defers to server order for an explicitly empty or inactive selection', () => {
    const menus = [menu('alumni-footer', 'Alumni'), menu('default', 'Default')];
    expect(selectHeaderMenu(menus, 'missing')).toBe(menus[0]);
    expect(selectHeaderMenu(menus, null)).toBe(menus[0]);
  });

  it('uses the pre-migration naming rules only when the old response omits the selection', () => {
    const menus = [menu('alumni-footer', 'Alumni'), menu('default', 'Default'), menu('Main-Nav', 'Main')];
    expect(selectHeaderMenu(menus)).toBe(menus[2]);
    expect(selectHeaderMenu(menus, menus[0].id)).toBe(menus[0]);
    const other = [menu('college-sidebar', 'A'), menu('z-nav', 'B'), menu('program', 'C')];
    expect(selectHeaderMenu(other)).toBe(other[2]);
    expect(other.map(entry => entry.name)).toEqual(['college-sidebar', 'z-nav', 'program']);
    expect(selectHeaderMenu([menus[0]])).toBe(menus[0]);
  });

  it('returns null for no menus', () => {
    expect(selectHeaderMenu([])).toBeNull();
  });
});
