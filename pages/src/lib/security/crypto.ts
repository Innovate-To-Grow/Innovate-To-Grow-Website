import { api } from '../api';

/** The hybrid post-quantum key the server advertises next to the RSA key (absent in RSA-only mode). */
export interface KemPublicKey {
  algorithm: string;
  public_key: string;
  key_id: string;
}

interface PublicKeyResponse {
  public_key: string;
  key_id: string;
  kem?: KemPublicKey;
}

interface PublicKeys {
  publicKey: string;
  keyId: string;
  kem?: KemPublicKey;
}

interface CachedKey extends PublicKeys {
  fetchedAt: number;
}

/** Label of a hybrid ciphertext on the wire; a value without it is RSA-OAEP. */
export const HYBRID_PREFIX = 'hpke1:';
// Kept in sync with ./hybridCrypto (not imported, so the HPKE library stays in its lazy chunk).
const HYBRID_ALGORITHM = 'hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm';

const KEY_CACHE_DURATION = 5 * 60 * 1000;
let cachedKey: CachedKey | null = null;
let inFlight: Promise<PublicKeys> | null = null;

const publicKeys = (key: CachedKey): PublicKeys =>
  key.kem ? { publicKey: key.publicKey, keyId: key.keyId, kem: key.kem } : { publicKey: key.publicKey, keyId: key.keyId };

export const fetchPublicKey = async (): Promise<PublicKeys> => {
  if (cachedKey && Date.now() - cachedKey.fetchedAt < KEY_CACHE_DURATION) {
    return publicKeys(cachedKey);
  }

  if (inFlight) return inFlight;

  inFlight = (async () => {
    try {
      const response = await api.get<PublicKeyResponse>('/authn/public-key/');
      cachedKey = {
        publicKey: response.data.public_key,
        keyId: response.data.key_id,
        ...(response.data.kem ? { kem: response.data.kem } : {}),
        fetchedAt: Date.now(),
      };
      return publicKeys(cachedKey);
    } finally {
      inFlight = null;
    }
  })();

  return inFlight;
};

export const clearKeyCache = (): void => {
  cachedKey = null;
};

const pemToPublicKey = async (pem: string): Promise<CryptoKey> => {
  const pemContents = pem
    .replace(/-----BEGIN PUBLIC KEY-----/, '')
    .replace(/-----END PUBLIC KEY-----/, '')
    .replace(/\s/g, '');

  const binaryDer = Uint8Array.from(atob(pemContents), c => c.charCodeAt(0));

  return await crypto.subtle.importKey(
    'spki',
    binaryDer.buffer,
    {
      name: 'RSA-OAEP',
      hash: 'SHA-256',
    },
    false,
    ['encrypt']
  );
};

export const encryptPassword = async (
  password: string,
  publicKeyPem: string
): Promise<string> => {
  const publicKey = await pemToPublicKey(publicKeyPem);

  const encoder = new TextEncoder();
  const passwordBytes = encoder.encode(password);

  const encryptedBuffer = await crypto.subtle.encrypt(
    {
      name: 'RSA-OAEP',
    },
    publicKey,
    passwordBytes
  );

  const encryptedBytes = new Uint8Array(encryptedBuffer);
  let binary = '';
  for (let i = 0; i < encryptedBytes.byteLength; i++) {
    binary += String.fromCharCode(encryptedBytes[i]);
  }
  return btoa(binary);
};

/** Seal with the hybrid key, or null when it is not advertised, unknown, or the library cannot run here. */
const sealHybrid = async (passwords: string[], kem: KemPublicKey | undefined): Promise<string[] | null> => {
  if (!kem || kem.algorithm !== HYBRID_ALGORITHM) return null;
  try {
    const { sealPasswords } = await import('./hybridCrypto');
    const sealed = await sealPasswords(passwords, kem.public_key, kem.key_id);
    return sealed.map((value) => HYBRID_PREFIX + value);
  } catch {
    return null; // RSA-OAEP fallback: the server logs which scheme each browser used
  }
};

/**
 * Encrypt several password fields of one request with ONE scheme and ONE key, so they share the `key_id` sent
 * beside them: the hybrid post-quantum key when the server offers it and this browser can use it, else RSA-OAEP.
 */
export const encryptPasswordsWithCurrentKey = async (
  passwords: string[]
): Promise<{ encryptedPasswords: string[]; keyId: string }> => {
  const { publicKey, keyId, kem } = await fetchPublicKey();
  const hybrid = await sealHybrid(passwords, kem);
  if (hybrid && kem) return { encryptedPasswords: hybrid, keyId: kem.key_id };
  const encryptedPasswords = await Promise.all(passwords.map((password) => encryptPassword(password, publicKey)));
  return { encryptedPasswords, keyId };
};

export const encryptPasswordWithCurrentKey = async (
  password: string
): Promise<{ encryptedPassword: string; keyId: string }> => {
  const { encryptedPasswords, keyId } = await encryptPasswordsWithCurrentKey([password]);
  return { encryptedPassword: encryptedPasswords[0], keyId };
};
