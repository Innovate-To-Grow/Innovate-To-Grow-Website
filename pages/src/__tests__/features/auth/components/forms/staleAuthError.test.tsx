import {cleanup, render} from '@testing-library/react';
import {MemoryRouter} from 'react-router';
import {afterEach, describe, expect, it, vi} from 'vitest';

import {LoginForm} from '@/features/auth/components/forms/LoginForm';
import {ForgotPasswordPage} from '@/features/auth/components/pages/signin/ForgotPasswordPage';

const mocks = vi.hoisted(() => ({useAuth: vi.fn()}));
vi.mock('@/features/auth/components/AuthContext', () => ({useAuth: () => mocks.useAuth()}));

afterEach(cleanup);

describe('stale auth error on sign-in pages', () => {
  it.each([
    ['LoginForm', <LoginForm key="l" />],
    ['ForgotPasswordPage', <ForgotPasswordPage key="f" />],
  ])('%s clears the previous step error on mount', (_name, element) => {
    const clearError = vi.fn();
    mocks.useAuth.mockReturnValue({
      isAuthenticated: false, requiresProfileCompletion: false, isLoading: false,
      error: 'Invalid code', clearError, requestPasswordReset: vi.fn(),
    });
    render(<MemoryRouter>{element}</MemoryRouter>);
    expect(clearError).toHaveBeenCalled();
  });
});
