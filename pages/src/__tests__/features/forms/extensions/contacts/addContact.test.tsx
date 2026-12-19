import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {PREVIEW_MEMBER_CONTEXT} from '@/features/forms/components/state/loading/useMemberContext';
import {answerOf, renderExtension} from '../../fixtures/renderExtension';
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

const emailItem = () => profileQuestion('email', 'email', 'email', {
  label: 'Email', required: true, account: {profile_field: 'email', allow_inline_edit: true},
});
const phoneItem = () => profileQuestion('phone', 'phone', 'phone', {
  label: 'Phone', account: {profile_field: 'phone', allow_inline_edit: true},
});
const createdEmail = {id: 'e3', email_address: 'new@example.com', email_type: 'other', subscribe: false, verified: false, created_at: ''};
const createdPhone = {id: 'p9', phone_number: '+12095550123', region: '1-US', region_display: 'US', subscribe: false, verified: false, created_at: ''};
const click = async (name: string | RegExp) => {
  await act(async () => fireEvent.click(screen.getByRole('button', {name})));
};
const typeNew = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), {target: {value}});
const enterCode = () => fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});

describe('adding a contact from a form', () => {
  beforeEach(() => {
    auth.createContactEmail.mockResolvedValue(createdEmail);
    auth.createContactPhone.mockResolvedValue(createdPhone);
    auth.requestContactPhoneVerification.mockResolvedValue({message: 'sent', challenge_id: 'pc9'});
    auth.verifyContactEmailCode.mockResolvedValue({});
    auth.verifyContactPhoneCode.mockResolvedValue({});
    auth.deleteContactEmail.mockResolvedValue(undefined);
    auth.deleteContactPhone.mockResolvedValue(undefined);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('says what will happen first, then adds an unsubscribed, non-primary email, verifies and selects it', async () => {
    const reloadMember = vi.fn(async () => undefined);
    renderExtension({item: emailItem(), member: memberContext(), reloadMember});
    await click('Add New Email Address');
    expect(screen.getByText(/This email address will be added to your account\./)).toBeInTheDocument();
    expect(auth.createContactEmail).not.toHaveBeenCalled();
    typeNew(/New email address/, '  New@Example.com ');
    await click('Add & send code');
    // The member already has a secondary address, so the new one is "other"; it never becomes primary.
    expect(auth.createContactEmail).toHaveBeenCalledWith({email_address: 'new@example.com', email_type: 'other', subscribe: false});
    expect(auth.requestContactEmailVerification).not.toHaveBeenCalled();
    expect(screen.getByText(/We sent a code to new@example\.com\./)).toBeInTheDocument();
    expect(screen.getByRole('radio', {name: 'new@example.com Other Unverified'})).not.toBeChecked();
    enterCode();
    await click('Verify');
    expect(auth.verifyContactEmailCode).toHaveBeenCalledWith('e3', '123456');
    expect(answerOf()).toEqual({contact_id: 'e3'});
    expect(screen.getByRole('radio', {name: 'new@example.com Other Verified'})).toBeChecked();
    expect(screen.getByText('The new email address was verified and chosen.')).toBeInTheDocument();
    expect(screen.getByRole('radio', {name: /ada@ucmerced\.edu Primary/})).toBeInTheDocument();
    expect(reloadMember).toHaveBeenCalled();
  });

  it('adds a first extra email as secondary, and checks the address before any request', async () => {
    renderExtension({item: emailItem(), member: memberContext({emails: [{id: 'e1', address: 'ada@ucmerced.edu', type: 'primary', is_primary: true, verified: true}]})});
    await click('Add New Email Address');
    typeNew(/New email address/, 'ADA@ucmerced.edu');
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent('This email address is already on your account. Choose it above.');
    typeNew(/New email address/, 'nope');
    expect(screen.queryByRole('alert')).toBeNull();
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a valid email address.');
    typeNew(/New email address/, '');
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter an email address.');
    expect(auth.createContactEmail).not.toHaveBeenCalled();
    typeNew(/New email address/, 'second@example.com');
    await click('Add & send code');
    expect(auth.createContactEmail).toHaveBeenCalledWith({email_address: 'second@example.com', email_type: 'secondary', subscribe: false});
  });

  it('shows a refused creation and lets the member cancel', async () => {
    auth.createContactEmail.mockRejectedValueOnce(apiError(400, {email_address: ['This email address is already on your account.']}));
    renderExtension({item: emailItem(), member: memberContext()});
    await click('Add New Email Address');
    typeNew(/New email address/, 'taken@example.com');
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent('This email address is already on your account.');
    await click('Cancel');
    expect(screen.queryByLabelText(/New email address/)).toBeNull();
    expect(screen.getByRole('button', {name: 'Add New Email Address'})).toBeInTheDocument();
  });

  it('requires the terms for a phone, adds it unsubscribed, verifies and selects it', async () => {
    renderExtension({item: phoneItem(), member: memberContext()});
    await click('Add New Phone Number');
    expect(screen.getByText(/This phone number will be added to your account\./)).toBeInTheDocument();
    typeNew(/New phone number/, '209-555-01');
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a 10-digit US phone number.');
    typeNew(/New phone number/, '(209) 555-0100');
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent('This phone number is already on your account. Choose it above.');
    typeNew(/New phone number/, '209 555 0123');
    expect(screen.getByLabelText(/New phone number/)).toHaveValue('(209) 555-0123');
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent('Please accept the Privacy/Legal Notice and Privacy Statement to continue.');
    expect(screen.getByRole('link', {name: 'Privacy/Legal Notice'})).toHaveAttribute('href', '/privacy');
    fireEvent.click(screen.getByRole('checkbox', {name: /By checking, I accept/}));
    await click('Add & send code');
    expect(auth.createContactPhone).toHaveBeenCalledWith({phone_number: '2095550123', region: '1-US', subscribe: false});
    expect(auth.requestContactPhoneVerification).toHaveBeenCalledWith('p9');
    expect(screen.getByText(/We sent a code to \(209\) 555-0123\./)).toBeInTheDocument();
    enterCode();
    await click('Verify');
    expect(auth.verifyContactPhoneCode).toHaveBeenCalledWith('p9', '123456', 'pc9');
    expect(answerOf()).toEqual({contact_id: 'p9'});
    expect(screen.getByRole('radio', {name: '(209) 555-0123 Verified'})).toBeChecked();
  });

  it('keeps a created phone whose code failed as pending, resends without creating it again', async () => {
    auth.requestContactPhoneVerification.mockRejectedValueOnce(apiError(500));
    renderExtension({item: phoneItem(), member: memberContext()});
    await click('Add New Phone Number');
    typeNew(/New phone number/, '2095550123');
    fireEvent.click(screen.getByRole('checkbox', {name: /By checking, I accept/}));
    await click('Add & send code');
    expect(screen.getByRole('alert')).toHaveTextContent("We couldn't send a code. Please try again.");
    expect(screen.getByRole('radio', {name: '(209) 555-0123 Unverified'})).not.toBeChecked();
    await click('Send code');
    expect(auth.createContactPhone).toHaveBeenCalledTimes(1);
    expect(auth.requestContactPhoneVerification).toHaveBeenCalledTimes(2);
  });

  it('lets an unverified contact added here be removed again, and reports a failed removal', async () => {
    renderExtension({item: emailItem(), member: memberContext()});
    await click('Add New Email Address');
    typeNew(/New email address/, 'new@example.com');
    await click('Add & send code');
    await click('Cancel');
    expect(screen.getByRole('radio', {name: 'new@example.com Other Unverified'})).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Remove ada@example.com from your account'})).toBeNull();
    fireEvent.click(screen.getByRole('radio', {name: /new@example\.com/}));
    auth.deleteContactEmail.mockRejectedValueOnce(apiError(500));
    await click('Remove new@example.com from your account');
    expect(screen.getByRole('alert')).toHaveTextContent("We couldn't remove it. Please try again.");
    await click('Remove new@example.com from your account');
    expect(auth.deleteContactEmail).toHaveBeenCalledWith('e3');
    expect(screen.queryByRole('radio', {name: /new@example\.com/})).toBeNull();
    expect(answerOf()).toEqual({contact_id: null});
  });

  it('removes a pending phone through the phone API', async () => {
    auth.requestContactPhoneVerification.mockRejectedValueOnce(apiError(500));
    renderExtension({item: phoneItem(), member: memberContext()});
    await click('Add New Phone Number');
    typeNew(/New phone number/, '2095550123');
    fireEvent.click(screen.getByRole('checkbox', {name: /By checking, I accept/}));
    await click('Add & send code');
    await click('Remove (209) 555-0123 from your account');
    expect(auth.deleteContactPhone).toHaveBeenCalledWith('p9');
  });

  it('simulates adding in a preview without any account call', async () => {
    renderExtension({item: phoneItem(), member: PREVIEW_MEMBER_CONTEXT, preview: true, memberId: null});
    await click('Add New Phone Number');
    typeNew(/New phone number/, '2095550199');
    fireEvent.click(screen.getByRole('checkbox', {name: /By checking, I accept/}));
    await click('Add & send code');
    expect(screen.getByText(/Preview: a code would be sent to \(209\) 555-0199\./)).toBeInTheDocument();
    enterCode();
    await click('Verify');
    expect(answerOf()).toEqual({contact_id: expect.stringMatching(/^preview-new-/)});
    Object.values(auth).forEach((mock) => expect(mock).not.toHaveBeenCalled());
  });
});
