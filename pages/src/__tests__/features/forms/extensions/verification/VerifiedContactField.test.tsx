import {act, cleanup, fireEvent, screen} from '@testing-library/react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {answerOf, errorOf, renderExtension} from '../../fixtures/renderExtension';
import {apiError, memberContext, networkError, question} from '../../fixtures/formFixtures';

const api = vi.hoisted(() => ({sendFormCode: vi.fn(), verifyFormCode: vi.fn()}));
vi.mock('@/features/forms/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/forms/api')>()),
  ...api,
}));

const required = {mode: 'required' as const, accept_account_verified: true};
const emailItem = (overrides = {}) => question('contact', 'email', {label: 'Contact', required: true, verification: required, ...overrides});
const type = (value: string) => fireEvent.change(screen.getByLabelText(/^Contact/), {target: {value}});
const enterCode = (code = '123456') => fireEvent.change(screen.getByLabelText('Verification code'), {target: {value: code}});
const click = async (name: string | RegExp) => {
  await act(async () => fireEvent.click(screen.getByRole('button', {name})));
};

describe('VerifiedContactField (form-scoped verification)', () => {
  beforeEach(() => {
    api.sendFormCode.mockResolvedValue({detail: 'sent', challenge_id: 'c1'});
    api.verifyFormCode.mockResolvedValue({verified: true, challenge_id: 'c1', verification_token: 'tok'});
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.useRealTimers();
  });

  it('lets a guest send a code, verify it and keep the proof in the answer', async () => {
    renderExtension({item: emailItem()});
    expect(screen.getByText('Verify this email address with a code before you submit.')).toBeInTheDocument();
    expect(errorOf()).toBe('This question is required.');
    type('Ada@Example.com');
    expect(errorOf()).toBe('Verify this email address with a code before you submit.');
    await click('Send code');
    expect(api.sendFormCode).toHaveBeenCalledWith('feedback', {version_id: 'v1', field_id: 'contact', destination: 'ada@example.com', kind: 'email'});
    expect(screen.getByText(/We sent a code to ada@example\.com\. The code expires in 10 minutes\./)).toBeInTheDocument();
    enterCode();
    await click('Verify');
    expect(api.verifyFormCode).toHaveBeenCalledWith('feedback', {
      version_id: 'v1',
      field_id: 'contact',
      destination: 'ada@example.com',
      challenge_id: 'c1',
      code: '123456',
    });
    expect(answerOf()).toEqual({value: 'Ada@Example.com', challenge_id: 'c1', verification_token: 'tok'});
    expect(screen.getByText('This email address is verified.')).toBeInTheDocument();
    expect(errorOf()).toBe('');
  });

  it('drops the proof and any pending code when the value is edited', async () => {
    renderExtension({item: emailItem()});
    type('ada@example.com');
    await click('Send code');
    type('ada@example.org');
    expect(screen.queryByLabelText('Verification code')).toBeNull();
    await click('Send code');
    enterCode();
    await click('Verify');
    type('grace@example.org');
    expect(answerOf()).toEqual({value: 'grace@example.org'});
    expect(screen.getByRole('button', {name: 'Send code'})).toBeEnabled();
  });

  it('keeps a wrong code retryable and offers a resend after the countdown', async () => {
    vi.useFakeTimers({shouldAdvanceTime: true});
    api.verifyFormCode.mockRejectedValueOnce(apiError(400, {detail: 'That code is not correct.'}));
    renderExtension({item: emailItem()});
    type('ada@example.com');
    await click('Send code');
    expect(screen.getByRole('button', {name: /Resend code \(\d+s\)/})).toBeDisabled();
    enterCode('111111');
    await click('Verify');
    expect(screen.getByRole('alert')).toHaveTextContent('That code is not correct.');
    await act(async () => vi.advanceTimersByTime(61_000));
    await click('Resend code');
    expect(api.sendFormCode).toHaveBeenCalledTimes(2);
    expect(screen.getByText('We sent a new code to ada@example.com. The code expires in 10 minutes.')).toBeInTheDocument();
    enterCode('222222');
    await click('Verify');
    expect(answerOf()).toMatchObject({challenge_id: 'c1'});
  });

  it('says when the code expired and needs a new one', async () => {
    vi.useFakeTimers({shouldAdvanceTime: true});
    renderExtension({item: emailItem()});
    type('ada@example.com');
    await click('Send code');
    await act(async () => vi.advanceTimersByTime(10 * 60 * 1000 + 1000));
    expect(screen.getByText('This code has expired. Send a new code.')).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Verify'})).toBeDisabled();
  });

  it('verifies with Enter in the code input, without submitting the form', async () => {
    api.verifyFormCode.mockResolvedValue({verified: true, challenge_id: 'c7'});
    renderExtension({item: question('contact', 'phone', {label: 'Contact', verification: required}), preview: true});
    type('2095550199');
    await click('Send code');
    enterCode();
    await act(async () => fireEvent.keyDown(screen.getByLabelText('Verification code'), {key: 'Enter'}));
    expect(answerOf()).toEqual({value: '2095550199', challenge_id: 'preview'});
  });

  it('cancels a code without changing the answer', async () => {
    renderExtension({item: emailItem()});
    type('ada@example.com');
    await click('Send code');
    await click('Cancel');
    expect(screen.queryByLabelText('Verification code')).toBeNull();
    expect(answerOf()).toEqual({value: 'ada@example.com'});
  });

  it('accepts a verified account email without a code when the question allows it', () => {
    renderExtension({item: emailItem(), member: memberContext()});
    type('ADA@ucmerced.edu');
    expect(screen.getByText('This email address is already verified.')).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'Send code'})).toBeNull();
    expect(errorOf()).toBe('');
    type('ada@example.com');
    expect(screen.getByRole('button', {name: 'Send code'})).toBeInTheDocument();
  });

  it('never sends a code for a blank optional question', () => {
    renderExtension({item: emailItem({required: false})});
    expect(screen.getByText('Optional. If you enter an email address, verify it with a code.')).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Send code'})).toBeDisabled();
    expect(errorOf()).toBe('');
    expect(api.sendFormCode).not.toHaveBeenCalled();
  });

  it('checks the value before sending and reports refused sends', async () => {
    renderExtension({item: emailItem()});
    type('not-an-email');
    await click('Send code');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a valid email address.');
    expect(api.sendFormCode).not.toHaveBeenCalled();
    type('ada@example.com');
    api.sendFormCode.mockRejectedValueOnce(apiError(429, {detail: 'Too many requests.', retry_after: 30}));
    await click('Send code');
    expect(screen.getByRole('alert')).toHaveTextContent(/./);
    api.sendFormCode.mockRejectedValueOnce(networkError());
    await click('Send code');
    expect(screen.getByRole('alert')).toHaveTextContent("We couldn't reach the server.");
  });

  it('verifies a phone number by its 10 digits; the proof has no token', async () => {
    api.verifyFormCode.mockResolvedValue({verified: true, challenge_id: 'c9'});
    renderExtension({item: question('contact', 'phone', {label: 'Contact', verification: required})});
    type('(209) 555-0199');
    await click('Send code');
    expect(api.sendFormCode).toHaveBeenCalledWith('feedback', expect.objectContaining({destination: '2095550199', kind: 'phone'}));
    expect(screen.getByText(/We sent a code to \(209\) 555-0199\./)).toBeInTheDocument();
    enterCode();
    await click('Verify');
    expect(answerOf()).toEqual({value: '(209) 555-0199', challenge_id: 'c9'});
    expect(screen.getByText('This phone number is verified.')).toBeInTheDocument();
  });

  it('simulates the whole flow in a preview without any request', async () => {
    renderExtension({item: emailItem(), preview: true, member: null});
    expect(screen.getByText('Preview: verification is simulated.')).toBeInTheDocument();
    type('ada@example.com');
    await click('Send code');
    expect(screen.getByText(/Preview: a code would be sent to ada@example\.com\./)).toBeInTheDocument();
    expect(screen.getByText('Preview: verification simulated. No code was sent; enter any 6 digits.')).toBeInTheDocument();
    enterCode('999999');
    await click('Verify');
    expect(answerOf()).toEqual({value: 'ada@example.com', challenge_id: 'preview', verification_token: 'preview'});
    expect(api.sendFormCode).not.toHaveBeenCalled();
    expect(api.verifyFormCode).not.toHaveBeenCalled();
  });

  it("drops a proof when someone else signs in or out", async () => {
    const view = renderExtension({item: emailItem(), memberId: null});
    type('ada@example.com');
    await click('Send code');
    enterCode();
    await click('Verify');
    expect(answerOf()).toMatchObject({challenge_id: 'c1'});
    view.update({memberId: 'member-2'});
    expect(answerOf()).toEqual({value: 'ada@example.com'});
  });
});
