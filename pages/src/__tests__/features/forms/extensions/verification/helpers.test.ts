import {describe, expect, it, vi} from 'vitest';
import {VerificationFlowError} from '@/features/auth';
import {
  destinationOf,
  hasProof,
  knowsContacts,
  verificationError,
  verifiedAnswer,
  verifiedOnAccount,
} from '@/features/forms/components/verification/contactMatch';
import {keepEnterInside} from '@/features/forms/components/verification/inlineStep';
import {
  errorCode,
  errorStatus,
  GENERIC_ERROR,
  isCancelled,
  isSafeText,
  NETWORK_ERROR,
  requestErrorMessage,
  retryAt,
} from '@/features/forms/components/verification/requestErrors';
import {apiError, memberContext, question} from '../../fixtures/formFixtures';

const verified = {mode: 'required' as const, accept_account_verified: true};

describe('request error helpers', () => {
  it('accepts only short plain server text', () => {
    expect(isSafeText('Fine.')).toBe(true);
    expect(isSafeText('  ')).toBe(false);
    expect(isSafeText('<b>no</b>')).toBe(false);
    expect(isSafeText('x'.repeat(301))).toBe(false);
    expect(isSafeText(3)).toBe(false);
  });

  it('reads status, code and cancellation from any error shape', () => {
    expect(errorStatus(apiError(409))).toBe(409);
    expect(errorStatus(null)).toBeNull();
    expect(errorCode(apiError(409, {code: 'profile_conflict'}))).toBe('profile_conflict');
    expect(errorCode(apiError(409, {code: 4}))).toBe('');
    expect(errorCode(Object.assign(new Error('x'), {response: {data: 'text'}}))).toBe('');
    expect(isCancelled({code: 'ERR_CANCELED'})).toBe(true);
    expect(isCancelled({name: 'CanceledError'})).toBe(true);
    expect(isCancelled({name: 'AbortError'})).toBe(true);
    expect(isCancelled('nope')).toBe(false);
  });

  it('picks the message a visitor may read', () => {
    expect(requestErrorMessage(new VerificationFlowError('Complete the check first.'))).toBe('Complete the check first.');
    expect(requestErrorMessage(new Error('Network Error'))).toBe(NETWORK_ERROR);
    expect(requestErrorMessage(apiError(400, {detail: 'Bad.'}))).toBe('Bad.');
    expect(requestErrorMessage(apiError(400, {code: 'x', challenge_id: 'secret', field: ['First problem.']}))).toBe('First problem.');
    expect(requestErrorMessage(apiError(400, {field: 'Plain problem.'}))).toBe('Plain problem.');
    expect(requestErrorMessage(apiError(500, {detail: '<html>'}))).toBe(GENERIC_ERROR);
    expect(requestErrorMessage(Object.assign(new Error('x'), {response: {status: 500, data: 'oops'}}), 'Fallback.')).toBe('Fallback.');
    expect(requestErrorMessage(apiError(429, {detail: 'Slow down.'}))).toEqual(expect.any(String));
  });

  it('tells when a refused send may be retried', () => {
    expect(retryAt(apiError(400))).toBeNull();
    const limited = Object.assign(new Error('429'), {response: {status: 429, data: {}, headers: {'retry-after': '30'}}});
    expect(retryAt(limited, 1000)).toBe(31_000);
    const unknownWait = Object.assign(new Error('429'), {response: {status: 429, data: {}, headers: {}}});
    expect(retryAt(unknownWait, 1000)).toBeNull();
  });
});

describe('contact matching', () => {
  const email = question('q', 'email', {verification: verified});
  const phone = question('q', 'phone', {verification: verified});

  it('reads answers and destinations', () => {
    expect(verifiedAnswer('x')).toEqual({});
    expect(verifiedAnswer({value: 'a'})).toEqual({value: 'a'});
    expect(destinationOf(email, '  A@B.org ')).toBe('a@b.org');
    expect(destinationOf(phone, '(209) 555-0100')).toBe('2095550100');
    expect(destinationOf(phone, '  ')).toBeNull();
    expect(hasProof({value: 'a', challenge_id: ''})).toBe(false);
    expect(hasProof({value: 'a', challenge_id: 'c'})).toBe(true);
  });

  it('accepts verified account contacts only when the question allows it', () => {
    const member = memberContext();
    expect(verifiedOnAccount(email, 'ada@ucmerced.edu', member)).toBe(true);
    expect(verifiedOnAccount(email, 'ada@example.com', member)).toBe(false);
    expect(verifiedOnAccount(phone, '209-555-0100', member)).toBe(true);
    expect(verifiedOnAccount(phone, '', member)).toBe(false);
    expect(verifiedOnAccount({...email, verification: {mode: 'required', accept_account_verified: false}}, 'ada@ucmerced.edu', member)).toBe(false);
    expect(verifiedOnAccount(email, 'ada@ucmerced.edu', null)).toBe(false);
    expect(verifiedOnAccount(phone, '2095550100', memberContext({phones: undefined}))).toBe(false);
    expect(verifiedOnAccount(email, 'ada@ucmerced.edu', memberContext({emails: undefined}))).toBe(false);
  });

  it('asks for a proof, or leaves it to the server when the contacts are not known here', () => {
    expect(knowsContacts(phone, memberContext({phones: undefined}))).toBe(false);
    expect(knowsContacts(email, null)).toBe(false);
    expect(verificationError(email, {value: ''}, null)).toBeNull();
    expect(verificationError(email, {value: 'x@y.org', challenge_id: 'c'}, null)).toBeNull();
    expect(verificationError(email, {value: 'x@y.org'}, null)).toBe('Verify this email address with a code before you submit.');
    expect(verificationError(phone, {value: '2095550199'}, memberContext())).toBe('Verify this phone number with a code before you submit.');
    expect(verificationError(email, {value: 'x@y.org'}, memberContext({emails: undefined}))).toBeNull();
    expect(verificationError(email, {value: 4} as never, null)).toBeNull();
  });
});

describe('keepEnterInside', () => {
  it('runs the inline action on Enter instead of submitting the form', () => {
    const action = vi.fn();
    const preventDefault = vi.fn();
    keepEnterInside(action)({key: 'Enter', preventDefault, target: document.createElement('input')} as never);
    expect(action).toHaveBeenCalledTimes(1);
    expect(preventDefault).toHaveBeenCalledTimes(1);
    keepEnterInside(action)({key: 'a', preventDefault, target: document.createElement('input')} as never);
    keepEnterInside(action)({key: 'Enter', preventDefault, target: document.createElement('button')} as never);
    expect(action).toHaveBeenCalledTimes(1);
  });
});
