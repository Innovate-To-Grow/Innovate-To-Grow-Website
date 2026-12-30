import { Link } from 'react-router';
import { usePrivacyLinks } from '@/hooks/usePrivacyLinks';

interface PrivacyLegalNoticeProps {
  action?: string;
}

export const PrivacyLegalNotice = ({ action = 'continuing' }: PrivacyLegalNoticeProps) => {
  const {siteName, privacyRoute} = usePrivacyLinks();
  return (
    <p className="auth-help-text auth-legal-notice">
      By {action}{`, you acknowledge the ${siteName}`}{' '}
      <Link to={privacyRoute} className="auth-legal-notice-link">
        Privacy/Legal Notice
      </Link>
      , including how account contact details may be used for email and SMS communications.
    </p>
  );
};
