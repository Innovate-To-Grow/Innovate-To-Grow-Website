// Seals the JS-side interoperability vectors with the browser's pinned HPKE libraries (@hpke/core +
// @hpke/hybridkem-x-wing, resolved from pages/node_modules). Called by generate_hpke_vectors.py; not a test.
//   node scripts/pqc/seal_vectors.mjs seal <public_key_b64> <info_b64> <plaintext>  -> base64(enc || ct)
//   node scripts/pqc/seal_vectors.mjs open <xwing_seed_b64> <info_b64> <sealed_b64> -> plaintext
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const require = createRequire(fileURLToPath(new URL('../../pages/package.json', import.meta.url)));
const {Aes256Gcm, CipherSuite, HkdfSha384} = require('@hpke/core');
const {XWing} = require('@hpke/hybridkem-x-wing');

const ENC_BYTES = 1120;
const suite = new CipherSuite({kem: new XWing(), kdf: new HkdfSha384(), aead: new Aes256Gcm()});
const b64 = (s) => new Uint8Array(Buffer.from(s, 'base64'));
const [mode, keyArg, infoArg, data] = process.argv.slice(2);
const info = b64(infoArg).buffer;

if (mode === 'seal') {
  const recipientPublicKey = await suite.kem.deserializePublicKey(b64(keyArg).buffer);
  const sender = await suite.createSenderContext({recipientPublicKey, info});
  const ct = new Uint8Array(await sender.seal(new TextEncoder().encode(data).buffer));
  process.stdout.write(Buffer.concat([Buffer.from(sender.enc), Buffer.from(ct)]).toString('base64'));
} else if (mode === 'open') {
  const recipientKey = await suite.kem.deserializePrivateKey(b64(keyArg).buffer);
  const sealed = b64(data);
  const recipient = await suite.createRecipientContext({
    recipientKey,
    enc: sealed.slice(0, ENC_BYTES).buffer,
    info,
  });
  process.stdout.write(new TextDecoder().decode(await recipient.open(sealed.slice(ENC_BYTES).buffer)));
} else {
  throw new Error(`unknown mode ${mode}`);
}
