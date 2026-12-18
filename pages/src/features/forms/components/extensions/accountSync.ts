import {useEffect} from 'react';

/**
 * Dispatched on `window` after a form changed the member's account (a verified profile update, a contact verified,
 * added or removed). Every other form instance on the page re-reads its member context, so all of them show the
 * account as it is now; their answers are kept. `detail.source` is the instance that made the change.
 */
export const ACCOUNT_CHANGE_EVENT = 'i2g-dynamic-form-account-change';

export function notifyAccountChange(source: string): void {
  window.dispatchEvent(new CustomEvent(ACCOUNT_CHANGE_EVENT, {detail: {source}}));
}

/** Re-reads this instance's member context when another instance changed the account. */
export function useAccountChangeListener(instanceId: string, reload: () => unknown): void {
  useEffect(() => {
    const onChange = (event: Event) => {
      if ((event as CustomEvent<{source?: string}>).detail?.source !== instanceId) void reload();
    };
    window.addEventListener(ACCOUNT_CHANGE_EVENT, onChange);
    return () => window.removeEventListener(ACCOUNT_CHANGE_EVENT, onChange);
  }, [instanceId, reload]);
}
