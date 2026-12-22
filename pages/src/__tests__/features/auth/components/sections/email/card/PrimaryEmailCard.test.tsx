import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import type {FormEvent} from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';

import type {ProfileResponse} from '@/features/auth/api';
import {PrimaryEmailCard} from '@/features/auth/components/sections/email/PrimaryEmailCard';

const profile = (overrides: Partial<ProfileResponse> = {}): ProfileResponse => ({
  member_uuid: '5b1f6a52-2a4f-4c55-9d0e-6f3f7c2b8a11',
  email: 'member@example.com',
  email_verified: true,
  primary_email_id: '0d7c1e0e-8f9b-4a43-a0f4-3b9a6cb3a2f1',
  first_name: 'Ada',
  middle_name: '',
  last_name: 'Example',
  organization: '',
  title: '',
  email_subscribe: true,
  is_staff: false,
  is_active: true,
  date_joined: '2026-01-02T00:00:00Z',
  ...overrides,
});

const baseProps = (overrides: Record<string, unknown> = {}) => ({
  profile: profile(),
  email: 'member@example.com',
  subscribeSaving: false,
  verifying: false,
  verifyCode: '',
  verifyLoading: false,
  verifyError: null,
  resendLoading: false,
  deleteLoading: false,
  onToggleSubscribe: vi.fn(),
  onToggleVerify: vi.fn(),
  onVerifyCodeChange: vi.fn(),
  onVerifySubmit: vi.fn((event: FormEvent) => event.preventDefault()),
  onResend: vi.fn(),
  onCancelVerify: vi.fn(),
  onDelete: vi.fn(),
  ...overrides,
});

describe('PrimaryEmailCard', () => {
  afterEach(cleanup);

  it('shows a verified primary with Remove but no Verify button or code form', () => {
    const props = baseProps();
    render(<PrimaryEmailCard {...props} />);

    expect(screen.getByText('member@example.com')).toBeInTheDocument();
    expect(screen.getByText('Verified')).toHaveClass('verified');
    expect(screen.queryByRole('button', {name: 'Verify'})).not.toBeInTheDocument();
    expect(screen.queryByLabelText('6-digit verification code')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', {name: 'Remove'}));
    expect(props.onDelete).toHaveBeenCalledTimes(1);
  });

  it('reflects an unsubscribed primary and disables the toggle while saving', () => {
    const props = baseProps({subscribeSaving: true, profile: profile({email_subscribe: false})});
    render(<PrimaryEmailCard {...props} />);

    const toggle = screen.getByRole('checkbox');
    expect(toggle).not.toBeChecked();
    expect(toggle).toBeDisabled();
  });

  it('calls onToggleSubscribe when the toggle changes', () => {
    const props = baseProps();
    render(<PrimaryEmailCard {...props} />);

    fireEvent.click(screen.getByRole('checkbox'));
    expect(props.onToggleSubscribe).toHaveBeenCalledTimes(1);
  });

  it('offers Verify for an unverified primary and disables it while a code is being sent', () => {
    const props = baseProps({profile: profile({email_verified: false}), resendLoading: true});
    render(<PrimaryEmailCard {...props} />);

    expect(screen.getByText('Unverified')).toHaveClass('unverified');
    expect(screen.getByRole('button', {name: 'Verify'})).toBeDisabled();
  });

  it('hides Verify and Remove when the address has no primary record', () => {
    render(<PrimaryEmailCard {...baseProps({profile: profile({email_verified: false, primary_email_id: null})})} />);

    expect(screen.queryByRole('button', {name: 'Verify'})).not.toBeInTheDocument();
    expect(screen.queryByRole('button', {name: /Remove/})).not.toBeInTheDocument();
  });

  it('shows the removing state on the Remove button', () => {
    render(<PrimaryEmailCard {...baseProps({deleteLoading: true})} />);

    expect(screen.getByRole('button', {name: 'Removing...'})).toBeDisabled();
  });

  it('shows the code form while verifying and only enables Submit with six digits', () => {
    const props = baseProps({profile: profile({email_verified: false}), verifying: true, verifyCode: '12345'});
    const {rerender} = render(<PrimaryEmailCard {...props} />);

    expect(screen.queryByRole('button', {name: 'Verify'})).not.toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Remove'})).not.toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Submit code'})).toBeDisabled();

    rerender(<PrimaryEmailCard {...props} verifyCode="123456" />);
    const submit = screen.getByRole('button', {name: 'Submit code'});
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    expect(props.onVerifySubmit).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', {name: 'Resend Code'}));
    fireEvent.click(screen.getByRole('button', {name: 'Cancel'}));
    expect(props.onResend).toHaveBeenCalledTimes(1);
    expect(props.onCancelVerify).toHaveBeenCalledTimes(1);
  });

  it('shows the submitting and sending states and the verification error', () => {
    render(
      <PrimaryEmailCard
        {...baseProps({
          profile: profile({email_verified: false}),
          verifying: true,
          verifyCode: '123456',
          verifyLoading: true,
          resendLoading: true,
          verifyError: 'That code is not valid.',
        })}
      />,
    );

    expect(screen.getByRole('button', {name: /Submitting/})).toBeDisabled();
    expect(screen.getByRole('button', {name: 'Sending...'})).toBeDisabled();
    expect(screen.getByText('That code is not valid.')).toBeInTheDocument();
  });

  it('never shows the code form once the primary is verified', () => {
    render(<PrimaryEmailCard {...baseProps({verifying: true, verifyError: 'stale'})} />);

    expect(screen.queryByRole('button', {name: 'Submit code'})).not.toBeInTheDocument();
    expect(screen.queryByText('stale')).not.toBeInTheDocument();
  });
});
