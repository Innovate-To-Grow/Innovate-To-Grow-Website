import {afterEach, describe, expect, it} from 'vitest';

import {
  captureAuthCallbackParams,
  clearAuthCallbackParams,
  readAuthCallbackParams,
} from '@/features/auth/api/navigation/callbackParams';

type MemoryWindow = Window & typeof globalThis & {__i2gCallbackHandoff?: Record<string, unknown>};

const memoryWindow = () => window as MemoryWindow;

describe('auth callback parameter handoff edge cases', () => {
  afterEach(() => {
    sessionStorage.clear();
    delete memoryWindow().__i2gCallbackHandoff;
    window.history.replaceState({}, '', '/');
  });

  it('neither captures nor scrubs a token on a page that is not an auth callback', () => {
    window.history.replaceState({}, '', '/projects?token=not-a-callback#token=frag');

    captureAuthCallbackParams();

    expect(window.location.pathname).toBe('/projects');
    expect(window.location.search).toBe('?token=not-a-callback');
    expect(window.location.hash).toBe('#token=frag');
    expect(sessionStorage.length).toBe(0);
  });

  it('stores nothing when a callback URL carries none of its fields', () => {
    window.history.replaceState({}, '', '/login-link?campaign=spring#section');

    captureAuthCallbackParams();

    expect(sessionStorage.getItem('i2g_callback_params:login-link')).toBeNull();
    expect(window.location.search).toBe('?campaign=spring');
    expect(window.location.hash).toBe('#section');
  });

  it('captures a "#?token=" fragment and drops the emptied fragment entirely', () => {
    window.history.replaceState({}, '', '/magic-login#?token=frag-secret');

    captureAuthCallbackParams();

    expect(window.location.href).not.toContain('frag-secret');
    expect(window.location.hash).toBe('');
    expect(readAuthCallbackParams('login-link', new URLSearchParams()).get('token')).toBe('frag-secret');
  });

  it('prefers the query value when a field is in both the query and the fragment, scrubbing both', () => {
    window.history.replaceState({}, '', '/ticket-login?token=from-query#token=from-fragment');

    captureAuthCallbackParams();

    expect(window.location.href).not.toContain('from-');
    expect(readAuthCallbackParams('login-link', new URLSearchParams()).get('token')).toBe('from-query');
  });

  it('captures only the fields of the email link and leaves unrelated query keys', () => {
    window.history.replaceState({}, '', '/email-auth-link?flow=auth&code=654321&utm=mail&token=other');

    captureAuthCallbackParams();

    expect(window.location.search).toBe('?utm=mail&token=other');
    const params = readAuthCallbackParams('email-auth-link', new URLSearchParams());
    expect(Object.fromEntries(params)).toEqual({flow: 'auth', code: '654321'});
  });

  it('reads a "#?" fragment and lets a stored value win over the fallback query', () => {
    sessionStorage.setItem(
      'i2g_callback_params:email-auth-link',
      JSON.stringify({capturedAt: Date.now(), params: {code: 'stored-code'}}),
    );
    window.history.replaceState({}, '', '/email-auth-link#?email=member%40example.com');

    const params = readAuthCallbackParams('email-auth-link', new URLSearchParams('code=query-code&flow=auth'));

    expect(Object.fromEntries(params)).toEqual({
      code: 'stored-code',
      flow: 'auth',
      email: 'member@example.com',
    });
  });

  it('ignores a fragment that is not key=value pairs', () => {
    window.history.replaceState({}, '', '/login-link#section');

    expect([...readAuthCallbackParams('login-link', new URLSearchParams()).keys()]).toEqual([]);
  });

  it('clears only its own route from the memory handoff', () => {
    memoryWindow().__i2gCallbackHandoff = {
      'login-link': {capturedAt: Date.now(), params: {token: 'a'}},
      'impersonate-login': {capturedAt: Date.now(), params: {token: 'b'}},
    };

    clearAuthCallbackParams('login-link');

    expect(readAuthCallbackParams('login-link', new URLSearchParams()).get('token')).toBeNull();
    expect(readAuthCallbackParams('impersonate-login', new URLSearchParams()).get('token')).toBe('b');
  });

  it('clears without a memory handoff present', () => {
    sessionStorage.setItem('i2g_callback_params:sms-link', JSON.stringify({capturedAt: Date.now(), params: {}}));

    clearAuthCallbackParams('sms-link');

    expect(sessionStorage.getItem('i2g_callback_params:sms-link')).toBeNull();
    expect(memoryWindow().__i2gCallbackHandoff).toBeUndefined();
  });
});
