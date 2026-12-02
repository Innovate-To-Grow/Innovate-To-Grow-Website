import {describe, expect, it} from 'vitest';

import {getAuthApiErrorMessage} from '@/features/auth/components/shared/apiErrors';
import {VerificationFlowError} from '@/features/auth/verification/types';

const FALLBACK = 'An unexpected error occurred. Please try again.';
const withBody = (data: unknown) => ({response: {status: 400, data}});

describe('getAuthApiErrorMessage', () => {
  it('shows the message of a verification flow error', () => {
    expect(getAuthApiErrorMessage(new VerificationFlowError('Complete the check first.'))).toBe(
      'Complete the check first.',
    );
  });

  it('does not show an unsafe verification flow message', () => {
    expect(getAuthApiErrorMessage(new VerificationFlowError('<b>boom</b>'))).toBe(FALLBACK);
  });

  it('prefers a safe detail string', () => {
    expect(getAuthApiErrorMessage(withBody({detail: 'Code expired.', email: ['ignored']}))).toBe('Code expired.');
  });

  it('never shows an HTML detail, even as the first field', () => {
    // Which safe message replaces it (the fallback or a later safe field) is not pinned here.
    const message = getAuthApiErrorMessage(withBody({detail: '<!DOCTYPE html><html></html>', email: ['Bad email.']}));
    expect(message).not.toMatch(/<|html/i);
    expect([FALLBACK, 'Bad email.']).toContain(message);
  });

  it('skips a non-string detail', () => {
    expect(getAuthApiErrorMessage(withBody({detail: {nested: true}}))).toBe(FALLBACK);
  });

  it('uses the first string of a field error list', () => {
    expect(getAuthApiErrorMessage(withBody({phone: ['Enter a valid number.', 'Second.']}))).toBe(
      'Enter a valid number.',
    );
  });

  it('uses a plain string field error', () => {
    expect(getAuthApiErrorMessage(withBody({code: 'invalid', non_field_errors: 'Try again later.'}))).toBe(
      'Try again later.',
    );
  });

  it('ignores metadata keys when picking the field to show', () => {
    expect(
      getAuthApiErrorMessage(withBody({code: 'x', request_id: 'r', challenge_id: 'c', retry_after: 30})),
    ).toBe(FALLBACK);
  });

  it.each([
    ['an empty list', {email: []}],
    ['a non-string first item', {email: [42]}],
    ['an over-long message', {email: ['x'.repeat(301)]}],
    ['an HTML message', {email: ['<script>alert(1)</script>']}],
    ['an empty body', {}],
  ])('falls back for %s', (_label, data) => {
    expect(getAuthApiErrorMessage(withBody(data))).toBe(FALLBACK);
  });

  it.each([
    ['null', null],
    ['a string', 'boom'],
    ['an Error without a response', new Error('Network Error')],
    ['a response without data', {response: {status: 500}}],
  ])('falls back for %s', (_label, err) => {
    expect(getAuthApiErrorMessage(err)).toBe(FALLBACK);
  });
});
