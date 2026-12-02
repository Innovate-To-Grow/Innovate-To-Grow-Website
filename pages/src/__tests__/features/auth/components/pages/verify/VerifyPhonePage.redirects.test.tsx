import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter, Route, Routes} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {VerifyPhonePage} from '@/features/auth/components/pages/verify/VerifyPhonePage';

const mockUseAuth = vi.fn();
const mockNavigate = vi.fn();

vi.mock('@/features/auth/components/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}));

vi.mock('react-router', async () => {
  const actual = await vi.importActual<typeof import('react-router')>('react-router');
  return {...actual, useNavigate: () => mockNavigate};
});

const authValue = (overrides: Record<string, unknown> = {}) => ({
  isAuthenticated: false,
  requiresProfileCompletion: false,
  error: null,
  isLoading: false,
  verifyPhoneAuthCode: vi.fn(),
  requestPhoneAuthCode: vi.fn(),
  clearError: vi.fn(),
  ...overrides,
});

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/verify-phone" element={<VerifyPhonePage />} />
        <Route path="/login" element={<h1>Sign in</h1>} />
        <Route path="/account" element={<h1>Account</h1>} />
        <Route path="/complete-profile" element={<h1>Complete profile</h1>} />
        <Route path="/past-projects" element={<h1>Past projects</h1>} />
      </Routes>
    </MemoryRouter>,
  );

describe('VerifyPhonePage redirects', () => {
  beforeEach(() => {
    mockUseAuth.mockReset();
    mockNavigate.mockReset();
  });

  afterEach(cleanup);

  it('sends a visit without a phone number back to sign in', () => {
    mockUseAuth.mockReturnValue(authValue());
    renderAt('/verify-phone');

    expect(screen.getByRole('heading', {name: 'Sign in'})).toBeInTheDocument();
  });

  it.each([
    [{}, '/verify-phone?phone=2025550123', 'Account'],
    [{requiresProfileCompletion: true}, '/verify-phone?phone=2025550123', 'Complete profile'],
    [{requiresProfileCompletion: true}, '/verify-phone?phone=2025550123&returnTo=%2Fpast-projects', 'Past projects'],
    [{}, '/verify-phone?phone=2025550123&returnTo=%2F%2Fevil.example.com', 'Account'],
    [{}, '/verify-phone?phone=2025550123&returnTo=https%3A%2F%2Fevil.example.com', 'Account'],
  ])('sends a signed-in member (%o) from %s to %s', (overrides, path, heading) => {
    mockUseAuth.mockReturnValue(authValue({isAuthenticated: true, ...overrides}));
    renderAt(path);

    expect(screen.getByRole('heading', {name: heading})).toBeInTheDocument();
  });

  it('ignores an off-site returnTo after a successful verification', async () => {
    const value = authValue();
    value.verifyPhoneAuthCode.mockResolvedValue({next_step: 'account', requires_profile_completion: false});
    mockUseAuth.mockReturnValue(value);
    renderAt('/verify-phone?phone=2025550123&returnTo=%2F%5Cevil.example.com');

    fireEvent.change(screen.getByRole('textbox', {name: '6-digit verification code'}), {target: {value: '654321'}});
    fireEvent.click(screen.getByRole('button', {name: 'Verify'}));

    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('/account', {replace: true}));
  });

  it('shows no message when resending fails', async () => {
    const value = authValue();
    value.requestPhoneAuthCode.mockRejectedValue(new Error('rate limited'));
    mockUseAuth.mockReturnValue(value);
    renderAt('/verify-phone?phone=2025550123');

    fireEvent.click(screen.getAllByRole('button', {name: 'Resend code'}).at(-1)!);

    await waitFor(() => expect(value.requestPhoneAuthCode).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('clears the error as the code is typed and goes back to sign in', () => {
    const value = authValue({error: 'Invalid code.'});
    mockUseAuth.mockReturnValue(value);
    renderAt('/verify-phone?phone=2025550123');
    expect(value.clearError).toHaveBeenCalledTimes(1); // on mount

    fireEvent.change(screen.getByRole('textbox', {name: '6-digit verification code'}), {target: {value: '1'}});
    expect(value.clearError).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole('button', {name: /back/i}));
    expect(mockNavigate).toHaveBeenCalledWith('/login');
  });
});
