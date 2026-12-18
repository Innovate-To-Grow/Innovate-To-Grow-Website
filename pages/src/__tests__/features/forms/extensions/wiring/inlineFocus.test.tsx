import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {dropStepUpGrant} from '@/features/forms/components/account/profile/stepUpGrant';
import {renderExtension} from '../../fixtures/renderExtension';
import {memberContext, profileQuestion} from '../../fixtures/formFixtures';

const auth = vi.hoisted(() => ({
  requestStepUpCode: vi.fn(),
  verifyStepUpCode: vi.fn(),
  applyVerifiedProfileUpdate: vi.fn(),
  getStoredSession: vi.fn(() => ({generation: 'g1'})),
  requestContactEmailVerification: vi.fn(),
  verifyContactEmailCode: vi.fn(),
  createContactEmail: vi.fn(),
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  ...auth,
}));

const channels = [{kind: 'email' as const, contact_id: 'e1', masked: 'a•••@ucmerced.edu'}];
const orgItem = () =>
  profileQuestion('org', 'organization', 'organization', {label: 'Organization', account: {profile_field: 'organization', allow_inline_edit: true}});
const emailItem = () => profileQuestion('email', 'email', 'email', {
  label: 'Email', required: true, account: {profile_field: 'email', allow_inline_edit: true},
});
const button = (name: string | RegExp) => screen.getByRole('button', {name});
/** Like a real click: the button takes the focus first (so a step that closes takes it away with it). */
const click = async (name: string | RegExp) => {
  const target = button(name);
  await act(async () => {
    target.focus();
    fireEvent.click(target);
  });
};
const enterCode = () => fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});

describe('inline account steps and the focus', () => {
  beforeEach(() => {
    auth.requestStepUpCode.mockResolvedValue({detail: 'sent', challenge_id: 'c1', channel: 'email', destination: 'a•••@ucmerced.edu'});
    auth.verifyStepUpCode.mockResolvedValue({detail: 'ok', grant: 'grant-1', expires_at: new Date(Date.now() + 600_000).toISOString()});
    auth.applyVerifiedProfileUpdate.mockResolvedValue({first_name: 'Ada', last_name: 'Lovelace', organization: 'ITG'});
    auth.requestContactEmailVerification.mockResolvedValue({message: 'sent'});
    auth.verifyContactEmailCode.mockResolvedValue({});
    auth.createContactEmail.mockResolvedValue({id: 'e3', email_address: 'new@example.com', email_type: 'other', subscribe: false, verified: false, created_at: ''});
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    dropStepUpGrant();
  });

  it('ties the account notice to Verify & Save and returns the focus when a step closes', async () => {
    renderExtension({item: orgItem(), member: memberContext({trusted_channels: channels})});
    await click('Edit');
    fireEvent.change(screen.getByLabelText(/^Organization \(optional\)/), {target: {value: 'ITG'}});
    expect(button('Verify & Save')).toHaveAccessibleDescription(
      "Saving will update your account immediately, even if you don't submit this form.",
    );
    await click('Verify & Save');
    expect(screen.getByRole('dialog', {name: "Confirm it's you"})).toHaveFocus();
    await click('Cancel');
    expect(button('Verify & Save')).toHaveFocus();
    await click('Cancel');
    expect(button('Edit')).toHaveFocus();
  });

  it('cannot be cancelled while the confirmed change is being saved, then returns the focus to Edit', async () => {
    let finish: (value: unknown) => void = () => undefined;
    auth.applyVerifiedProfileUpdate.mockImplementation(() => new Promise((resolve) => (finish = resolve)));
    renderExtension({item: orgItem(), member: memberContext({trusted_channels: channels})});
    await click('Edit');
    fireEvent.change(screen.getByLabelText(/^Organization \(optional\)/), {target: {value: 'ITG'}});
    await click('Verify & Save');
    await click('Send code');
    enterCode();
    await click('Verify & Save');
    expect(button('Verifying…')).toBeDisabled();
    expect(button('Cancel')).toBeDisabled();
    await act(async () => finish({first_name: 'Ada', last_name: 'Lovelace', organization: 'ITG'}));
    expect(screen.getByText('Your account information has been updated.')).toBeInTheDocument();
    expect(button('Edit')).toHaveFocus();
  });

  it('returns the focus to the contact a Verify panel was about, or to the Add button', async () => {
    renderExtension({item: emailItem(), member: memberContext()});
    await click('Verify ada@example.com');
    expect(button('Send code')).toHaveAccessibleDescription('Verification will also mark this email as verified in your account.');
    await click('Cancel');
    expect(button('Verify ada@example.com')).toHaveFocus();

    await click('Verify ada@example.com');
    await click('Send code');
    enterCode();
    await click('Verify');
    expect(screen.getByRole('radio', {name: 'ada@example.com Secondary Verified'})).toHaveFocus();

    await click('Add New Email Address');
    expect(button('Add & send code')).toHaveAccessibleDescription(
      'This email address will be added to your account. Verification will also mark this email as verified in your account.',
    );
    await click('Cancel');
    expect(button('Add New Email Address')).toHaveFocus();

    await click('Add New Email Address');
    fireEvent.change(screen.getByLabelText(/New email address/), {target: {value: 'new@example.com'}});
    await click('Add & send code');
    enterCode();
    await click('Verify');
    expect(screen.getByRole('radio', {name: 'new@example.com Other Verified'})).toHaveFocus();
  });
});
