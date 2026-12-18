import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {ACCOUNT_CHANGE_EVENT} from '@/features/forms/components/extensions/accountSync';
import {PREVIEW_MEMBER_CONTEXT} from '@/features/forms/components/state/loading/useMemberContext';
import {answerOf, errorOf, renderExtension} from '../../fixtures/renderExtension';
import {apiError, memberContext, profileQuestion} from '../../fixtures/formFixtures';

const auth = vi.hoisted(() => ({
  requestContactEmailVerification: vi.fn(),
  verifyContactEmailCode: vi.fn(),
  requestContactPhoneVerification: vi.fn(),
  verifyContactPhoneCode: vi.fn(),
  createContactEmail: vi.fn(),
  createContactPhone: vi.fn(),
  deleteContactEmail: vi.fn(),
  deleteContactPhone: vi.fn(),
}));
vi.mock('@/features/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/auth')>()),
  ...auth,
}));

const verifiedRequired = {mode: 'required' as const, accept_account_verified: true};
const emailItem = (overrides = {}) => profileQuestion('email', 'email', 'email', {label: 'Email', required: true, ...overrides});
const phones = [
  {id: 'p1', e164: '+12095550100', display: '(209) 555-0100', verified: true, is_default: true},
  {id: 'p2', e164: '+12095550101', display: '(209) 555-0101', verified: false, is_default: false},
];
const click = async (name: string | RegExp) => {
  await act(async () => fireEvent.click(screen.getByRole('button', {name})));
};
const noAccountCalls = () => Object.values(auth).forEach((mock) => expect(mock).not.toHaveBeenCalled());

describe('AccountContactField', () => {
  beforeEach(() => {
    auth.requestContactEmailVerification.mockResolvedValue({message: 'sent'});
    auth.verifyContactEmailCode.mockResolvedValue({});
    auth.requestContactPhoneVerification.mockResolvedValue({message: 'sent', challenge_id: 'pc'});
    auth.verifyContactPhoneCode.mockResolvedValue({});
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('selects among all contacts without calling any API', () => {
    renderExtension({item: emailItem(), member: memberContext()});
    expect(answerOf()).toEqual({contact_id: 'e1'});
    expect(screen.getByText('This email address is already verified.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', {name: /ada@example\.com/}));
    expect(answerOf()).toEqual({contact_id: 'e2'});
    fireEvent.click(screen.getByRole('radio', {name: /ada@ucmerced\.edu/}));
    expect(answerOf()).toEqual({contact_id: 'e1'});
    noAccountCalls();
  });

  it('keeps the account selector read-only while allowing inline verification', () => {
    renderExtension({item: emailItem({verification: verifiedRequired}), member: memberContext()});
    expect(screen.queryByRole('button', {name: /Add New|Remove|Send code/})).toBeNull();
    expect(screen.getByRole('button', {name: 'Verify ada@example.com'})).toBeEnabled();
    expect(errorOf()).toBe('');
  });

  it('shows how to add a missing required contact when editing in the form is disabled', () => {
    renderExtension({item: emailItem(), member: memberContext({emails: []})});
    expect(screen.getByRole('link', {name: 'your account page'})).toHaveAttribute('href', '/account');
    expect(screen.queryByRole('button', {name: /Add New/})).toBeNull();
  });

  it('verifies an unverified email inline, marks it verified everywhere and keeps the selection', async () => {
    const reloadMember = vi.fn(async () => undefined);
    const changed = vi.fn();
    window.addEventListener(ACCOUNT_CHANGE_EVENT, changed);
    renderExtension({item: emailItem({verification: verifiedRequired}), member: memberContext(), reloadMember});
    fireEvent.click(screen.getByRole('radio', {name: /ada@example\.com/}));
    expect(errorOf()).toBe('This email address must be verified before you submit.');
    await click('Verify ada@example.com');
    expect(screen.getByText('Verification will also mark this email as verified in your account.')).toBeInTheDocument();
    expect(auth.requestContactEmailVerification).not.toHaveBeenCalled();
    await click('Send code');
    expect(auth.requestContactEmailVerification).toHaveBeenCalledWith('e2');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(auth.verifyContactEmailCode).toHaveBeenCalledWith('e2', '123456');
    expect(screen.getByRole('radio', {name: 'ada@example.com Secondary Verified'})).toBeChecked();
    expect(screen.getByText('ada@example.com is now verified.')).toBeInTheDocument();
    expect(screen.getByText('This email address is already verified.')).toBeInTheDocument();
    expect(errorOf()).toBe('');
    expect(reloadMember).toHaveBeenCalledTimes(1);
    expect(changed).toHaveBeenCalledTimes(1);
    window.removeEventListener(ACCOUNT_CHANGE_EVENT, changed);
  });

  it('verifies an unverified phone with its challenge, and Cancel stops without a change', async () => {
    renderExtension({item: profileQuestion('phone', 'phone', 'phone', {label: 'Phone'}), member: memberContext({phones})});
    expect(screen.getByRole('radio', {name: '(209) 555-0101 Unverified'})).not.toBeChecked();
    await click('Verify (209) 555-0101');
    expect(screen.getByText('Verification will also mark this phone number as verified in your account.')).toBeInTheDocument();
    await click('Cancel');
    expect(screen.queryByText(/Verification will also mark/)).toBeNull();
    await click('Verify (209) 555-0101');
    await click('Send code');
    expect(auth.requestContactPhoneVerification).toHaveBeenCalledWith('p2');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(auth.verifyContactPhoneCode).toHaveBeenCalledWith('p2', '123456', 'pc');
    expect(screen.getByRole('radio', {name: '(209) 555-0101 Verified'})).toBeInTheDocument();
    expect(answerOf()).toEqual({contact_id: 'p1'});
  });

  it('keeps a wrong code or a refused send retryable', async () => {
    auth.requestContactEmailVerification.mockRejectedValueOnce(apiError(400, {detail: 'Please wait before asking again.'}));
    auth.verifyContactEmailCode.mockRejectedValueOnce(apiError(400, {detail: 'Incorrect code.'}));
    renderExtension({item: emailItem(), member: memberContext()});
    await click('Verify ada@example.com');
    await click('Send code');
    expect(screen.getByRole('alert')).toHaveTextContent('Please wait before asking again.');
    await click('Send code');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '111111'}});
    await click('Verify');
    expect(screen.getByRole('alert')).toHaveTextContent('Incorrect code.');
    expect(screen.getByRole('radio', {name: /ada@example\.com Secondary Unverified/})).toBeInTheDocument();
  });

  it('simulates verification in a preview without account calls', async () => {
    renderExtension({item: emailItem(), member: PREVIEW_MEMBER_CONTEXT, preview: true, memberId: null});
    await click('Verify alex.example@example.com');
    await click('Send code');
    expect(screen.getByText('Preview: verification simulated. No code was sent; enter any 6 digits.')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(screen.getByRole('radio', {name: 'alex.example@example.com Secondary Verified'})).toBeInTheDocument();
    noAccountCalls();
  });
});
