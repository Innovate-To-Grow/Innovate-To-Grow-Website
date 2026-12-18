import {act, cleanup, fireEvent, screen, within} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {dropStepUpGrant} from '@/features/forms/components/account/profile/stepUpGrant';
import {answerOf, errorOf, renderExtension} from '../../fixtures/renderExtension';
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

describe('AccountValueField inline account edit', () => {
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

  it('shows the account value read-only with the account copy and an Edit button', () => {
    renderExtension({item: nameItem(), member: member()});
    const shown = screen.getByLabelText(/^Name/);
    expect(shown).toHaveValue('Ada Lovelace');
    expect(shown).toHaveAttribute('readonly');
    expect(screen.getByText('Automatically filled from your account.')).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Edit'})).toBeInTheDocument();
    expect(errorOf()).toBe('');
  });

  it('edits first, middle and last name separately and Cancel leaves the account alone', async () => {
    renderExtension({item: nameItem(), member: member()});
    await click('Edit');
    expect(screen.getByLabelText('First name')).toHaveValue('Ada');
    expect(screen.getByLabelText(/Middle name/)).toHaveValue('');
    expect(screen.getByLabelText('Last name')).toHaveValue('Lovelace');
    expect(screen.getByText("Saving will update your account immediately, even if you don't submit this form.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Grace'}});
    expect(errorOf()).toBe('Save your change to your account with Verify & Save, or cancel it.');
    await click('Cancel');
    expect(screen.queryByLabelText('First name')).toBeNull();
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Ada Lovelace');
    expect(answerOf()).toBeNull();
    expect(auth.requestStepUpCode).not.toHaveBeenCalled();
    expect(auth.applyVerifiedProfileUpdate).not.toHaveBeenCalled();
  });

  it('saves through an email code, updates the shown value and refreshes the account', async () => {
    const reloadMember = vi.fn(async () => undefined);
    renderExtension({item: nameItem(), member: member(), reloadMember});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: ' Grace '}});
    await confirmWithCode();
    expect(auth.requestStepUpCode).toHaveBeenCalledWith({contact_kind: 'email', contact_id: 'e1'});
    expect(auth.verifyStepUpCode).toHaveBeenCalledWith({contact_kind: 'email', contact_id: 'e1', challenge_id: 'c1', code: '123456'});
    expect(auth.applyVerifiedProfileUpdate).toHaveBeenCalledWith({grant: 'grant-1', changes: {first_name: 'Grace'}, expected: {first_name: 'Ada'}});
    expect(screen.getByText('Your account information has been updated.')).toHaveAttribute('role', 'status');
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Grace Lovelace');
    expect(reloadMember).toHaveBeenCalledTimes(1);
    expect(answerOf()).toBeNull();
    expect(errorOf()).toBe('');
  });

  it('saves through a text message code and reuses the grant for the next change', async () => {
    auth.requestStepUpCode.mockResolvedValue({detail: 'sent', challenge_id: 'c2', channel: 'sms', destination: '(•••) •••-0100'});
    renderExtension({item: nameItem(), member: member()});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('Last name'), {target: {value: 'Byron'}});
    await click('Verify & Save');
    fireEvent.click(screen.getByRole('radio', {name: 'Text message to (•••) •••-0100'}));
    await click('Send code');
    expect(auth.requestStepUpCode).toHaveBeenCalledWith({contact_kind: 'phone', contact_id: 'p1'});
    expect(screen.getByText(/We sent a code to \(•••\) •••-0100\./)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify & Save');
    expect(auth.verifyStepUpCode).toHaveBeenCalledWith(expect.objectContaining({contact_kind: 'phone', contact_id: 'p1', challenge_id: 'c2'}));
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Augusta'}});
    await click('Verify & Save');
    expect(auth.requestStepUpCode).toHaveBeenCalledTimes(1);
    expect(auth.applyVerifiedProfileUpdate).toHaveBeenCalledTimes(2);
    expect(auth.applyVerifiedProfileUpdate).toHaveBeenLastCalledWith(expect.objectContaining({grant: 'grant-1'}));
  });

  it('asks for a new code when the server no longer accepts the grant', async () => {
    auth.applyVerifiedProfileUpdate.mockRejectedValueOnce(apiError(403, {code: 'step_up_required', detail: 'Verify again.'}));
    renderExtension({item: nameItem(), member: member()});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Grace'}});
    await confirmWithCode();
    expect(screen.getByRole('dialog', {name: "Confirm it's you"})).toBeInTheDocument();
    expect(screen.getByText('Please confirm it is you again to save your change.')).toBeInTheDocument();
  });

  it('keeps a wrong code retryable, and reports other save errors', async () => {
    auth.verifyStepUpCode.mockRejectedValueOnce(apiError(400, {detail: 'Incorrect code.'}));
    auth.applyVerifiedProfileUpdate.mockRejectedValueOnce(apiError(400, {first_name: ['Enter a valid name.']}));
    renderExtension({item: nameItem(), member: member()});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Grace'}});
    await confirmWithCode();
    expect(screen.getByRole('alert')).toHaveTextContent('Incorrect code.');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '654321'}});
    await click('Verify & Save');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a valid name.');
    expect(screen.getByLabelText('First name')).toHaveValue('Grace');
  });

  it('explains when there is no verified contact to send a code to', async () => {
    renderExtension({item: nameItem(), member: member({trusted_channels: []})});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Grace'}});
    await click('Verify & Save');
    expect(screen.getByText(/your account needs a verified email address or phone number/)).toBeInTheDocument();
    expect(screen.getByRole('link', {name: 'Open your account'})).toHaveAttribute('href', '/account');
    await click('Cancel');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByLabelText('First name')).toHaveValue('Grace');
  });

  it('checks the typed values before anything is sent, and closes when nothing changed', async () => {
    renderExtension({item: nameItem(), member: member()});
    await click('Edit');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: '  '}});
    await click('Verify & Save');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter your first name.');
    fireEvent.change(screen.getByLabelText('First name'), {target: {value: 'Ada'}});
    expect(answerOf()).toBeNull();
    await click('Verify & Save');
    expect(screen.queryByLabelText('First name')).toBeNull();
    expect(auth.requestStepUpCode).not.toHaveBeenCalled();
  });
});
