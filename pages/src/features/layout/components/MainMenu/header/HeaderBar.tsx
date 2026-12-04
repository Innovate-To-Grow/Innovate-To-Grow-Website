import type {RefObject} from 'react';
import {ResponsiveBrandImage} from '@/components/ResponsiveBrandImage/ResponsiveBrandImage';
import {useHeaderLinks} from '../../LayoutProvider/context';
import {PHONE_MAX_WIDTH, headerLinkAttrs} from '../parts/shared';

interface HeaderBarProps {
  isMobileOpen: boolean;
  mobileMenuTriggerRef: RefObject<HTMLButtonElement | null>;
  onToggleMobileMenu: () => void;
}

/**
 * The top bar: UC Merced wordmark, the I2G logo, university links and the phone menu toggle.
 * On phones (phone-header.css) it is just the round logo and the menu toggle.
 */
export const HeaderBar = ({isMobileOpen, mobileMenuTriggerRef, onToggleMobileMenu}: HeaderBarProps) => {
  const headerLinks = useHeaderLinks();
  return (
  <div className="site-header-bar">
    <div className="site-header-container site-header-bar-inner">
      <a
        className="ucm-wordmark"
        href="https://www.ucmerced.edu"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="UC Merced"
      >
        <ResponsiveBrandImage brand="ucm" alt="" sizes={`(max-width: ${PHONE_MAX_WIDTH}px) 97px, 138px`} />
      </a>

      <a className="site-header-logo" href="/" aria-label="Innovate To Grow home">
        <ResponsiveBrandImage
          brand="fullname"
          alt=""
          className="site-header-logo-image"
          sizes="156px"
          artDirection={{media: `(max-width: ${PHONE_MAX_WIDTH}px)`, brand: 'i2g', sizes: '40px'}}
        />
      </a>

      <nav className="site-header-links" aria-label="UC Merced">
        {headerLinks.map((link) => (
          <a key={link.id} {...headerLinkAttrs(link)}>
            {link.label}
          </a>
        ))}
      </nav>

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
