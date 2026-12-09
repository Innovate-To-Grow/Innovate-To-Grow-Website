# Post-quantum migration (RSA / ECC → hybrid PQC)

Status: branch `feature/pqc-hybrid-password-envelope` (2026-12). Nothing here is deployed until that branch is merged and
released; the load-balancer change is a manual step outside the repository. What was verified, with commands and
output, is in [Post-quantum verification](../operations/post-quantum-verification.md).

## Why

A large quantum computer would break RSA and elliptic-curve cryptography (ECDH, ECDSA, X25519). Data encrypted today
can be recorded now and decrypted later ("harvest now, decrypt later"), so anything that must stay secret for years
(passwords, session tokens, personal data) needs post-quantum key exchange **now**. Signatures only need replacing
before such a computer exists, and the post-quantum certificate ecosystem is not ready yet.

Principles followed:

- Key exchange / encryption → **hybrid** (classical + ML-KEM), never ML-KEM alone and never "RSA → ECC".
- Only mature libraries; no cryptographic primitive is implemented here.
- Every change keeps a classical fallback and a rollback switch.
- Symmetric crypto stays AES-256 (GCM); hashes SHA-256/SHA-384 — Grover's algorithm only halves their strength.

## What changed

| Area | Before | After |
|---|---|---|
| Password transport (browser → API) | RSA-2048 OAEP-SHA256 (Web Crypto) | **HPKE (RFC 9180) with the X-Wing KEM (ML-KEM-768 + X25519), HKDF-SHA384, AES-256-GCM**; RSA-OAEP kept as fallback |
| Private keys at rest (RSA and hybrid) | Fernet (AES-128-CBC + HMAC-SHA256) | **AES-256-GCM**, key = HKDF-SHA384(`SECRET_KEY`); Fernet still readable |
| SNS bounce webhooks | RSA PKCS#1 v1.5 with SHA-1 (v1) or SHA-256 (v2) | Unchanged by default; **opt-in switch** refuses SHA-1 (v1) |
| Frontend TLS (`i2g.ucmerced.edu`, Amplify/CloudFront) | Already TLS 1.3 + X25519MLKEM768 | Unchanged; now **monitored weekly** |
| API TLS (`api.i2g.ucmerced.edu`, ALB) | TLS 1.2 only, ECDHE P-256 | **Manual change required** — see [API load balancer](#api-load-balancer-manual) |

### Password transport v2

- `GET /authn/public-key/` keeps `public_key` / `key_id` (RSA) and adds
  `kem: {algorithm, public_key, key_id}` (absent when `AUTH_PASSWORD_ENCRYPTION=rsa`).
- Algorithm name: `hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm`. A browser that does not know the name uses RSA.
- Wire value of each password field: `hpke1:` + base64(`enc` (1,120 bytes) ‖ ciphertext ‖ 16-byte tag), sent with the
  hybrid `key_id`. HPKE base mode, single shot, a fresh encapsulation per field.
- HPKE `info` = `i2g/authn/password-transport/v1` ‖ `0x00` ‖ `key_id`: a ciphertext only opens with the key it names.
- A value without the `hpke1:` label takes the existing RSA-OAEP path unchanged. A password and its confirmation are
  always encrypted together under one scheme and one key.
- Server: `apps/authn/services/security/hybrid/` (keys, decryption, scheme log); browser: `pages/src/lib/security/`
  (`hybridCrypto.ts` is lazy-loaded, so the library is not in the main bundle).

`AUTH_PASSWORD_ENCRYPTION` (deploy-config key, default `hybrid_preferred`):

| Value | Advertises | Accepts |
|---|---|---|
| `rsa` | RSA only | RSA, and hybrid values made with a key still in its grace window |
| `hybrid_preferred` | RSA + hybrid | both |
| `hybrid_only` | RSA + hybrid | hybrid only (RSA ciphertexts get a 400) |

#### Size, latency, compatibility

| | RSA-OAEP | Hybrid HPKE |
|---|---|---|
| Public key (raw) | 294 B (SPKI) | 1,216 B |
| Ciphertext per field | 256 B | 1,120 B + password + 16 B (≈1.5 KB base64) |
| Server decrypt (measured) | ~0.3 ms, plus ~30–45 ms to parse the key on a cache miss | ~0.2 ms including rebuilding the key |
| Browser encrypt (measured in Node 24) | <1 ms (Web Crypto) | ~3 ms (pure-JS ML-KEM), plus a one-time lazy chunk download |

Every browser that can run the app keeps signing in: if the library cannot load or run, the browser silently uses RSA.

#### Libraries and their status

- **Server:** `cryptography` 50.x (OpenSSL 3.5) — `hpke.Suite(KEM.MLKEM768_X25519, KDF.HKDF_SHA384, AEAD.AES_256_GCM)`.
- **Browser:** Web Crypto has no ML-KEM in mainstream browsers, so: `@hpke/core` **1.10.1** and
  `@hpke/hybridkem-x-wing` **0.7.1**, pinned exactly; their dependencies `@hpke/common` 1.13.0 and `mlkem` 2.7.2 are
  pinned with `overrides` in `pages/package.json`.
- **Caveats (accepted 2026-12-09):** the browser packages are **pre-1.0**, X-Wing is an **IETF draft**
  (draft-connolly-cfrg-xwing-kem-06; HPKE KEM 0x647a), and we know of **no independent audit** of these packages.
  Mitigations: exact pins, RSA fallback, the scheme still protected by TLS, and the interoperability gate below.
- **Interoperability gate (CI):** `scripts/pqc/generate_hpke_vectors.py` seals test vectors with both implementations
  and checks each in both directions; `hpke_xwing_vectors.json` lives beside the backend test that opens the
  browser-sealed cases with the production code. The frontend test opens the Python-sealed cases and fails if the
  installed or pinned `@hpke` versions differ from the ones the vectors were made with. **After upgrading either
  library**: `cd pages && npm ci && cd .. && .venv/bin/python scripts/pqc/generate_hpke_vectors.py`, then commit.

### Monitoring the RSA fallback

Each sign-in or password request logs one line on `apps.authn.password_transport` (scheme, path, browser family and
major version; never the password, ciphertext, key id, IP or full User-Agent). CloudWatch Logs Insights on the backend
log group:

```
filter @message like /password_transport/
| parse @message "scheme=* path=* client=*" as scheme, path, client
| stats count(*) as requests by scheme, client
| sort requests desc
```

No sunset date is set. Consider `hybrid_only` only when `scheme=rsa` is close to zero over several weeks and the
remaining clients are known.

## Key management

Applies to both the RSA (`authn.RSAKeypair`) and hybrid (`authn.HybridKEMKeypair`) password-transport keys.

- **Generation:** on the server only, by `cryptography` (OpenSSL CSPRNG), when no active key exists or the active
  one is older than one day (checked on `GET /authn/public-key/`). Hybrid private key = ML-KEM-768 seed (64 bytes) ‖
  X25519 private key (32 bytes).
- **Storage:** the database row, private half encrypted at rest with AES-256-GCM (`aes256gcm:` prefix, key derived
  from `DJANGO_SECRET_KEY`, itself in Secrets Manager). Never in code, fixtures, logs, `.env` or commits. The admin is
  read-only and never shows a hybrid private key; the assistant/CLI write denylist covers both models; the
  re-encryption command prints counts only. (The key in `hpke_xwing_vectors.json` is a labelled TEST key derived from
  a public string; it protects nothing.)
- **Rotation:** automatic — a new row after 1 day; a retired key stays decryptable for 24 hours (browsers that fetched
  it just before rotation) and is deleted 48 hours after retirement by the worker's "Retired RSA key purge" and
  "Retired hybrid key purge" maintenance tasks.
- **Manual / emergency rotation:** Django admin → RSA Keypairs / Hybrid PQ Keypairs → select the active row →
  "Regenerate keys for selected keypairs" / "Rotate selected keypairs". A rotated or deactivated key stays usable for
  the 24-hour grace window; to withdraw a key immediately (suspected compromise), delete its row. The next public-key
  request creates a new key; browsers pick it up after their 5-minute key cache, or at once after a sign-in or
  registration fails with a decryption error.
- **`DJANGO_SECRET_KEY` rotation** makes the stored private keys undecryptable: deactivate both active keys right
  after the change (new ones are created on the next request) or keep the old secret available until then.
- **At-rest format change** (this release): after deploying, run once in production the way other one-off management
  commands are run there (for example a one-off ECS task from the current backend task definition, overriding the
  worker container's command; its entryPoint is `python`):

  ```bash
  manage.py reencrypt_auth_private_keys --dry-run --settings=config.settings.environments.production
  manage.py reencrypt_auth_private_keys --settings=config.settings.environments.production
  ```

  Skipping it is safe: Fernet rows stay readable and all rows are replaced within ~3 days by rotation and purge.

## API load balancer (manual)

Owner: I2G / OIT with AWS console or CLI access to the production account (not possible from this repository).

1. **Record the current policy** (needed for rollback):

   ```bash
   aws elbv2 describe-listeners --load-balancer-arn <alb-arn> \
     --query 'Listeners[?Protocol==`HTTPS`].[ListenerArn,Port,SslPolicy]' --output table
   ```

2. **Check every HTTPS listener on this ALB** (`i2g-prod-backend-alb`, which also serves
   `archive.i2g.ucmerced.edu`). AWS: "All secure listeners attached to the same load balancer must use compatible
   security policies", and non-FIPS, non-PQ policies are "Not Compatible" with PQ policies; with several secure
   listeners AWS's procedure removes all but one first. The read-only inventory commands and the IAM actions to scope
   are in [Post-quantum verification → ALB change](../operations/post-quantum-verification.md#6-alb-change-scope-and-permissions).
3. **Apply the policy AWS recommends**, `ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09` (TLS 1.3 + TLS 1.2; groups
   X25519MLKEM768, SecP256r1MLKEM768, SecP384r1MLKEM1024, x25519, secp256r1, secp384r1, secp521r1; it keeps the
   TLS 1.2 suite `ECDHE-RSA-AES128-GCM-SHA256` used today, so TLS 1.2-only clients still connect classically). It
   also **drops TLS 1.0 / 1.1 and the RSA key-transport and CBC suites** the listener accepts today (measured
   2026-12-09); clients that only speak those stop connecting:

   ```bash
   aws elbv2 modify-listener --listener-arn <https-listener-arn> \
     --ssl-policy ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09
   ```

   Console: EC2 → Load Balancers → the ALB → Listeners and rules → HTTPS:443 → Security → Edit secure listener
   settings → Security policy. AWS notes a policy update "can result in disruptions if the load balancer is handling
   a high volume of traffic": do it at a quiet time. If a FIPS policy is required, the counterpart is
   `ELBSecurityPolicy-TLS13-1-2-Res-FIPS-PQ-2025-09` (no plain x25519 group).
4. **Verify:** `openssl s_client -connect api.i2g.ucmerced.edu:443 -servername api.i2g.ucmerced.edu -brief </dev/null`
   (OpenSSL 3.5) must show `Protocol version: TLSv1.3` and `Negotiated TLS1.3 group: X25519MLKEM768`;
   with `-groups X25519:P-256` it must still connect. Or run the **Post-Quantum TLS Probe** workflow by hand.
5. **Rollback:** `aws elbv2 modify-listener --listener-arn <arn> --ssl-policy <policy recorded in step 1>` (for every
   listener changed in step 2). No deploy, no code change.

Hybrid key exchange happens on TLS 1.3 only; TLS 1.2 clients keep a classical key exchange. The certificate stays
an ACM RSA-2048 certificate (post-quantum certificates are not available in ACM or browsers yet).

The **Post-Quantum TLS Probe** workflow (`.github/workflows/pqc-tls-probe.yml`, Mondays 05:00 UTC) checks the frontend,
API and archive hosts with OpenSSL 3.5. A host that does not negotiate X25519MLKEM768, has an unverified certificate, or refuses a
classical-only client opens (or comments on) one issue; a clean run closes it. It never fails a build. It will open
that issue on its first run until step 3 is done.

## SNS SHA-1 switch

`SNS_REJECT_SIGNATURE_V1` (deploy-config key, default `false`). Before turning it on, make the SES notification topic
sign with SHA-256:

```bash
aws sns get-topic-attributes --topic-arn "$SES_SNS_TOPIC_ARN" --query 'Attributes.SignatureVersion'
aws sns set-topic-attributes --topic-arn "$SES_SNS_TOPIC_ARN" --attribute-name SignatureVersion --attribute-value 2
```

Turning it on with a SignatureVersion 1 topic refuses every bounce and complaint notification. This is classical
hardening: AWS chooses the RSA signature itself.

## Rollback

| Change | How to roll back | Notes |
|---|---|---|
| Hybrid password transport | deploy-config `AUTH_PASSWORD_ENCRYPTION=rsa`, redeploy | Browsers fall back to RSA on their next key fetch (≤5 min cache) |
| At-rest AES-256-GCM | 1. deploy-config `AUTH_KEY_AT_REST_ALGORITHM=fernet`, redeploy (new keys are written as Fernet); 2. `reencrypt_auth_private_keys --to fernet` (rewrites existing rows) | Order matters: re-encrypting first lets the running release write new `aes256gcm:` keys again. An older release reads `aes256gcm:` rows as plaintext, so every password sign-in fails until its key rotates |
| Whole release | The two at-rest steps above, then roll back by task definition | Migration `authn/0028` only adds a table; the older release ignores it |
| SNS switch | deploy-config `SNS_REJECT_SIGNATURE_V1=false` | — |
| ALB policy | step 5 above | — |

## Remaining RSA / ECC and the plan for each

| Use | Algorithm | Owner | Plan |
|---|---|---|---|
| Password transport fallback | RSA-2048 OAEP | us | Keep while the scheme log shows RSA traffic; then `hybrid_only`, later remove |
| Microsoft Graph client assertion (`core/services/email/graph/identity/certificate.py`) | PS256, RSA ≥2048 (prod cert 3072) | Microsoft Entra | Entra accepts RSA only. Keep; switch to ML-DSA when Entra supports it. The install minimum is 3072 bits (`GRAPH_CERTIFICATE_MIN_RSA_KEY_BITS`) |
| Gmail API service-account assertion | RS256 | Google | Google requires RS256. Option: keyless Workload Identity Federation removes our stored RSA key |
| SNS webhook signatures | RSA PKCS#1 v1.5 (SHA-1 / SHA-256) | AWS | Opt-in SHA-256 only (above); PQ signatures when AWS offers them |
| TLS certificates (both hosts) | ACM RSA-2048 | AWS / browsers | Move to ML-DSA certificates when ACM and browsers support them |
| TLS key exchange, API host | ECDHE P-256 (TLS 1.2) | I2G / OIT | [API load balancer](#api-load-balancer-manual) |
| Outbound TLS to Microsoft Graph / Entra | ECDHE secp384r1 chosen by Microsoft (our client offers X25519MLKEM768; Google and AWS endpoints negotiate it) | Microsoft | None on our side; re-check with the probe commands when Microsoft enables hybrid key exchange |
| TLS key exchange, archive host | ECDHE P-256 (TLS 1.2), same ALB as the API | I2G / OIT | Same change as the API listener |
| TLS to RDS / Redis (VPC-internal) | Unknown groups; Redis TLS unconfirmed | AWS | Pending a check with production access; AWS-side change |
| Archive image (`python:3.11-slim`) OpenSSL version | Unknown | us | Pending a check; outbound only |
| GitHub Actions OIDC tokens | RS256 (GitHub-signed) | GitHub | None possible |

## Still needs manual work

- API ALB security policy (and the archive's listener on the same ALB) — I2G / OIT.
- SNS topic `SignatureVersion` 2, then the switch — whoever owns the SES account.
- Production checks: Redis URL scheme (`rediss://`?), archive image OpenSSL version, RDS TLS groups.
- After deploy: the one-off `reencrypt_auth_private_keys` task (optional, see above).
- Third parties: Microsoft Entra and Google (signature algorithms), AWS ACM (certificates). No HSMs or hardware
  devices are involved.
