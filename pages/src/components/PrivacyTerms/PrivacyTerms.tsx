import {Link} from 'react-router';
import {usePrivacyLinks} from '@/hooks/usePrivacyLinks';

/** Shared by account and form contact checkboxes. Following a notice must leave the consent choice alone. */
export const PrivacyTerms = ({linkClassName}: {linkClassName?: string}) => {
  const {siteName, organizationName, privacyRoute, organizationPrivacyUrl} = usePrivacyLinks();
  const attrs = {className: linkClassName, target: '_blank', rel: 'noreferrer'};
  return (
    <span>
      {`By checking, I accept the ${siteName}`}{' '}
      <Link to={privacyRoute} {...attrs} onClick={event => event.stopPropagation()}>
        Privacy/Legal Notice
      </Link>{' '}
      {`and the ${organizationName}`}{' '}
      <a href={organizationPrivacyUrl} {...attrs} onClick={event => event.stopPropagation()}>
        Privacy Statement
      </a>
      .
    </span>
  );
};
