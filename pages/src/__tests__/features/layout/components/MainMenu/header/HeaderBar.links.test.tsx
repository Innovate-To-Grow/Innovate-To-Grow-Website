import {cleanup, render, screen, within} from '@testing-library/react';
import {createRef, type ReactNode} from 'react';
import {afterEach, describe, expect, it} from 'vitest';

import type {HeaderLink} from '@/features/layout/api';
import {HeaderBar} from '@/features/layout/components/MainMenu/header/HeaderBar';
import {
  DEFAULT_HEADER_LINKS,
  defaultLayoutContext,
  LayoutContext,
  type LayoutContextValue,
} from '@/features/layout/components/LayoutProvider/context';

afterEach(() => {
  cleanup();
});

const link = (label: string, url: string, open_in_new_tab = true): HeaderLink => ({
  id: `link-${label}`,
  label,
  url,
  open_in_new_tab,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
});

const renderBar = (value: Partial<LayoutContextValue>) => {
  const wrapper = ({children}: {children: ReactNode}) => (
    <LayoutContext.Provider value={{...defaultLayoutContext, ...value}}>{children}</LayoutContext.Provider>
  );
  render(
    <HeaderBar isMobileOpen={false} mobileMenuTriggerRef={createRef()} onToggleMobileMenu={() => {}} />,
    {wrapper},
  );
  return within(screen.getByRole('navigation', {name: 'UC Merced'})).queryAllByRole('link');
};

describe('HeaderBar university links', () => {
  it('shows the built-in links until the layout has loaded', () => {
    const links = renderBar({state: 'loading', headerLinks: null});
    expect(links.map((a) => [a.textContent, a.getAttribute('href')])).toEqual(
      DEFAULT_HEADER_LINKS.map((l) => [l.label, l.url]),
    );
  });

  it('renders the admin-edited links in order with their new-tab setting', () => {
    const links = renderBar({
      state: 'ready',
      headerLinks: [link('Visit', 'https://visit.example.edu/'), link('About', '/about', false)],
    });

    expect(links.map((a) => a.textContent)).toEqual(['Visit', 'About']);
    expect(links[0]).toHaveAttribute('target', '_blank');
    expect(links[0]).toHaveAttribute('rel', 'noopener noreferrer');
    expect(links[1]).toHaveAttribute('href', '/about');
    expect(links[1]).not.toHaveAttribute('target');
  });

  it('shows no links when the admin removed them all', () => {
    expect(renderBar({state: 'ready', headerLinks: []})).toHaveLength(0);
  });

  it('neutralises unsafe URLs', () => {
    const [anchor] = renderBar({state: 'ready', headerLinks: [link('Bad', 'javascript:alert(1)')]});
    expect(anchor).toHaveAttribute('href', '#');
  });
});
