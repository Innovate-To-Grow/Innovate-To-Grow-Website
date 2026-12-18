import {beforeEach, describe, expect, it, vi} from 'vitest';

const mocks = vi.hoisted(() => ({
  post: vi.fn(),
  patch: vi.fn(),
  getStoredSession: vi.fn(),
  updateStoredUser: vi.fn(),
  withVerifiedSend: vi.fn(),
}));

vi.mock('@/features/auth/api/session/client', () => ({authApi: {post: mocks.post, patch: mocks.patch}}));
vi.mock('@/features/auth/api/session/storage', () => ({
  getStoredSession: mocks.getStoredSession,
  updateStoredUser: mocks.updateStoredUser,
}));
vi.mock('@/features/auth/verification', () => ({withVerifiedSend: mocks.withVerifiedSend}));

import {applyVerifiedProfileUpdate, requestStepUpCode, verifyStepUpCode} from '@/features/auth/api/account/stepUp';

describe('account step-up API', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getStoredSession.mockReturnValue({generation: 'generation-a'});
    mocks.withVerifiedSend.mockImplementation(async (options: {execute: (proof: object) => Promise<unknown>}) =>
      options.execute({verification_request_id: 'request-1', altcha: 'payload'}),
    );
  });

  it('sends the code to the chosen verified contact through the guarded, member-bound send', async () => {
    const sent = {detail: 'sent', challenge_id: 'c1', channel: 'sms', destination: '(•••) •••-0100'};
    mocks.post.mockResolvedValue({data: sent});

    await expect(requestStepUpCode({contact_kind: 'phone', contact_id: 'p1'})).resolves.toEqual(sent);
    expect(mocks.withVerifiedSend).toHaveBeenCalledWith(
      expect.objectContaining({
        operation: 'account_update.request_code',
        destinationKind: 'phone',
        destination: 'p1',
        extraChallenge: {contact_kind: 'phone', contact_id: 'p1'},
      }),
    );
    expect(mocks.post).toHaveBeenCalledWith('/authn/profile/step-up/request-code/', {
      contact_kind: 'phone',
      contact_id: 'p1',
      verification_request_id: 'request-1',
      altcha: 'payload',
    });
  });

  it('checks the code and returns the grant', async () => {
    const granted = {detail: 'ok', grant: 'grant-1', expires_at: '2026-12-18T12:00:00Z'};
    mocks.post.mockResolvedValue({data: granted});

    const target = {contact_kind: 'email' as const, contact_id: 'e1', challenge_id: 'c1', code: '123456'};
    await expect(verifyStepUpCode(target)).resolves.toEqual(granted);
    expect(mocks.post).toHaveBeenCalledWith('/authn/profile/step-up/verify-code/', target);
  });

  it('applies a verified update, refreshes the stored name and tells the other roots', async () => {
    const saved = {first_name: 'Grace', last_name: 'Hopper', title: 'Admiral'};
    mocks.patch.mockResolvedValue({data: saved});
    mocks.updateStoredUser.mockImplementation((update: (user: object) => object) => update({first_name: 'Ada', email: 'a@b.edu'}));
    const listener = vi.fn();
    window.addEventListener('i2g-auth-state-change', listener);

    const update = {grant: 'grant-1', changes: {first_name: 'Grace'}, expected: {first_name: 'Ada'}};
    await expect(applyVerifiedProfileUpdate(update)).resolves.toEqual(saved);

    expect(mocks.patch).toHaveBeenCalledWith('/authn/profile/verified-update/', update);
    expect(mocks.updateStoredUser).toHaveBeenCalledWith(expect.any(Function), 'generation-a');
    expect(mocks.updateStoredUser.mock.results[0].value).toEqual({first_name: 'Grace', last_name: 'Hopper', email: 'a@b.edu'});
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener('i2g-auth-state-change', listener);
  });

  it('does not touch the stored user without a session, or when it changed meanwhile', async () => {
    mocks.patch.mockResolvedValue({data: {first_name: 'Grace', last_name: 'Hopper'}});
    const listener = vi.fn();
    window.addEventListener('i2g-auth-state-change', listener);

    mocks.getStoredSession.mockReturnValue(null);
    await applyVerifiedProfileUpdate({grant: 'g', changes: {}, expected: {}});
    expect(mocks.updateStoredUser).not.toHaveBeenCalled();

    mocks.getStoredSession.mockReturnValue({generation: 'generation-b'});
    mocks.updateStoredUser.mockReturnValue(null);
    await applyVerifiedProfileUpdate({grant: 'g', changes: {}, expected: {}});
    expect(listener).not.toHaveBeenCalled();
    window.removeEventListener('i2g-auth-state-change', listener);
  });
});
