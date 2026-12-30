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

  it('defers to the server order without a matching id', () => {
    const menus = [menu('alumni-footer', 'Alumni'), menu('default', 'Default')];
    expect(selectHeaderMenu(menus, 'missing')).toBe(menus[0]);
    expect(selectHeaderMenu(menus)).toBe(menus[0]);
  });

  it('returns null for no menus', () => {
    expect(selectHeaderMenu([])).toBeNull();
  });
});
