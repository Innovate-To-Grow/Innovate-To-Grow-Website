import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter, Route, Routes, useLocation} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {authApi} from '@/features/auth/api/session/client';
import {AuthProvider} from '@/features/auth/components/AuthContext';
import {CompleteProfilePage} from '@/features/auth/components/pages/completeProfile/CompleteProfilePage';
import {LoginPage} from '@/features/auth/components/pages/signin/LoginPage';

const RETURN_TO = '/event-registration?event=spring-showcase';
const user = {member_uuid: '11111111-2222-4333-8444-555555555555', email: 'new.member@example.com'};
const sessionPayload = {
  user: {...user, first_name: '', last_name: '', organization: '', phone: '', is_staff: false},
  requires_profile_completion: true,
  next_step: 'complete_profile',
};

const Where = () => {
  const location = useLocation();
  return <div data-testid="where">{location.pathname + location.search}</div>;
};

let resolveSession: (value: {data: unknown}) => void = () => undefined;

describe('CompleteProfilePage with the real AuthProvider', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    localStorage.setItem('i2g_auth_session', JSON.stringify({
      version: 1, generation: 'generation-1', access: `header.${btoa(JSON.stringify({exp: 4102444800}))}.sig`,
      refresh: 'refresh-token', user, requires_profile_completion: true,
    }));
    vi.spyOn(authApi, 'get').mockImplementation((url: string) => {
      if (url === '/authn/session/') {
        return new Promise((resolve) => {
          resolveSession = resolve as typeof resolveSession;
        }) as never;
      }
      return Promise.resolve({
        data: {...user, first_name: '', middle_name: '', last_name: '', organization: '', title: ''},
      }) as never;
    });
    vi.spyOn(authApi, 'patch').mockResolvedValue({
      data: {...user, first_name: 'Ada', middle_name: '', last_name: 'Lovelace', organization: 'Acme', title: ''},
    } as never);
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  const renderPage = () =>
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={[`/complete-profile?returnTo=${encodeURIComponent(RETURN_TO)}`]}>
          <Routes>
            <Route path="/complete-profile" element={<CompleteProfilePage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/account" element={<div>account-page</div>} />
            <Route path="/event-registration" element={<div>event-page</div>} />
          </Routes>
          <Where />
        </MemoryRouter>
      </AuthProvider>,
    );

  it('stays on the page, with returnTo, while the session check is pending', async () => {
    renderPage();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(screen.getByTestId('where').textContent).toBe(`/complete-profile?returnTo=${encodeURIComponent(RETURN_TO)}`);
    await act(async () => {
      resolveSession({data: sessionPayload});
    });
    expect(await screen.findByLabelText('First Name')).toBeTruthy();
  });

  it('lands on returnTo after saving, not /account', async () => {
    renderPage();
    await act(async () => {
      resolveSession({data: sessionPayload});
    });
    fireEvent.change(await screen.findByLabelText('First Name'), {target: {value: 'Ada'}});
    fireEvent.change(screen.getByLabelText('Last Name'), {target: {value: 'Lovelace'}});
    fireEvent.change(screen.getByPlaceholderText('Company or organization name'), {target: {value: 'Acme'}});
    await act(async () => {
      fireEvent.submit(screen.getByRole('button', {name: 'Continue to Account'}).closest('form')!);
    });
    await waitFor(() => expect(screen.getByText('event-page')).toBeTruthy());
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(screen.getByTestId('where').textContent).toBe(RETURN_TO);
  });
});
