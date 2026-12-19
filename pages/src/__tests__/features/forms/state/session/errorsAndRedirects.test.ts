import {afterEach, describe, expect, it, vi} from 'vitest';
import {failureMessage, GENERIC_MESSAGE, NETWORK_MESSAGE, parseFormError} from '@/features/forms/components/state/session/errors';
import {followRedirect, resolveRedirect} from '@/features/forms/components/state/session/redirect';
import {apiError, networkError} from '../../fixtures/formFixtures';

describe('form API errors', () => {
  it('parses the error body defensively', () => {
    expect(
      parseFormError(
        apiError(409, {
          code: 'stale_version',
          detail: 'Changed.',
          version: {id: 'v2', number: '2'},
          response_id: 'r1',
          field_errors: {a: ['One.', '<b>x</b>', ''], b: 'Two.', c: 5},
        }),
      ),
    ).toEqual({
      status: 409,
      code: 'stale_version',
      detail: 'Changed.',
      fieldErrors: {a: ['One.'], b: ['Two.']},
      version: {id: 'v2', number: 2},
      responseId: 'r1',
    });
    expect(parseFormError(apiError(400, {field_errors: ['x'], version: {number: 1}, detail: 'x'.repeat(301)}))).toMatchObject({
      code: '',
      detail: '',
      fieldErrors: {},
      version: null,
      responseId: null,
    });
    expect(parseFormError(null)).toMatchObject({status: null, code: ''});
    expect(parseFormError({response: {status: 500, data: 'oops'}})).toMatchObject({status: 500, detail: ''});
    expect(parseFormError(apiError(409, {version: {id: 'v3', number: 'x'}})).version).toEqual({id: 'v3', number: 0});
  });

  it('chooses what to tell the visitor', () => {
    const message = (error: ReturnType<typeof apiError> | ReturnType<typeof networkError>) =>
      failureMessage(error, parseFormError(error));
    expect(message(networkError())).toBe(NETWORK_MESSAGE);
    expect(message(apiError(429, {detail: 'Slow down.'}))).toMatch(/try again/i);
    expect(message(apiError(403, {code: 'not_eligible', detail: 'Only students.'}))).toBe('Only students.');
    expect(message(apiError(403, {code: 'not_eligible'}))).toBe('Your account is not eligible to respond to this form.');
    expect(message(apiError(409, {code: 'already_submitted'}))).toBe('You have already submitted this form.');
    expect(message(apiError(400, {code: 'other', detail: 'Plain detail.'}))).toBe('Plain detail.');
    expect(message(apiError(500, {detail: 'Trace.'}))).toBe(GENERIC_MESSAGE);
    expect(message(apiError(400, {}))).toBe(GENERIC_MESSAGE);
  });
});

describe('confirmation redirects', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('accepts site paths and https URLs only', () => {
    expect(resolveRedirect(' /thanks?x=1 ')).toEqual({kind: 'internal', path: '/thanks?x=1'});
    expect(resolveRedirect('https://example.org/a b')).toEqual({kind: 'external', url: 'https://example.org/a%20b'});
    for (const unsafe of [null, 5, '', '//evil.com', '/\\evil.com', 'http://example.org', 'javascript:alert(1)', 'https://u:p@example.org', 'https://', 'nonsense']) {
      expect(resolveRedirect(unsafe)).toBeNull();
    }
  });

  it('navigates in the app or assigns the browser location', () => {
    const navigate = vi.fn();
    const assign = vi.fn();
    vi.stubGlobal('location', {...window.location, assign});
    expect(followRedirect('/done', navigate)).toBe(true);
    expect(navigate).toHaveBeenCalledWith('/done');
    expect(followRedirect('https://example.org/', navigate)).toBe(true);
    expect(assign).toHaveBeenCalledWith('https://example.org/');
    expect(followRedirect('ftp://x', navigate)).toBe(false);
  });
});
