import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

import {accessNeedsRefresh} from '@/features/auth/api/session/tokenRefresh';

const NOW_S = 1_800_000_000;

const base64Url = (value: string) => btoa(value).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const jwt = (payload: unknown) => `${base64Url('{"alg":"HS256"}')}.${base64Url(JSON.stringify(payload))}.sig`;

describe('accessNeedsRefresh', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW_S * 1000);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('keeps an access token that is valid for more than the 30 s margin', () => {
    expect(accessNeedsRefresh(jwt({exp: NOW_S + 31}))).toBe(false);
  });

  it.each([
    ['already expired', NOW_S - 1],
    ['expiring right now', NOW_S],
    ['expiring exactly at the 30 s margin', NOW_S + 30],
  ])('refreshes a token %s', (_label, exp) => {
    expect(accessNeedsRefresh(jwt({exp}))).toBe(true);
  });

  it('decodes base64url payloads that need "-"/"_" and padding', () => {
    // "~~~" encodes to "fn5-" in base64url, so the payload exercises the alphabet swap; its length forces padding.
    const token = jwt({exp: NOW_S + 3600, sub: '~~~?'});
    expect(token.split('.')[1]).toMatch(/[-_]/);
    expect(accessNeedsRefresh(token)).toBe(false);
  });

  it.each([
    ['without an exp claim', jwt({sub: 'member'})],
    ['with a string exp', jwt({exp: String(NOW_S + 3600)})],
    ['with a JSON null payload', jwt(null)],
    ['without a payload segment', 'only-a-header'],
    ['with an empty payload segment', 'header..sig'],
    ['with a payload that is not base64', 'header.%%%.sig'],
    ['with a payload that is not JSON', `header.${base64Url('not json')}.sig`],
    ['that is empty', ''],
  ])('treats a token %s as needing a refresh', (_label, token) => {
    expect(accessNeedsRefresh(token)).toBe(true);
  });
});
