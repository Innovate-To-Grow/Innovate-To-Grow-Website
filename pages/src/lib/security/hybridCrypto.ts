// Hybrid post-quantum password sealing: HPKE (RFC 9180) base mode with the X-Wing KEM (ML-KEM-768 + X25519),
// HKDF-SHA384 and AES-256-GCM, from the pinned @hpke/core + @hpke/hybridkem-x-wing. Loaded lazily by ./crypto so
// the library stays out of the main bundle; any failure here makes ./crypto fall back to RSA-OAEP.
// Wire format (must match src/apps/authn/services/security/hybrid/decryption.py): base64(enc || ciphertext),
// info = "i2g/authn/password-transport/v1" || 0x00 || key_id.
import {Aes256Gcm, CipherSuite, HkdfSha384} from '@hpke/core';
import {XWing} from '@hpke/hybridkem-x-wing';

export const HYBRID_ALGORITHM = 'hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm';
const INFO_LABEL = 'i2g/authn/password-transport/v1';
const PUBLIC_KEY_BYTES = 1216;

const suite = new CipherSuite({kem: new XWing(), kdf: new HkdfSha384(), aead: new Aes256Gcm()});

const fromBase64 = (value: string): Uint8Array => Uint8Array.from(atob(value), (c) => c.charCodeAt(0));

const toBase64 = (bytes: Uint8Array): string => {
  let binary = '';
  for (let i = 0; i < bytes.byteLength; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
};

export const hpkeInfo = (keyId: string): Uint8Array => {
  const label = new TextEncoder().encode(INFO_LABEL);
  const id = new TextEncoder().encode(keyId);
  const info = new Uint8Array(label.length + 1 + id.length);
  info.set(label, 0);
  info.set(id, label.length + 1); // the byte between them stays 0x00
  return info;
};

/** Seal each password to the hybrid public key; returns base64(enc || ciphertext) per password, in order. */
export const sealPasswords = async (
  passwords: string[],
  publicKeyB64: string,
  keyId: string,
): Promise<string[]> => {
  const raw = fromBase64(publicKeyB64);
  if (raw.byteLength !== PUBLIC_KEY_BYTES) throw new Error('Unexpected hybrid public key length');
  const recipientPublicKey = await suite.kem.deserializePublicKey(raw.buffer as ArrayBuffer);
  const info = hpkeInfo(keyId).buffer as ArrayBuffer;
  const sealed: string[] = [];
  for (const password of passwords) {
    // A fresh sender context (fresh encapsulation) per value: no two values share a key or nonce.
    const sender = await suite.createSenderContext({recipientPublicKey, info});
    const ciphertext = new Uint8Array(await sender.seal(new TextEncoder().encode(password).buffer as ArrayBuffer));
    const enc = new Uint8Array(sender.enc);
    const out = new Uint8Array(enc.byteLength + ciphertext.byteLength);
    out.set(enc, 0);
    out.set(ciphertext, enc.byteLength);
    sealed.push(toBase64(out));
  }
  return sealed;
};
