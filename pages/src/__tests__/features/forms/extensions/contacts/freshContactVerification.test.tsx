import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {answerOf, errorOf, renderExtension} from '../../fixtures/renderExtension';
import {memberContext, profileQuestion} from '../../fixtures/formFixtures';

const api = vi.hoisted(() => ({sendFormCode: vi.fn(), verifyFormCode: vi.fn()}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));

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

const fresh = {mode: 'required' as const, accept_account_verified: false};
const emailItem = profileQuestion('email', 'email', 'email', {
  label: 'Email', required: true, verification: fresh,
});
const click = async (name: string | RegExp) => {
  await act(async () => fireEvent.click(screen.getByRole('button', {name})));
};
const noAccountCalls = () => Object.values(auth).forEach((mock) => expect(mock).not.toHaveBeenCalled());

describe('fresh form verification for account contacts', () => {
  beforeEach(() => {
    api.sendFormCode.mockResolvedValue({detail: 'sent', challenge_id: 'form-1'});
    api.verifyFormCode.mockResolvedValue({verified: true, challenge_id: 'form-1', verification_token: 'token'});
    auth.requestContactEmailVerification.mockResolvedValue({message: 'sent'});
    auth.verifyContactEmailCode.mockResolvedValue({});
    auth.requestContactPhoneVerification.mockResolvedValue({message: 'sent', challenge_id: 'pc'});
    auth.verifyContactPhoneCode.mockResolvedValue({});
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('asks for a separate form code for a verified email, then drops the proof on a different choice', async () => {
    renderExtension({item: emailItem, member: memberContext()});
    expect(screen.queryByText('This email address is already verified.')).toBeNull();
    expect(errorOf()).toMatch(/new code for this form/);
    expect(api.sendFormCode).not.toHaveBeenCalled();
    await click('Send code');
    expect(api.sendFormCode).toHaveBeenCalledWith('feedback', {
      field_id: 'email', version_id: 'v1', destination: 'ada@ucmerced.edu', kind: 'email',
    });
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(api.verifyFormCode).toHaveBeenCalledWith('feedback', {
      field_id: 'email', version_id: 'v1', destination: 'ada@ucmerced.edu', challenge_id: 'form-1', code: '123456',
    });
    expect(answerOf()).toEqual({contact_id: 'e1', challenge_id: 'form-1', verification_token: 'token'});
    expect(errorOf()).toBe('');
    fireEvent.click(screen.getByRole('radio', {name: /ada@example\.com/}));
    expect(screen.queryByRole('button', {name: 'Send code'})).toBeNull();
    expect(screen.getByText(/ask for a separate code/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', {name: /ada@ucmerced\.edu/}));
    expect(answerOf()).toEqual({contact_id: 'e1'});
    expect(errorOf()).toMatch(/new code for this form/);
    noAccountCalls();
  });

  it('requires a new proof if a refreshed contact has a different destination', async () => {
    const view = renderExtension({item: emailItem, member: memberContext()});
    await click('Send code');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(errorOf()).toBe('');
    const member = memberContext();
    member.emails![0].address = 'other@ucmerced.edu';
    view.update({member});
    expect(answerOf()).toEqual({contact_id: 'e1'});
    expect(errorOf()).toMatch(/new code for this form/);
    expect(screen.getByRole('button', {name: 'Send code'})).toHaveAccessibleDescription(/other@ucmerced\.edu/);
  });

  it('verifies the selected account contact first and then asks for the separate code', async () => {
    renderExtension({item: emailItem, member: memberContext(), value: {contact_id: 'e2'}});
    await click('Verify ada@example.com');
    await click('Send code');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(auth.verifyContactEmailCode).toHaveBeenCalledWith('e2', '123456');
    expect(api.sendFormCode).not.toHaveBeenCalled();
    expect(errorOf()).toMatch(/new code for this form/);
    await click('Send code');
    expect(api.sendFormCode).toHaveBeenCalledWith('feedback', expect.objectContaining({destination: 'ada@example.com'}));
  });

  it('verifies a phone by national digits and accepts None for an optional field', async () => {
    api.verifyFormCode.mockResolvedValueOnce({verified: true, challenge_id: 'form-1'});
    const item = profileQuestion('phone', 'phone', 'phone', {verification: fresh});
    renderExtension({item, member: memberContext()});
    expect(screen.queryByRole('button', {name: /Add New/})).toBeNull();
    await click('Send code');
    expect(api.sendFormCode).toHaveBeenCalledWith('feedback', {
      field_id: 'phone', version_id: 'v1', kind: 'phone', destination: '2095550100',
    });
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    expect(answerOf()).toEqual({contact_id: 'p1', challenge_id: 'form-1'});
    expect(errorOf()).toBe('');
    fireEvent.click(screen.getByRole('radio', {name: 'None'}));
    expect(answerOf()).toEqual({contact_id: null});
    expect(errorOf()).toBe('');
    expect(screen.queryByRole('button', {name: 'Send code'})).toBeNull();
    noAccountCalls();
  });

  it('ignores a late form verification after changing the selected contact', async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.verifyFormCode.mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)));
    const member = memberContext();
    member.emails![1].verified = true;
    renderExtension({item: emailItem, member});
    await click('Send code');
    fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: '123456'}});
    await click('Verify');
    fireEvent.click(screen.getByRole('radio', {name: /ada@example\.com/}));
    await act(async () => finish({verified: true, challenge_id: 'form-1', verification_token: 'token'}));
    expect(answerOf()).toEqual({contact_id: 'e2'});
    expect(screen.getByRole('button', {name: 'Send code'})).toBeEnabled();
    expect(screen.queryByLabelText('Verification code')).toBeNull();
  });
});
