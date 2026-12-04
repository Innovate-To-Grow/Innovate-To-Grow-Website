import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter, Route, Routes} from 'react-router';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {ForgotPasswordPage} from '@/features/auth/components/pages/signin/ForgotPasswordPage';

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
  requestPasswordReset: vi.fn().mockResolvedValue({message: 'Code sent.'}),
  error: null,
  isLoading: false,
  clearError: vi.fn(),
  ...overrides,
});

const renderAt = () =>
  render(
    <MemoryRouter initialEntries={['/forgot-password']}>
      <Routes>
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/account" element={<h1>Account</h1>} />
        <Route path="/complete-profile" element={<h1>Complete profile</h1>} />
      </Routes>
    </MemoryRouter>,
  );

describe('ForgotPasswordPage states', () => {
  beforeEach(() => {
    mockUseAuth.mockReset();
    mockNavigate.mockReset();
  });

  afterEach(cleanup);

  it('sends a signed-in member to the account page', () => {
    mockUseAuth.mockReturnValue(authValue({isAuthenticated: true}));
    renderAt();

    expect(screen.getByRole('heading', {name: 'Account'})).toBeInTheDocument();
    expect(screen.queryByLabelText('Email or Phone')).not.toBeInTheDocument();
  });

  it('sends a signed-in member with an incomplete profile to finish it first', () => {
    mockUseAuth.mockReturnValue(authValue({isAuthenticated: true, requiresProfileCompletion: true}));
    renderAt();

    expect(screen.getByRole('heading', {name: 'Complete profile'})).toBeInTheDocument();
  });

  it('keeps Send disabled until something is typed', () => {
    mockUseAuth.mockReturnValue(authValue());
    renderAt();

    expect(screen.getByRole('button', {name: 'Send Reset Code'})).toBeDisabled();
  });

  it('normalizes the email in the verify-step URL', async () => {
    const value = authValue();
    mockUseAuth.mockReturnValue(value);
    renderAt();

    fireEvent.change(screen.getByLabelText('Email or Phone'), {target: {value: '  Ada+Reset@Example.COM '}});
    fireEvent.click(screen.getByRole('button', {name: 'Send Reset Code'}));

    await waitFor(() =>
      expect(mockNavigate).toHaveBeenCalledWith('/verify-email?flow=reset&email=ada%2Breset%40example.com', {
        replace: true,
      }),
    );
    expect(value.requestPasswordReset).toHaveBeenCalledWith('  Ada+Reset@Example.COM ');
  });

  it('stays on the page without navigating when the request fails', async () => {
    const value = authValue({requestPasswordReset: vi.fn().mockRejectedValue(new Error('rate limited'))});
    mockUseAuth.mockReturnValue(value);
    renderAt();

    fireEvent.change(screen.getByLabelText('Email or Phone'), {target: {value: 'ada@example.com'}});
    fireEvent.click(screen.getByRole('button', {name: 'Send Reset Code'}));

    await waitFor(() => expect(value.requestPasswordReset).toHaveBeenCalledTimes(1));
    expect(mockNavigate).not.toHaveBeenCalled();
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('shows the context error and clears it when the member types again', () => {
    const value = authValue({error: 'Too many requests. Please wait.'});
    mockUseAuth.mockReturnValue(value);
    renderAt();

    expect(screen.getByRole('alert')).toHaveTextContent('Too many requests. Please wait.');
    // Once on mount (an error left by the step the visitor came from is not about this page, s21-04), again on typing.
    expect(value.clearError).toHaveBeenCalledTimes(1);
    fireEvent.change(screen.getByLabelText('Email or Phone'), {target: {value: 'a'}});
    expect(value.clearError).toHaveBeenCalledTimes(2);
  });

  it('shows the sending state and blocks a second submit', () => {
    mockUseAuth.mockReturnValue(authValue({isLoading: true}));
    renderAt();

    fireEvent.change(screen.getByLabelText('Email or Phone'), {target: {value: 'ada@example.com'}});
    const button = screen.getByRole('button', {name: /Sending code/});
    expect(button).toBeDisabled();
  });
});
