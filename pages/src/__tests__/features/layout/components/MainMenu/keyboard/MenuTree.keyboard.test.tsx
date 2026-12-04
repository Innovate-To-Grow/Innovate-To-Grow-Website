import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import type {MenuItem} from '@/features/layout/api';
import {MenuTree} from '@/features/layout/components/MainMenu/parts/MenuTree';

const leaf = (title: string, url: string, extra: Partial<MenuItem> = {}): MenuItem => ({
  title,
  url,
  type: 'app',
  open_in_new_tab: false,
  children: [],
  ...extra,
});

const items: MenuItem[] = [
  {
    ...leaf('Programs', '/programs', {icon: 'book'}),
    children: [
      {...leaf('Tracks', '/tracks'), children: [leaf('Software', '/tracks/software', {icon: 'code'})]},
      leaf('Partners', 'https://partners.example.com', {type: 'external', open_in_new_tab: true}),
    ],
  },
  leaf('News', '/news'),
];

const renderTree = (openItemIndex: number | null = null) => {
  const handlers = {onDesktopOpen: vi.fn(), onDesktopClose: vi.fn(), onDesktopToggle: vi.fn()};
  const view = render(<MenuTree items={items} openItemIndex={openItemIndex} {...handlers} />);
  return {...handlers, ...view};
};

afterEach(() => {
  cleanup();
});

describe('MenuTree keyboard and pointer behavior', () => {
  // Enter on a parent link is deliberately not pinned here: whether it navigates or opens the submenu is
  // being changed for keyboard access (audit finding s22-03), with its own regression test.
  it.each([' ', 'ArrowDown'])('opens a submenu with %j and focuses its first link', (key) => {
    const {onDesktopOpen} = renderTree();

    const parent = screen.getByRole('link', {name: 'Programs'});
    const event = fireEvent.keyDown(parent, {key});

    expect(event).toBe(false); // default prevented: no page scroll, the submenu takes the key
    expect(onDesktopOpen).toHaveBeenCalledWith(0, true);
    expect(screen.getByRole('link', {name: 'Tracks'})).toHaveFocus();
  });

  it('closes the submenu and drops focus on Escape', () => {
    const {onDesktopClose} = renderTree(0);
    const parent = screen.getByRole('link', {name: 'Programs'});
    parent.focus();
    onDesktopClose.mockClear();
    const focusedAtClose: Array<Element | null> = [];
    onDesktopClose.mockImplementation(() => focusedAtClose.push(document.activeElement));

    const event = fireEvent.keyDown(parent, {key: 'Escape'});

    expect(event).toBe(false);
    // Escape closes the menu while the link still has focus; the blur that follows closes it again (harmless).
    expect(focusedAtClose[0]).toBe(parent);
    expect(parent).not.toHaveFocus();
  });

  it('ignores other keys on a parent item', () => {
    const {onDesktopOpen, onDesktopClose} = renderTree();

    const event = fireEvent.keyDown(screen.getByRole('link', {name: 'Programs'}), {key: 'Tab'});

    expect(event).toBe(true);
    expect(onDesktopOpen).not.toHaveBeenCalled();
    expect(onDesktopClose).not.toHaveBeenCalled();
  });

  it('leaves keys on a leaf item to the browser', () => {
    const {onDesktopOpen, onDesktopClose} = renderTree();
    const news = screen.getByRole('link', {name: 'News'});

    expect(fireEvent.keyDown(news, {key: 'Enter'})).toBe(true);
    expect(fireEvent.keyDown(news, {key: 'Escape'})).toBe(true);
    expect(onDesktopOpen).not.toHaveBeenCalled();
    expect(onDesktopClose).not.toHaveBeenCalled();
  });

  it('toggles a parent on click but not a leaf', () => {
    const {onDesktopToggle} = renderTree();

    fireEvent.click(screen.getByRole('link', {name: 'Programs'}));
    fireEvent.click(screen.getByRole('link', {name: 'News'}));

    expect(onDesktopToggle).toHaveBeenCalledTimes(1);
    expect(onDesktopToggle).toHaveBeenCalledWith(0, true);
  });

  it('opens on hover and closes on leave, reporting whether the item has children', () => {
    const {onDesktopOpen, onDesktopClose, container} = renderTree();
    const [programs, news] = Array.from(container.querySelectorAll('.menu-bar-item'));

    fireEvent.mouseEnter(programs);
    fireEvent.mouseEnter(news);
    fireEvent.mouseLeave(news);

    expect(onDesktopOpen.mock.calls).toEqual([
      [0, true],
      [1, false],
    ]);
    expect(onDesktopClose).toHaveBeenCalledTimes(1);
  });

  it('keeps the submenu open while focus moves inside the same item', () => {
    const {onDesktopClose} = renderTree(0);

    fireEvent.blur(screen.getByRole('link', {name: 'Programs'}), {
      relatedTarget: screen.getByRole('link', {name: 'Tracks'}),
    });

    expect(onDesktopClose).not.toHaveBeenCalled();
  });

  it('closes when focus leaves the page entirely', () => {
    const {onDesktopClose} = renderTree(0);

    fireEvent.blur(screen.getByRole('link', {name: 'Programs'}), {relatedTarget: null});

    expect(onDesktopClose).toHaveBeenCalledTimes(1);
  });

  it('renders nested dropdowns with their arrows, icons and new-tab targets', () => {
    const {container} = renderTree(0);

    const parent = screen.getByRole('link', {name: 'Programs'});
    expect(parent).toHaveAttribute('aria-haspopup', 'menu');
    expect(parent).toHaveAttribute('aria-expanded', 'true');
    expect(parent.querySelector('.menu-icon')).not.toBeNull();
    expect(screen.getByRole('link', {name: 'News'})).not.toHaveAttribute('aria-haspopup');
    expect(container.querySelector('.menu-dropdown')).toHaveClass('is-open');

    const tracksItem = screen.getByRole('link', {name: 'Tracks'}).closest('li');
    expect(tracksItem).toHaveClass('has-children');
    expect(tracksItem?.querySelector('.menu-dropdown-arrow')).not.toBeNull();
    expect(container.querySelector('.menu-dropdown-list.nested')).toContainElement(
      screen.getByRole('link', {name: 'Software'}),
    );
    expect(screen.getByRole('link', {name: 'Software'}).querySelector('.menu-icon')).not.toBeNull();
    expect(screen.getByRole('link', {name: 'Partners'})).toHaveAttribute('target', '_blank');
    expect(screen.getByRole('link', {name: 'Tracks'})).not.toHaveAttribute('aria-current');
  });
});
