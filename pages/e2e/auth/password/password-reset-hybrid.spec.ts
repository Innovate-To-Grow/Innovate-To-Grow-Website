// The forgot-password journey with the server offering the hybrid post-quantum key: in each real browser the lazy
// HPKE chunk loads, both password fields are sealed (`hpke1:`) under the hybrid key id, and the values open with the
// private half of the TEST key in hpke_xwing_vectors.json — the same key the backend interoperability test uses.
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';

import {Aes256Gcm, CipherSuite, HkdfSha384} from '@hpke/core';
import {XWing} from '@hpke/hybridkem-x-wing';

import {test, expect} from '../../helpers/fixtures';
import {mockPasswordResetFlow, mockPublicKey} from '../../helpers';

const vectors = JSON.parse(
  readFileSync(
    resolve(process.cwd(), '../src/apps/authn/tests/services/security/hybrid/hpke_xwing_vectors.json'),
    'utf8',
  ),
) as {key_id: string; info: string; public_key: string; xwing_seed: string};
const ALGORITHM = 'hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm';

const suite = new CipherSuite({kem: new XWing(), kdf: new HkdfSha384(), aead: new Aes256Gcm()});
const fromB64 = (value: string) => Uint8Array.from(Buffer.from(value, 'base64'));

const open = async (value: string): Promise<string> => {
  expect(value.startsWith('hpke1:')).toBe(true);
  const sealed = fromB64(value.slice('hpke1:'.length));
  const recipient = await suite.createRecipientContext({
    recipientKey: await suite.kem.deserializePrivateKey(fromB64(vectors.xwing_seed).buffer as ArrayBuffer),
    enc: sealed.slice(0, 1120).buffer,
    info: fromB64(vectors.info).buffer as ArrayBuffer,
  });
  return new TextDecoder().decode(await recipient.open(sealed.slice(1120).buffer));
};

test('new password is sealed with the hybrid post-quantum key', {tag: '@core'}, async ({page}) => {
  await mockPublicKey(page, {
    kem: {algorithm: ALGORITHM, public_key: vectors.public_key, key_id: vectors.key_id},
  });
  const {confirmPayloads} = await mockPasswordResetFlow(page, {verifyToken: 'reset-token-pqc'});
  const email = 'pqc-reset@example.com';

  await page.goto('/forgot-password', {waitUntil: 'domcontentloaded'});
  await page.getByLabel('Email').fill(email);
  await page.getByRole('button', {name: 'Send Reset Code'}).click();
  await expect(page).toHaveURL(/\/verify-email\?flow=reset/);
  await page.getByLabel('6-digit verification code').fill('654321');
  await page.getByRole('button', {name: 'Verify Code'}).click();
  await expect(page.getByText('Code verified. Set your new password below.')).toBeVisible();

  await page.getByLabel('New Password').fill('Quantum-Safe-Passw0rd!');
  await page.getByLabel('Confirm Password').fill('Quantum-Safe-Passw0rd!');
  await page.getByRole('button', {name: 'Reset Password'}).click();
  await expect(page.getByText('Password reset successful.')).toBeVisible();

  expect(confirmPayloads).toHaveLength(1);
  const confirm = confirmPayloads[0] as Record<string, string>;
  expect(confirm.key_id).toBe(vectors.key_id);
  expect(confirm.new_password).not.toBe(confirm.new_password_confirm); // a fresh encapsulation per field
  expect(await open(confirm.new_password)).toBe('Quantum-Safe-Passw0rd!');
  expect(await open(confirm.new_password_confirm)).toBe('Quantum-Safe-Passw0rd!');
});
