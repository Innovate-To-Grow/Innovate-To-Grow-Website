import {cleanup, render, screen, within} from '@testing-library/react';
import {createRef, type ReactNode} from 'react';
import {afterEach, describe, expect, it} from 'vitest';

import {testSite} from '../../fixtures/siteFixture';
import type {HeaderLink} from '@/features/layout/api';
import {HeaderBar} from '@/features/layout/components/MainMenu/header/HeaderBar';
import {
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
    <LayoutContext.Provider value={{...defaultLayoutContext, site: testSite, ...value}}>{children}</LayoutContext.Provider>
  );
  render(
    <HeaderBar isMobileOpen={false} mobileMenuTriggerRef={createRef()} onToggleMobileMenu={() => {}} />,
    {wrapper},
  );
  const nav = screen.queryByRole('navigation', {name: 'Example Institute'});
  return nav ? within(nav).queryAllByRole('link') : [];
};

describe('HeaderBar university links', () => {
  it.each(['loading', 'error'] as const)('does not resurrect removed links during %s', (state) => {
    expect(renderBar({state, headerLinks: null})).toHaveLength(0);
    expect(screen.queryByRole('navigation')).toBeNull();
  });

  it('uses the configured organization, home label and logo assets', () => {
    renderBar({state: 'ready'});
    const organization = screen.getByRole('link', {name: 'Example Institute'});
    expect(organization).toHaveAttribute('href', testSite.organization_url);
    expect(organization).toHaveAttribute('aria-label', testSite.organization_name);
    expect(organization.querySelector('img')).toHaveAttribute('alt', '');
    expect(organization.querySelector('img')).toHaveAttribute('src', testSite.organization_logo_url);
    const home = screen.getByRole('link', {name: 'Learning Lab home'});
    expect(home.querySelector('img')).toHaveAttribute('src', testSite.site_logo_url);
    expect(home.querySelector('img')).not.toHaveAttribute('srcset');
    expect(home.querySelector('source')).toHaveAttribute('srcset', testSite.compact_logo_url);
    expect(home.querySelector('source')).not.toHaveAttribute('type');
  });

  it('leaves the wordmark unlinked when the URL is blank or unsafe', () => {
    renderBar({state: 'ready', site: {...testSite, organization_url: 'javascript:void(0)'}});
    expect(screen.queryByRole('link', {name: 'Example Institute'})).toBeNull();
    expect(screen.getByRole('img', {name: 'Example Institute'})).toBeVisible();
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
