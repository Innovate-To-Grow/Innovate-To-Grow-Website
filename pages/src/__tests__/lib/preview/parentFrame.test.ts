import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

// The allowlist is frozen at module load, so each test stubs the env and then loads a fresh copy.
async function loadParentFrame(env: {admin?: string; api?: string; dev?: boolean} = {}) {
  vi.stubEnv('VITE_ADMIN_ORIGIN', env.admin ?? '');
  vi.stubEnv('VITE_API_BASE_URL', env.api ?? '');
  vi.stubEnv('DEV', env.dev ?? false);
  vi.resetModules();
  return import('@/lib/preview/parentFrame');
}

const setReferrer = (value: string) => {
  Object.defineProperty(document, 'referrer', {configurable: true, get: () => value});
};

const SELF = window.location.origin; // jsdom: http://localhost:3000

describe('preview parent-frame trust rules', () => {
  beforeEach(() => {
    setReferrer('');
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    setReferrer('');
    window.history.replaceState({}, '', '/');
  });

  describe('normalizeOrigin', () => {
    it.each([
      ['https://admin.example.com/admin/cms/?x=1', 'https://admin.example.com'],
      ['  http://localhost:8000/  ', 'http://localhost:8000'],
      ['HTTPS://Admin.Example.COM:443', 'https://admin.example.com'],
    ])('reduces %j to its origin', async (raw, expected) => {
      const {normalizeOrigin} = await loadParentFrame();
      expect(normalizeOrigin(raw)).toBe(expected);
    });

    it.each(['javascript:alert(1)', 'data:text/html,hi', 'file:///etc/passwd', 'not a url', '', 'null'])(
      'rejects %j',
      async (raw) => {
        const {normalizeOrigin} = await loadParentFrame();
        expect(normalizeOrigin(raw)).toBe('');
      },
    );
  });

  describe('isTrustedParentOrigin', () => {
    it('trusts the frame’s own origin and nothing else by default', async () => {
      const {isTrustedParentOrigin} = await loadParentFrame();

      expect(isTrustedParentOrigin(SELF)).toBe(true);
      expect(isTrustedParentOrigin('https://evil.example.com')).toBe(false);
      expect(isTrustedParentOrigin('null')).toBe(false);
      expect(isTrustedParentOrigin('')).toBe(false);
    });

    it('trusts every configured admin origin and the API origin', async () => {
      const {isTrustedParentOrigin} = await loadParentFrame({
        admin: 'https://admin.example.com, https://ops.example.com/path ,javascript:alert(1)',
        api: 'https://api.example.com/api',
      });

      expect(isTrustedParentOrigin('https://admin.example.com')).toBe(true);
      expect(isTrustedParentOrigin('https://ops.example.com')).toBe(true);
      expect(isTrustedParentOrigin('https://api.example.com')).toBe(true);
      // Same host but another scheme or port is a different origin.
      expect(isTrustedParentOrigin('http://admin.example.com')).toBe(false);
      expect(isTrustedParentOrigin('https://admin.example.com:8443')).toBe(false);
      expect(isTrustedParentOrigin('https://admin.example.com.evil.example')).toBe(false);
    });

    it('trusts another loopback port over http only in development', async () => {
      const dev = await loadParentFrame({dev: true});
      expect(dev.isTrustedParentOrigin('http://127.0.0.1:8000')).toBe(true);
      expect(dev.isTrustedParentOrigin('http://[::1]:8000')).toBe(true);
      expect(dev.isTrustedParentOrigin('https://localhost:8000')).toBe(false);
      expect(dev.isTrustedParentOrigin('http://192.168.1.10:8000')).toBe(false);

      const prod = await loadParentFrame({dev: false});
      expect(prod.isTrustedParentOrigin('http://127.0.0.1:8000')).toBe(false);
    });
  });

  describe('ready target origins', () => {
    it('announces to a trusted referrer only', async () => {
      setReferrer('https://admin.example.com/admin/cms/page/1/');
      const trusted = await loadParentFrame({admin: 'https://admin.example.com'});
      expect(trusted.getTrustedReferrerOrigin()).toBe('https://admin.example.com');
      expect(trusted.getInitialReadyTargetOrigins()).toEqual(['https://admin.example.com']);

      setReferrer('https://evil.example.com/');
      expect(trusted.getTrustedReferrerOrigin()).toBe('');
    });

    it('falls back to the configured parents when the referrer is missing or untrusted', async () => {
      setReferrer('https://evil.example.com/');
      const {getInitialReadyTargetOrigins} = await loadParentFrame({
        admin: 'https://admin.example.com',
        api: 'https://api.example.com',
      });

      expect(getInitialReadyTargetOrigins()).toEqual(['https://admin.example.com', 'https://api.example.com']);
    });

    it('falls back to its own origin when nothing is configured', async () => {
      const {getInitialReadyTargetOrigins} = await loadParentFrame();

      expect(getInitialReadyTargetOrigins()).toEqual([SELF]);
    });
  });

  describe('getExpectedPreviewNonce', () => {
    it('reads and trims the nonce from the query', async () => {
      const {getExpectedPreviewNonce} = await loadParentFrame();
      window.history.replaceState({}, '', '/_block-preview?nonce=%20abc123%20');
      expect(getExpectedPreviewNonce()).toBe('abc123');
    });

    it.each([
      ['missing', '/_block-preview'],
      ['blank', '/_block-preview?nonce=%20%20'],
      ['longer than 256 characters', `/_block-preview?nonce=${'n'.repeat(257)}`],
    ])('returns an empty nonce when it is %s', async (_label, path) => {
      const {getExpectedPreviewNonce} = await loadParentFrame();
      window.history.replaceState({}, '', path);
      expect(getExpectedPreviewNonce()).toBe('');
    });

    it('accepts a nonce of exactly 256 characters', async () => {
      const {getExpectedPreviewNonce} = await loadParentFrame();
      window.history.replaceState({}, '', `/_block-preview?nonce=${'n'.repeat(256)}`);
      expect(getExpectedPreviewNonce()).toBe('n'.repeat(256));
    });
  });
});
