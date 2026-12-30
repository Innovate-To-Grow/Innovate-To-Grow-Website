import {safeHref} from '@/lib/security';
import {useLayout, useSiteName} from './useLayout';

/** Keep both notices available when the layout is loading or a selected page is offline. */
export const usePrivacyLinks = () => {
  const {site} = useLayout();
  const siteName = useSiteName();
  const page = safeHref(site?.privacy_route);
  const statement = safeHref(site?.organization_privacy_url);
  return {
    siteName,
    organizationName: site?.organization_name?.trim() || 'UC Merced',
    privacyRoute: page.startsWith('/') ? page : '/privacy',
    organizationPrivacyUrl: /^https:\/\//i.test(statement) ? statement : 'https://www.ucmerced.edu/privacy-statement',
  };
};
