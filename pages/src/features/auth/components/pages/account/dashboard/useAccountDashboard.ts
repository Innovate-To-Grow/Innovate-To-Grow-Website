import {useCallback, useEffect} from 'react';
import {useNavigate} from 'react-router';
import {useAuth} from '../../../AuthContext';
import {firstEmailAddress} from '@/features/auth/components/sections/internal/emailAddress';
import {useAccountDeletion} from '../security/useAccountDeletion';
import {useAccountTickets} from '../tickets/useAccountTickets';
import {usePasswordChange} from '../security/usePasswordChange';
import {useProfileEditor} from '../profile/useProfileEditor';

/**
 * The account page: redirects visitors who cannot use it, then composes one hook per section — the
 * profile card, password change, account deletion, and tickets.
 */
export const useAccountDashboard = () => {
  const {isAuthenticated, isInitializing, logout, user, requiresProfileCompletion} = useAuth();
  const navigate = useNavigate();
  const enabled = isAuthenticated && !requiresProfileCompletion;

  useEffect(() => {
    if (isInitializing) return;
    if (!isAuthenticated) {
      navigate('/login', {replace: true});
      return;
    }
    if (requiresProfileCompletion) navigate('/complete-profile', {replace: true});
  }, [isAuthenticated, isInitializing, navigate, requiresProfileCompletion]);

  const profileEditor = useProfileEditor(enabled);
  const {profile} = profileEditor;

  // Pass the primary email only when it is verified: the backend rejects any other address with a
  // 400. Without it (phone-only account, unverified primary) the backend picks the channel itself.
  const getPasswordEmail = useCallback(
    () => (profile?.email_verified ? firstEmailAddress(profile?.email) || undefined : undefined),
    [profile],
  );
  const password = usePasswordChange(getPasswordEmail);
  const deletion = useAccountDeletion(logout);
  const tickets = useAccountTickets(enabled);

  return {
    canRender: !isInitializing && isAuthenticated && !requiresProfileCompletion,
    displayEmail: firstEmailAddress(profile?.email, user?.email),
    logout,
    ...profileEditor,
    ...password,
    ...deletion,
    ...tickets,
  };
};
