import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {dropStepUpGrant} from '@/features/forms/components/account/profile/stepUpGrant';
import {PREVIEW_MEMBER_CONTEXT} from '@/features/forms/components/state/loading/useMemberContext';
import {answerOf, errorOf, renderExtension} from '../../fixtures/renderExtension';
import {memberContext, profileQuestion} from '../../fixtures/formFixtures';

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

const channels = [{kind: 'email' as const, contact_id: 'e1', masked: 'a•••@ucmerced.edu'}];
const click = async (name: string | RegExp) => {
  await act(async () => fireEvent.click(screen.getByRole('button', {name})));
};
const editableQuestion = (field: 'organization' | 'job_title', overrides = {}) =>
  profileQuestion(field, 'short_text', field, {label: field === 'organization' ? 'Organization' : 'Title', account: {profile_field: field, allow_inline_edit: true}, ...overrides});

async function verifyAndSave() {
  await click('Verify & Save');
  await click('Send code');
  fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
  await click('Verify & Save');
}

describe('AccountValueField account values', () => {
  beforeEach(() => {
    auth.requestStepUpCode.mockResolvedValue({detail: 'sent', challenge_id: 'c1', channel: 'email', destination: 'a•••@ucmerced.edu'});
    auth.verifyStepUpCode.mockResolvedValue({detail: 'ok', grant: 'grant-1', expires_at: new Date(Date.now() + 600_000).toISOString()});
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    dropStepUpGrant();
  });

  it('saves the job title as the account title', async () => {
    auth.applyVerifiedProfileUpdate.mockResolvedValue({first_name: 'Ada', last_name: 'Lovelace', title: 'CTO'});
    renderExtension({item: editableQuestion('job_title'), member: memberContext({trusted_channels: channels})});
    expect(screen.getByLabelText(/^Title/)).toHaveValue('Engineer');
    await click('Edit');
    fireEvent.change(screen.getByLabelText(/^Job title/), {target: {value: 'CTO'}});
    await verifyAndSave();
    expect(auth.applyVerifiedProfileUpdate).toHaveBeenCalledWith({grant: 'grant-1', changes: {title: 'CTO'}, expected: {title: 'Engineer'}});
    expect(screen.getByLabelText(/^Title/)).toHaveValue('CTO');
  });

  it('lets a missing account value be entered and saved to the account, clearly labelled', async () => {
    auth.applyVerifiedProfileUpdate.mockResolvedValue({first_name: 'Ada', last_name: 'Lovelace', organization: 'Analytical Engines'});
    const member = memberContext({profile: {first_name: 'Ada', last_name: 'Lovelace'}, trusted_channels: channels});
    renderExtension({item: editableQuestion('organization', {required: true}), member});
    expect(screen.getByLabelText(/^Organization \*|^Organization$/, {selector: 'input[readonly]'})).toHaveValue('');
    expect(errorOf()).toBe('Your account does not include this information yet. Add it to your account to continue.');
    expect(screen.getByText(/This will be saved to your account\./)).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Verify & Save'})).toBeDisabled();
    const entry = screen.getByLabelText(/Organization/, {selector: 'input:not([readonly])'});
    fireEvent.change(entry, {target: {value: 'Analytical Engines'}});
    expect(errorOf()).toBe('Save your change to your account with Verify & Save, or cancel it.');
    await verifyAndSave();
    expect(auth.applyVerifiedProfileUpdate).toHaveBeenCalledWith({grant: 'grant-1', changes: {organization: 'Analytical Engines'}, expected: {organization: ''}});
    expect(errorOf()).toBe('');
    expect(answerOf()).toBeNull();
  });

  it('points to the account page when a missing value cannot be edited here', () => {
    const item = profileQuestion('org', 'short_text', 'organization', {label: 'Organization', required: true});
    renderExtension({item, member: memberContext({profile: {}})});
    expect(screen.getByRole('link', {name: 'your account page'})).toHaveAttribute('href', '/account');
    expect(screen.queryByRole('button', {name: 'Edit'})).toBeNull();
    expect(errorOf()).toMatch(/does not include this information/);
  });

  it('offers no account edit to a disabled question', () => {
    renderExtension({item: editableQuestion('organization'), member: memberContext(), disabled: true});
    expect(screen.queryByRole('button', {name: 'Edit'})).toBeNull();
  });

  it('simulates the step-up and the save in a preview, with synthetic channels and no request', async () => {
    renderExtension({item: editableQuestion('organization'), member: PREVIEW_MEMBER_CONTEXT, preview: true, memberId: null});
    expect(screen.getByLabelText(/^Organization/, {selector: 'input[readonly]'})).toHaveValue('Example Organization');
    await click('Edit');
    fireEvent.change(screen.getByLabelText(/Organization/, {selector: 'input:not([readonly])'}), {target: {value: 'New Org'}});
    await click('Verify & Save');
    expect(screen.getByRole('radio', {name: 'Email to a•••@example.edu'})).toBeChecked();
    expect(screen.getByRole('radio', {name: 'Text message to (•••) •••-0100'})).toBeInTheDocument();
    await click('Send code');
    expect(screen.getByText('Preview: verification simulated. No code was sent; enter any 6 digits.')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '000000'}});
    await click('Verify & Save');
    expect(screen.getByText('Preview: saving simulated. No account was changed.')).toBeInTheDocument();
    expect(screen.getByLabelText(/^Organization/, {selector: 'input[readonly]'})).toHaveValue('New Org');
    expect(auth.requestStepUpCode).not.toHaveBeenCalled();
    expect(auth.verifyStepUpCode).not.toHaveBeenCalled();
    expect(auth.applyVerifiedProfileUpdate).not.toHaveBeenCalled();
  });
});
