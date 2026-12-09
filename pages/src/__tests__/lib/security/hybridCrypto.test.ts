import {describe, expect, it} from 'vitest';
import {Aes256Gcm, CipherSuite, HkdfSha384} from '@hpke/core';
import {XWing} from '@hpke/hybridkem-x-wing';

import {HYBRID_ALGORITHM, hpkeInfo, sealPasswords} from '@/lib/security/hybridCrypto';

// The real pinned libraries, no mocks: seal with the module, open with an independent recipient context.
const suite = new CipherSuite({kem: new XWing(), kdf: new HkdfSha384(), aead: new Aes256Gcm()});
const toB64 = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes));
const fromB64 = (value: string) => Uint8Array.from(atob(value), (c) => c.charCodeAt(0));

const newRecipient = async () => {
  const pair = await suite.kem.generateKeyPair();
  const publicKey = new Uint8Array(await suite.kem.serializePublicKey(pair.publicKey));
  return {pair, publicKeyB64: toB64(publicKey)};
};

const open = async (privateKey: CryptoKey, sealed: string, keyId: string): Promise<string> => {
  const bytes = fromB64(sealed);
  const recipient = await suite.createRecipientContext({
    recipientKey: privateKey,
    enc: bytes.slice(0, 1120).buffer,
    info: hpkeInfo(keyId).buffer as ArrayBuffer,
  });
  return new TextDecoder().decode(await recipient.open(bytes.slice(1120).buffer));
};

describe('hybridCrypto (real @hpke libraries)', () => {
  it('names the suite the server expects', () => {
    expect(HYBRID_ALGORITHM).toBe('hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm');
  });

  it('builds info as label, a zero byte, then the key id', () => {
    const info = hpkeInfo('k1');
    expect(new TextDecoder().decode(info)).toBe('i2g/authn/password-transport/v1\u0000k1');
  });

  it('round-trips passwords with fresh encapsulations and the expected size', async () => {
    const {pair, publicKeyB64} = await newRecipient();
    const passwords = ['Correct-Horse-1', 'pässwörd-\u{1f510}', 'x'.repeat(300)];

    const sealed = await sealPasswords(passwords, publicKeyB64, 'kid');

    expect(sealed).toHaveLength(3);
    for (const [i, value] of sealed.entries()) {
      expect(await open(pair.privateKey, value, 'kid')).toBe(passwords[i]);
      expect(fromB64(value).byteLength).toBe(1120 + new TextEncoder().encode(passwords[i]).byteLength + 16);
    }
    const again = await sealPasswords([passwords[0]], publicKeyB64, 'kid');
    expect(again[0]).not.toBe(sealed[0]);
  });

  it('binds each ciphertext to its key id', async () => {
    const {pair, publicKeyB64} = await newRecipient();
    const [sealed] = await sealPasswords(['pw'], publicKeyB64, 'kid-a');
    await expect(open(pair.privateKey, sealed, 'kid-b')).rejects.toThrow();
  });

  it('refuses a public key of the wrong length', async () => {
    await expect(sealPasswords(['pw'], toB64(new Uint8Array(294)), 'kid')).rejects.toThrow(/length/);
  });
});
