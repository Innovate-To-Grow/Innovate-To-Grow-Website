import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {MenuTree} from '@/features/layout/components/MainMenu/parts/MenuTree';

const items = [
  {type: 'external', title: 'About', url: '/about', children: [{type: 'external', title: 'Team', url: '/about/team'}]},
  {type: 'external', title: 'News', url: '/news'},
] as never;

describe('MenuTree keyboard', () => {
  afterEach(cleanup);
  const setup = () => {
    const onDesktopOpen = vi.fn();
    render(
      <MenuTree items={items} openItemIndex={null} onDesktopOpen={onDesktopOpen} onDesktopClose={vi.fn()} onDesktopToggle={vi.fn()} />,
    );
    return onDesktopOpen;
  };

  it('does not cancel Enter on a parent link so it can navigate', () => {
    setup();
    expect(fireEvent.keyDown(screen.getByRole('link', {name: 'About'}), {key: 'Enter'})).toBe(true);
  });

  it('ArrowDown still opens the dropdown and focuses the first child', () => {
    const open = setup();
    expect(fireEvent.keyDown(screen.getByRole('link', {name: 'About'}), {key: 'ArrowDown'})).toBe(false);
    expect(open).toHaveBeenCalledWith(0, true);
    expect(document.activeElement).toBe(screen.getByRole('link', {name: 'Team', hidden: true}));
  });
});
