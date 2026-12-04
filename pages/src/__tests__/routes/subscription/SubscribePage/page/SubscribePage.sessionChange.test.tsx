import {cleanup, render, screen} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {SubscribePage} from '@/routes/subscription/SubscribePage/page/SubscribePage';
import {profileData} from '@/__tests__/routes/subscription/SubscribePage/fixtures/subscribePageFixtures';

const mockUseAuth = vi.fn();
const mockGetProfile = vi.fn();

vi.mock('@/features/auth', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/auth')>();
  return {
    ...actual,
    useAuth: () => mockUseAuth(),
    getProfile: (...args: unknown[]) => mockGetProfile(...args),
    getContactEmails: async () => [],
    getContactPhones: async () => [],
    getStoredSession: () => ({generation: 'g', refresh: 'r'}),
    isCurrentSession: () => true,
  };
});

const baseAuth = {isLoading: false, isInitializing: false, error: null, clearError: vi.fn()};
const memberA = {...profileData, member_uuid: 'uuid-a', email: 'member-a@example.com'};
const memberB = {...profileData, member_uuid: 'uuid-b', email: 'member-b@example.org'};

const page = () => (
  <MemoryRouter initialEntries={['/subscribe']}>
    <SubscribePage />
  </MemoryRouter>
);

describe('SubscribePage when the session changes', () => {
  afterEach(() => cleanup());
  beforeEach(() => {
    mockUseAuth.mockReset();
    mockGetProfile.mockReset().mockResolvedValue(memberA);
    mockUseAuth.mockReturnValue({...baseAuth, user: {member_uuid: 'uuid-a'}, isAuthenticated: true});
  });

  it('returns to the email step and drops the member data after sign-out', async () => {
    const view = render(page());
    await screen.findByText('member-a@example.com');
    mockUseAuth.mockReturnValue({...baseAuth, user: null, isAuthenticated: false});
    view.rerender(page());
    expect(await screen.findByLabelText('Email or Phone')).toBeTruthy();
    expect(screen.queryByText('member-a@example.com')).toBeNull();
  });

  it('reloads for the new member after an account switch', async () => {
    const view = render(page());
    await screen.findByText('member-a@example.com');
    mockGetProfile.mockResolvedValue(memberB);
    mockUseAuth.mockReturnValue({...baseAuth, user: {member_uuid: 'uuid-b'}, isAuthenticated: true});
    view.rerender(page());
    expect(await screen.findByText('member-b@example.org')).toBeTruthy();
    expect(screen.queryByText('member-a@example.com')).toBeNull();
  });

  it('keeps the page while a session check is in flight', async () => {
    const view = render(page());
    await screen.findByText('member-a@example.com');
    mockUseAuth.mockReturnValue({...baseAuth, isInitializing: true, user: {member_uuid: 'uuid-a'}, isAuthenticated: false});
    view.rerender(page());
    expect(screen.queryByText('member-a@example.com')).not.toBeNull();
    expect(mockGetProfile).toHaveBeenCalledTimes(1);
  });
});
