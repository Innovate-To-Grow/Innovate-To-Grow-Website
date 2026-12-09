import {beforeEach, describe, expect, it, vi} from 'vitest';

const mocks = vi.hoisted(() => ({
  post: vi.fn(),
  encrypt: vi.fn(),
  persist: vi.fn(),
}));

vi.mock('@/features/auth/api/session/client', () => ({
  authApi: {post: mocks.post},
}));

vi.mock('@/lib/security', () => ({
  encryptPasswordWithCurrentKey: mocks.encrypt,
  encryptPasswordsWithCurrentKey: async (passwords: string[]) => {
    const results: {encryptedPassword: string; keyId: string}[] = [];
    for (const password of passwords) results.push(await mocks.encrypt(password));
    return {encryptedPasswords: results.map((r) => r.encryptedPassword), keyId: results[0]?.keyId};
  },
  clearKeyCache: vi.fn(),
}));

vi.mock('@/features/auth/api/session/storage', () => ({
  persistAuthSession: mocks.persist,
  clearProfileCompletionRequired: vi.fn(),
}));

vi.mock('@/features/auth/verification', () => ({
  withVerifiedSend: ({execute}: {execute: (verification: object) => Promise<unknown>}) => execute({}),
}));

import {register, verifyRegistrationCode} from '@/features/auth/api/signin/flows';
import {forgetRegistrationToken, readRegistrationToken} from '@/features/auth/api/signin/registrationToken';

const registerAs = (email: string) => register(email, 'pw', 'pw', 'Ada', 'Example', 'Org');

describe('registration token', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    forgetRegistrationToken();
    localStorage.clear();
    mocks.encrypt.mockResolvedValue({encryptedPassword: 'enc-pw', keyId: 'key-1'});
  });

  it('sends the token /register/ returned with the code, then forgets it', async () => {
    mocks.post.mockResolvedValueOnce({data: {message: 'ok', next_step: 'verify_code', registration_token: 'tok-1'}});
    await registerAs('Ada@Example.org');

    mocks.post.mockResolvedValueOnce({data: {access: 'a', refresh: 'r'}});
    await verifyRegistrationCode('ada@example.org', '123456');

    expect(mocks.post).toHaveBeenLastCalledWith('/authn/register/verify-code/', {
      email: 'ada@example.org',
      code: '123456',
      registration_token: 'tok-1',
    });
    expect(readRegistrationToken('ada@example.org')).toBeUndefined();
  });

  it('keeps the token in localStorage so the emailed link in another tab can use it', async () => {
    mocks.post.mockResolvedValueOnce({data: {message: 'ok', next_step: 'verify_code', registration_token: 'tok-2'}});
    await registerAs('ada@example.org');

    expect(JSON.parse(localStorage.getItem('i2g-registration-token') ?? '{}')).toMatchObject({
      email: 'ada@example.org',
      token: 'tok-2',
    });
  });

  it('does not send a token that belongs to another address', async () => {
    mocks.post.mockResolvedValueOnce({data: {message: 'ok', next_step: 'verify_code', registration_token: 'tok-3'}});
    await registerAs('ada@example.org');

    mocks.post.mockResolvedValueOnce({data: {access: 'a', refresh: 'r'}});
    await verifyRegistrationCode('someone-else@example.org', '123456');

    expect(mocks.post).toHaveBeenLastCalledWith('/authn/register/verify-code/', {
      email: 'someone-else@example.org',
      code: '123456',
    });
  });

  it('ignores an expired stored token', () => {
    localStorage.setItem(
      'i2g-registration-token',
      JSON.stringify({email: 'ada@example.org', token: 'old', expires_at: Date.now() - 1}),
    );

    expect(readRegistrationToken('ada@example.org')).toBeUndefined();
  });

  it('ignores a malformed stored entry', () => {
    localStorage.setItem('i2g-registration-token', '{"email": 1}');

    expect(readRegistrationToken('ada@example.org')).toBeUndefined();
  });
});
