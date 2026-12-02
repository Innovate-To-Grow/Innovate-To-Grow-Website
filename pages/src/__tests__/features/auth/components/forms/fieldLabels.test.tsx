import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import {PasswordSection} from '@/features/auth/components/pages/account/security/PasswordSection';
import {CompleteProfileForm} from '@/features/auth/components/pages/completeProfile/CompleteProfileForm';
import {VerifyCodeForm} from '@/features/auth/components/pages/verify/VerifyEmailForms';

afterEach(cleanup);

const noop = vi.fn();

describe('visible labels name their controls', () => {
  it('password change code', () => {
    render(
      <PasswordSection
        passwordCodeRequested passwordCode="" passwordVerificationToken={null} newPassword="" confirmPassword=""
        passwordLoading={false} passwordMessage={null} passwordError={null} onPasswordRequestCode={noop}
        onPasswordVerifyCode={noop} onPasswordConfirm={noop} onPasswordCodeChange={noop} onNewPasswordChange={noop}
        onConfirmPasswordChange={noop}
      />,
    );
    expect(screen.getByRole('textbox', {name: '6-digit verification code'}).id).toBe('account-password-code');
  });

  it('verify email code', () => {
    render(
      <VerifyCodeForm
        flow="auth" code="" isLoading={false} localMessage={null} buttonLabel="Continue" onCodeChange={noop}
        onVerifySubmit={noop} onResend={noop} onBack={noop}
      />,
    );
    expect(screen.getByRole('textbox', {name: '6-digit verification code'}).id).toBe('verify-email-code');
  });

  it('complete-profile organization', () => {
    render(
      <CompleteProfileForm
        firstName="" middleName="" lastName="" organizationType="organization" organization="" title=""
        isSaving={false} setFirstName={noop} setMiddleName={noop} setLastName={noop} onOrganizationTypeChange={noop}
        setOrganization={noop} setTitle={noop} clearError={noop} onSubmit={noop}
      />,
    );
    const label = screen.getAllByText('Organization').find((el) => el.tagName === 'LABEL')!;
    expect(label.getAttribute('for')).toBe('complete-profile-organization');
  });
});

describe('code field names', () => {
  it('keeps the descriptive accessible name next to the label association', () => {
    render(<VerifyCodeForm flow="auth" code="" isLoading={false} localMessage={null} buttonLabel="Go" onCodeChange={noop} onVerifySubmit={noop} onResend={noop} onBack={noop} />);
    expect(screen.getByRole('textbox', {name: '6-digit verification code'}).id).toBe('verify-email-code');
  });
});
