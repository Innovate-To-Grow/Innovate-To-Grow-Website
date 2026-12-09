import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';

import {describe, expect, it} from 'vitest';
import {Aes256Gcm, CipherSuite, HkdfSha384} from '@hpke/core';
import {XWing} from '@hpke/hybridkem-x-wing';

import {hpkeInfo, sealPasswords} from '@/lib/security/hybridCrypto';

// Cross-implementation gate, browser side. Fixture: scripts/pqc/generate_hpke_vectors.py (regenerate after any
// @hpke or cryptography upgrade). The backend suite opens the JS-sealed cases with the server's code.
interface Vectors {
  versions: Record<string, string>;
  key_id: string;
  info: string;
  public_key: string;
  xwing_seed: string;
  cases: {sealed_by: 'js' | 'python'; plaintext: string; sealed: string}[];
}

const root = resolve(process.cwd(), '..');
const vectors: Vectors = JSON.parse(
  readFileSync(resolve(root, 'src/apps/authn/tests/services/security/hybrid/hpke_xwing_vectors.json'), 'utf8'),
);
const installedVersion = (name: string): string =>
  JSON.parse(readFileSync(resolve(process.cwd(), 'node_modules', name, 'package.json'), 'utf8')).version;
const pinnedVersion = (name: string): string =>
  JSON.parse(readFileSync(resolve(process.cwd(), 'package.json'), 'utf8')).dependencies[name];

const suite = new CipherSuite({kem: new XWing(), kdf: new HkdfSha384(), aead: new Aes256Gcm()});
const fromB64 = (value: string) => Uint8Array.from(atob(value), (c) => c.charCodeAt(0));

const open = async (sealed: string): Promise<string> => {
  const recipientKey = await suite.kem.deserializePrivateKey(fromB64(vectors.xwing_seed).buffer as ArrayBuffer);
  const bytes = fromB64(sealed);
  const recipient = await suite.createRecipientContext({
    recipientKey,
    enc: bytes.slice(0, 1120).buffer,
    info: fromB64(vectors.info).buffer as ArrayBuffer,
  });
  return new TextDecoder().decode(await recipient.open(bytes.slice(1120).buffer));
};

describe('hybrid transport interoperability vectors', () => {
  it('were generated with the exact pinned browser libraries', () => {
    for (const name of ['@hpke/core', '@hpke/hybridkem-x-wing']) {
      expect(pinnedVersion(name)).toBe(vectors.versions[name]);
      expect(installedVersion(name)).toBe(vectors.versions[name]);
    }
  });

  it('use the info bytes this module builds', () => {
    expect(Array.from(hpkeInfo(vectors.key_id))).toEqual(Array.from(fromB64(vectors.info)));
  });

  it('open every Python-sealed case with the browser library', async () => {
    const pythonCases = vectors.cases.filter((c) => c.sealed_by === 'python');
    expect(pythonCases.length).toBeGreaterThanOrEqual(4);
    for (const c of pythonCases) {
      expect(await open(c.sealed)).toBe(c.plaintext);
    }
  });

  it('seal to the fixture key so that the same key opens it', async () => {
    const [sealed] = await sealPasswords(['round-trip-via-fixture'], vectors.public_key, vectors.key_id);
    expect(await open(sealed)).toBe('round-trip-via-fixture');
  });
});
