import {afterEach, describe, expect, it, vi} from 'vitest';
import {
  clearStash,
  readStash,
  stashableAnswers,
  stashKey,
  STASH_TTL_MS,
  writeStash,
} from '@/features/forms/components/state/session/stash';
import {profileQuestion, question} from '../../fixtures/formFixtures';

const verified = {mode: 'required' as const, accept_account_verified: true};
const items = [
  question('text', 'short_text'),
  question('mail', 'email', {verification: verified}),
  question('mail2', 'email', {verification: verified}),
  question('files', 'file_upload'),
  profileQuestion('org', 'organization', 'organization'),
  profileQuestion('pmail', 'email', 'email'),
];
const answers = {
  text: ' Hello ',
  mail: {value: 'a@b.co', challenge_id: 'c1', verification_token: 'secret'},
  mail2: 'odd' as never,
  files: ['u1'],
  org: null,
  pmail: {contact_id: 'e1'},
};

describe('sign-in stash', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
  });

  it('keeps typed answers only: no account values, uploads or proofs', () => {
    expect(stashableAnswers(items, answers)).toEqual({text: 'Hello', mail: {value: 'a@b.co'}, mail2: {value: ''}});
  });

  it('restores for the same principal, or the first member after an anonymous visitor', () => {
    writeStash('f', 'page:/a:1', 'member-1', items, answers, 1000);
    expect(readStash('f', 'page:/a:1', 'member-1', 2000)).toEqual({text: 'Hello', mail: {value: 'a@b.co'}, mail2: {value: ''}});
    expect(readStash('f', 'page:/a:1', 'member-2', 2000)).toBeNull();
    expect(readStash('f', 'page:/a:1', 'anonymous', 2000)).toBeNull();
    expect(readStash('f', 'page:/a:2', 'member-1', 2000)).toBeNull();
    writeStash('f', 'standalone', 'anonymous', items, answers, 1000);
    expect(readStash('f', 'standalone', 'member-9', 2000)).not.toBeNull();
    expect(readStash('f', 'standalone', 'anonymous', 2000)).not.toBeNull();
  });

  it('expires after 30 minutes and ignores clocks that went backwards', () => {
    writeStash('f', 'standalone', 'member-1', items, answers, 10_000);
    expect(readStash('f', 'standalone', 'member-1', 10_000 + STASH_TTL_MS)).not.toBeNull();
    expect(readStash('f', 'standalone', 'member-1', 10_001 + STASH_TTL_MS)).toBeNull();
    expect(readStash('f', 'standalone', 'member-1', 9_999)).toBeNull();
  });

  it('rejects malformed or mismatched entries', () => {
    const key = stashKey('f', 'standalone');
    for (const raw of ['not json', 'null', '{"formSlug":"f"}', JSON.stringify({formSlug: 'g', placementKey: 'standalone', principal: 'm', savedAt: 1, answers: {}})]) {
      sessionStorage.setItem(key, raw);
      expect(readStash('f', 'standalone', 'm', 2)).toBeNull();
    }
    expect(readStash('f', 'missing', 'm', 2)).toBeNull();
  });

  it('clears the entry', () => {
    writeStash('f', 'standalone', 'm', items, answers, 1);
    clearStash('f', 'standalone');
    expect(sessionStorage.getItem(stashKey('f', 'standalone'))).toBeNull();
  });

  it('survives blocked storage', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceeded');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    expect(() => writeStash('f', 'standalone', 'm', items, answers)).not.toThrow();
    expect(readStash('f', 'standalone', 'm')).toBeNull();
    expect(() => clearStash('f', 'standalone')).not.toThrow();
  });

  it('works without session storage at all', () => {
    vi.spyOn(window, 'sessionStorage', 'get').mockImplementation(() => {
      throw new Error('denied');
    });
    expect(() => writeStash('f', 'standalone', 'm', items, answers)).not.toThrow();
    expect(readStash('f', 'standalone', 'm')).toBeNull();
    expect(() => clearStash('f', 'standalone')).not.toThrow();
  });
});
