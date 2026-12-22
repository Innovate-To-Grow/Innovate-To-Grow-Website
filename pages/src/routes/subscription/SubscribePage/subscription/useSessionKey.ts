import {useState} from 'react';
import {useAuth} from '@/features/auth';

/**
 * A key that changes when the signed-in member signs out or is replaced by another member, so a page
 * keyed on it starts over instead of keeping the previous member's data. Signing in from anonymous
 * and a session check that is still in flight do not change it.
 */
export function useSessionKey(): number {
  const {isAuthenticated, isInitializing, user} = useAuth();
  const identity = isAuthenticated ? (user?.member_uuid ?? null) : null;
  const [known, setKnown] = useState<string | null>(identity);
  const [key, setKey] = useState(0);

  if (!isInitializing && identity !== known) {
    setKnown(identity);
    // Anonymous to member is the page's own sign-in; only leaving or swapping a member restarts it.
    if (known !== null) setKey(key + 1);
  }
  return key;
}
