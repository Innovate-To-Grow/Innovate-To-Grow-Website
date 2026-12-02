import {act, cleanup, renderHook, waitFor} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {useAccountDashboard} from '@/features/auth/components/pages/account/dashboard/useAccountDashboard';
import {baseProfile, wrapper} from '@/__tests__/features/auth/components/pages/account/dashboard/fixtures/useAccountDashboardFixtures';
import {authApi} from '@/features/auth/api/session/client';

const mocks = vi.hoisted(() => ({useAuth: vi.fn()}));

vi.mock('@/features/auth/components/AuthContext', () => ({
  useAuth: () => mocks.useAuth(),
}));

vi.mock('@/features/events/api', async () => {
  const actual = await vi.importActual<typeof import('@/features/events/api')>('@/features/events/api');
  return {...actual, fetchRegistrationEvents: async () => [], fetchMyTickets: async () => []};
});

const requestBody = async (email: string, emailVerified: boolean) => {
  vi.spyOn(authApi, 'get').mockImplementation(async (url: string) => {
    if (url === '/authn/profile/') return {data: baseProfile({email, email_verified: emailVerified})} as never;
    throw new Error(`unexpected GET ${url}`);
  });
  const post = vi.spyOn(authApi, 'post').mockResolvedValue({data: {message: 'sent', channel: 'sms'}} as never);
  const {result} = renderHook(() => useAccountDashboard(), {wrapper});
  await waitFor(() => expect(result.current.profileLoading).toBe(false));
  await act(async () => {
    await result.current.handlePasswordRequestCode();
  });
  return post.mock.calls[0][1] as {email?: string};
};

describe('Change Password email selection', () => {
  beforeEach(() => {
    mocks.useAuth.mockReturnValue({
      isAuthenticated: true,
      isInitializing: false,
      requiresProfileCompletion: false,
      user: {member_uuid: 'm-1', email: 'added@example.com', phone: '+12095550123'},
      logout: vi.fn(),
    });
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('omits an unverified primary email so the server picks the channel', async () => {
    expect((await requestBody('added@example.com', false)).email).toBeUndefined();
  });

  it('sends a verified primary email', async () => {
    expect((await requestBody('added@example.com', true)).email).toBe('added@example.com');
  });
});
