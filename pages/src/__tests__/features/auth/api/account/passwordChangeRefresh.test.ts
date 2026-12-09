import {beforeEach, describe, expect, it, vi} from 'vitest';

const mocks = vi.hoisted(() => ({
  post: vi.fn(),
  getRefreshToken: vi.fn(),
}));

vi.mock('@/features/auth/api/session/client', () => ({authApi: {post: mocks.post}}));
vi.mock('@/features/auth/api/session/storage', () => ({getRefreshToken: mocks.getRefreshToken}));
vi.mock('@/lib/security', () => ({
  encryptPasswordWithCurrentKey: vi.fn(async (value: string) => ({encryptedPassword: `enc:${value}`, keyId: 'k1'})),
  encryptPasswordsWithCurrentKey: vi.fn(async (values: string[]) => ({
    encryptedPasswords: values.map((value) => `enc:${value}`),
    keyId: 'k1',
  })),
}));
vi.mock('@/features/auth/verification', () => ({withVerifiedSend: vi.fn()}));

import {confirmPasswordChange} from '@/features/auth/api/account/accountFlows';

describe('confirmPasswordChange', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.post.mockResolvedValue({data: {message: 'ok'}});
  });

  it('names this browser session so the server keeps it while ending the others', async () => {
    mocks.getRefreshToken.mockReturnValue('refresh-a');
    await confirmPasswordChange('token', 'New-pass-1', 'New-pass-1');
    expect(mocks.post).toHaveBeenCalledWith(
      '/authn/change-password/confirm/',
      expect.objectContaining({refresh: 'refresh-a', verification_token: 'token'}),
    );
  });

  it('omits the field when there is no stored session', async () => {
    mocks.getRefreshToken.mockReturnValue(null);
    await confirmPasswordChange('token', 'New-pass-1', 'New-pass-1');
    expect(mocks.post.mock.calls[0][1]).not.toHaveProperty('refresh');
  });
});
