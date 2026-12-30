import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, describe, expect, it } from 'vitest';
import { PrivacyLegalNotice } from '@/features/auth/components/shared/PrivacyLegalNotice';
import { PrivacyTerms } from '@/components/PrivacyTerms/PrivacyTerms';
import { LayoutContext, useSiteShortName } from '@/hooks/useLayout';
import { testSite } from '@/__tests__/features/layout/components/fixtures/siteFixture';

const ShortName = () => <p>{useSiteShortName()}</p>;

describe('PrivacyLegalNotice', () => {
  afterEach(cleanup);

  it('uses the same site and policy links for sign-in and contact consent', () => {
    const site = {
      ...testSite, site_short_name: 'Lab', privacy_route: '/program/notice',
      organization_privacy_url: 'https://college.example.org/privacy',
    };
    render(
      <MemoryRouter>
        <LayoutContext.Provider value={{state: 'ready', site, menus: [], footer: null, error: null}}>
          <ShortName />
          <PrivacyLegalNotice />
          <PrivacyTerms />
        </LayoutContext.Provider>
      </MemoryRouter>,
    );
    expect(screen.getByText('Lab')).toBeVisible();
    expect(screen.getByText(/you acknowledge the Learning Lab/)).toBeVisible();
    expect(screen.getByText(/I accept the Learning Lab/)).toHaveTextContent('and the Example Institute');
    const links = screen.getAllByRole('link', {name: 'Privacy/Legal Notice'});
    expect(links).toHaveLength(2);
    for (const link of links) expect(link).toHaveAttribute('href', site.privacy_route);
    expect(screen.getByRole('link', {name: 'Privacy Statement'})).toHaveAttribute('href', site.organization_privacy_url);
  });

  it('uses the full name when the short name is cleared and rejects unsafe links', () => {
    const site = {...testSite, site_short_name: '', privacy_route: '//other.example', organization_privacy_url: 'javascript:0'};
    render(
      <MemoryRouter>
        <LayoutContext.Provider value={{state: 'ready', site, menus: [], footer: null, error: null}}>
          <ShortName />
          <PrivacyTerms />
        </LayoutContext.Provider>
      </MemoryRouter>,
    );
    expect(screen.getByText('Learning Lab')).toBeVisible();
    expect(screen.getByRole('link', {name: 'Privacy/Legal Notice'})).toHaveAttribute('href', '/privacy');
    expect(screen.getByRole('link', {name: 'Privacy Statement'})).toHaveAttribute('href', 'https://www.ucmerced.edu/privacy-statement');
  });

  it('links users to the Privacy/Legal Notice', () => {
    render(
      <MemoryRouter>
        <PrivacyLegalNotice action="creating an account" />
      </MemoryRouter>,
    );

    expect(screen.getByText(/By creating an account/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Privacy/Legal Notice' })).toHaveAttribute('href', '/privacy');
  });
});
