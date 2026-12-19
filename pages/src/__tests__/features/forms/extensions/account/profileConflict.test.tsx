import {act, cleanup, fireEvent, screen, within} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {dropStepUpGrant} from '@/features/forms/components/account/profile/stepUpGrant';
import {errorOf, renderExtension} from '../../fixtures/renderExtension';
import {apiError, memberContext, profileQuestion} from '../../fixtures/formFixtures';

const auth = vi.hoisted(() => ({
  requestStepUpCode: vi.fn(),
  verifyStepUpCode: vi.fn(),
  applyVerifiedProfileUpdate: vi.fn(),
  getStoredSession: vi.fn(() => ({generation: 'g1'})),
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  ...auth,
}));

const channels = [
  {kind: 'email' as const, contact_id: 'e1', masked: 'a•••@ucmerced.edu'},
  {kind: 'phone' as const, contact_id: 'p1', masked: '(•••) •••-0100'},
];
const member = (overrides = {}) => memberContext({trusted_channels: channels, ...overrides});
const editable = {profile_field: 'full_name' as const, allow_inline_edit: true};
const nameItem = () => profileQuestion('name', 'full_name', 'full_name', {label: 'Name', required: true, account: editable});
const click = async (name: string | RegExp) => {
  await act(async () => fireEvent.click(screen.getByRole('button', {name})));
};
const saved = (overrides = {}) => ({first_name: 'Grace', middle_name: '', last_name: 'Lovelace', organization: 'UC Merced', title: 'Engineer', ...overrides});

async function confirmWithCode(channel?: RegExp) {
  await click('Verify & Save');
  const dialog = screen.getByRole('dialog', {name: "Confirm it's you"});
  if (channel) fireEvent.click(within(dialog).getByRole('radio', {name: channel}));
  await click('Send code');
  fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
  await click('Verify & Save');
}

describe('AccountValueField inline account edit after a concurrent change', () => {
  beforeEach(() => {
    auth.requestStepUpCode.mockResolvedValue({detail: 'sent', challenge_id: 'c1', channel: 'email', destination: 'a•••@ucmerced.edu'});
    auth.verifyStepUpCode.mockResolvedValue({detail: 'ok', grant: 'grant-1', expires_at: new Date(Date.now() + 600_000).toISOString()});
    auth.applyVerifiedProfileUpdate.mockResolvedValue(saved());
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    dropStepUpGrant();
  });

  it('shows the current account values after a conflict and saves again against them', async () => {
    auth.applyVerifiedProfileUpdate.mockRejectedValueOnce(
      apiError(409, {code: 'profile_conflict', current: {first_name: 'Augusta', middle_name: '', last_name: 'King'}}),
    );
    renderExtension({item: nameItem(), member: member()});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Grace'}});
    await confirmWithCode();
    expect(screen.getByRole('alert')).toHaveTextContent('Your account was changed somewhere else while you were editing.');
    expect(screen.getByText('Augusta King')).toBeInTheDocument();
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Augusta King');
    // The member's own change stays; the last name they did not touch follows the account (never reverted).
    expect(screen.getByLabelText('First name')).toHaveValue('Grace');
    expect(screen.getByLabelText('Last name')).toHaveValue('King');
    expect(errorOf()).toBe('Save your change to your account with Verify & Save, or cancel it.');
    await click('Verify & Save');
    expect(auth.applyVerifiedProfileUpdate).toHaveBeenLastCalledWith({
      grant: 'grant-1',
      changes: {first_name: 'Grace'},
      expected: {first_name: 'Augusta'},
    });
  });

  it('has nothing left to save when the conflicting change was the same as the member typed', async () => {
    auth.applyVerifiedProfileUpdate.mockRejectedValueOnce(
      apiError(409, {code: 'profile_conflict', current: {first_name: 'Grace', middle_name: '', last_name: 'Lovelace'}}),
    );
    renderExtension({item: nameItem(), member: member()});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Grace'}});
    await confirmWithCode();
    expect(errorOf()).toBe('');
    await click('Verify & Save');
    expect(auth.applyVerifiedProfileUpdate).toHaveBeenCalledTimes(1);
    expect(screen.queryByLabelText('First name')).toBeNull();
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Grace Lovelace');
  });
});
