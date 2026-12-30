import type {RefObject} from 'react';
import {ResponsiveBrandImage} from '@/components/ResponsiveBrandImage/ResponsiveBrandImage';
import {safeHref} from '@/lib/security';
import {useHeaderLinks, useLayout, useSiteName} from '../../LayoutProvider/context';
import {PHONE_MAX_WIDTH, headerLinkAttrs} from '../parts/shared';

interface HeaderBarProps {
  isMobileOpen: boolean;
  mobileMenuTriggerRef: RefObject<HTMLButtonElement | null>;
  onToggleMobileMenu: () => void;
}

export const HeaderBar = ({isMobileOpen, mobileMenuTriggerRef, onToggleMobileMenu}: HeaderBarProps) => {
  const headerLinks = useHeaderLinks();
  const {site} = useLayout();
  const name = useSiteName();
  const organization = site?.organization_name?.trim() || 'Organization';
  const organizationUrl = safeHref(site?.organization_url);
  const wordmark = (
    <ResponsiveBrandImage
      brand="ucm"
      imageUrl={site?.organization_logo_url}
      alt={organizationUrl === '#' ? organization : ''}
      sizes={`(max-width: ${PHONE_MAX_WIDTH}px) 97px, 138px`}
    />
  );

  return (
    <div className="site-header-bar">
      <div className="site-header-container site-header-bar-inner">
        {organizationUrl !== '#' ? (
          <a
            className="ucm-wordmark"
            href={organizationUrl}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={organization}
          >
            {wordmark}
          </a>
        ) : (
          <span className="ucm-wordmark">{wordmark}</span>
        )}

        <a className="site-header-logo" href="/" aria-label={`${name} home`}>
          <ResponsiveBrandImage
            brand="fullname"
            imageUrl={site?.site_logo_url}
            alt=""
            className="site-header-logo-image"
            sizes="156px"
            artDirection={{
              media: `(max-width: ${PHONE_MAX_WIDTH}px)`,
              brand: 'i2g',
              imageUrl: site?.compact_logo_url || site?.site_logo_url,
              sizes: '40px',
            }}
          />
        </a>

        {headerLinks.length > 0 && (
          <nav className="site-header-links" aria-label={organization}>
            {headerLinks.map((link) => (
              <a key={link.id} {...headerLinkAttrs(link)}>{link.label}</a>
            ))}
          </nav>
        )}

        <button
          ref={mobileMenuTriggerRef}
          type="button"
          className={`site-header-mobile-toggle${isMobileOpen ? ' is-active' : ''}`}
          aria-label="Toggle menu"
          aria-controls="mobile-menu"
          aria-expanded={isMobileOpen}
          onClick={onToggleMobileMenu}
        >
          <span className="site-header-mobile-toggle-bar" />
          <span className="site-header-mobile-toggle-bar" />
          <span className="site-header-mobile-toggle-bar" />
        </button>
      </div>
    </div>
  );
};
