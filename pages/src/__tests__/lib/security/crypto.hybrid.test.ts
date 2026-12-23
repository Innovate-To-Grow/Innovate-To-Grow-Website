import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  sealPasswords: vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  api: {get: mocks.get},
}));

vi.mock('@/lib/security/hybridCrypto', () => ({
  sealPasswords: mocks.sealPasswords,
}));

import {
  clearKeyCache,
  encryptPasswordWithCurrentKey,
  encryptPasswordsWithCurrentKey,
  fetchPublicKey,
  HYBRID_PREFIX,
} from '@/lib/security/crypto';

const FAKE_PEM = '-----BEGIN PUBLIC KEY-----\nMIIBfake\n-----END PUBLIC KEY-----';
const ALGORITHM = 'hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm';
const KEM = {algorithm: ALGORITHM, public_key: 'cHFj', key_id: 'kem-1'};

describe('hybrid password transport selection', () => {
  const subtleEncrypt = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    clearKeyCache();
    subtleEncrypt.mockResolvedValue(new Uint8Array([9, 9]).buffer);
    vi.stubGlobal('crypto', {
      subtle: {importKey: vi.fn().mockResolvedValue({type: 'public'}), encrypt: subtleEncrypt},
    });
  });

  afterEach(() => {
    clearKeyCache();
    vi.unstubAllGlobals();
  });

  it('caches the advertised hybrid key with the RSA key', async () => {
    mocks.get.mockResolvedValue({data: {public_key: FAKE_PEM, key_id: 'rsa-1', kem: KEM}});
    expect(await fetchPublicKey()).toEqual({publicKey: FAKE_PEM, keyId: 'rsa-1', kem: KEM});
    expect(await fetchPublicKey()).toEqual({publicKey: FAKE_PEM, keyId: 'rsa-1', kem: KEM});
    expect(mocks.get).toHaveBeenCalledTimes(1);
  });

  it('seals with the hybrid key and labels the value when the server offers it', async () => {
    mocks.get.mockResolvedValue({data: {public_key: FAKE_PEM, key_id: 'rsa-1', kem: KEM}});
    mocks.sealPasswords.mockResolvedValue(['c2VhbGVk']);

    const result = await encryptPasswordWithCurrentKey('hunter2');

    expect(mocks.sealPasswords).toHaveBeenCalledWith(['hunter2'], KEM.public_key, KEM.key_id);
    expect(result).toEqual({encryptedPassword: `${HYBRID_PREFIX}c2VhbGVk`, keyId: 'kem-1'});
    expect(subtleEncrypt).not.toHaveBeenCalled();
  });

  it('seals a password and its confirmation under one scheme and one key id', async () => {
    mocks.get.mockResolvedValue({data: {public_key: FAKE_PEM, key_id: 'rsa-1', kem: KEM}});
    mocks.sealPasswords.mockResolvedValue(['YQ==', 'Yg==']);

    const result = await encryptPasswordsWithCurrentKey(['pw', 'pw']);

    expect(mocks.sealPasswords).toHaveBeenCalledTimes(1);
    expect(result).toEqual({encryptedPasswords: ['hpke1:YQ==', 'hpke1:Yg=='], keyId: 'kem-1'});
  });

  it('uses RSA-OAEP when the server advertises no hybrid key (RSA-only mode)', async () => {
    mocks.get.mockResolvedValue({data: {public_key: FAKE_PEM, key_id: 'rsa-1'}});

    const result = await encryptPasswordsWithCurrentKey(['pw', 'pw2']);

    expect(mocks.sealPasswords).not.toHaveBeenCalled();
    expect(result).toEqual({encryptedPasswords: [btoa('\x09\x09'), btoa('\x09\x09')], keyId: 'rsa-1'});
  });

  it('uses RSA-OAEP for an algorithm this browser does not know', async () => {
    mocks.get.mockResolvedValue({
      data: {public_key: FAKE_PEM, key_id: 'rsa-1', kem: {...KEM, algorithm: 'hpke-future-kem'}},
    });

    const result = await encryptPasswordWithCurrentKey('pw');

    expect(mocks.sealPasswords).not.toHaveBeenCalled();
    expect(result.keyId).toBe('rsa-1');
  });

  it('falls back to RSA-OAEP for every field when the hybrid library fails', async () => {
    mocks.get.mockResolvedValue({data: {public_key: FAKE_PEM, key_id: 'rsa-1', kem: KEM}});
    mocks.sealPasswords.mockRejectedValue(new Error('no WebAssembly / old browser'));

    const result = await encryptPasswordsWithCurrentKey(['pw', 'pw']);

    expect(result.keyId).toBe('rsa-1');
    expect(result.encryptedPasswords.every((value) => !value.startsWith(HYBRID_PREFIX))).toBe(true);
    expect(subtleEncrypt).toHaveBeenCalledTimes(2);
  });
});
