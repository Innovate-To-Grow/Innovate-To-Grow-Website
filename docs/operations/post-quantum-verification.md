# Post-quantum migration: verification and delivery

What was checked, how, and what it showed. Companion to the design and runbook in
[Post-quantum migration](../architecture/post-quantum-migration.md).

| Part | Scope | Status |
|---|---|---|
| 1 | Everything that does not depend on the API load-balancer change; the "before" baseline of the public hosts | Done 2026-12-09 |
| 2 | Live handshakes after the ALB policy change and the release deploy | **Pending** — waits for I2G / OIT to change the ALB policy and deploy |

**The API host (`api.i2g.ucmerced.edu`) is not post-quantum yet.** Until Part 2 is recorded, its key exchange is
classical (TLS 1.2, ECDHE P-256).

## 1. Public TLS baseline (before the ALB change)

Captured 2026-12-09 09:18 UTC from the development machine with OpenSSL 3.5.5 (the client offers
X25519MLKEM768 first). Output filtered to the handshake lines; nothing else removed.

| Host | Served by | Default client | TLS 1.2-only client | TLS 1.3-only client | PQ-only client (`-groups X25519MLKEM768`) |
|---|---|---|---|---|---|
| `i2g.ucmerced.edu` | Amplify / CloudFront | TLS 1.3, **X25519MLKEM768** | TLS 1.2, X25519 | TLS 1.3, X25519MLKEM768 | TLS 1.3, X25519MLKEM768 |
| `api.i2g.ucmerced.edu` | ALB `i2g-prod-backend-alb` | TLS 1.2, ECDHE **P-256** | TLS 1.2, ECDHE P-256 | **refused** (no TLS 1.3) | TLS 1.2, `AES128-GCM-SHA256` (**RSA key transport, no forward secrecy**) |
| `archive.i2g.ucmerced.edu` | same ALB | TLS 1.2, ECDHE P-256 | TLS 1.2, ECDHE P-256 | refused | TLS 1.2, `AES128-GCM-SHA256` |

Both ALB hostnames resolve to the same addresses (`archive` is a CNAME to
`i2g-prod-backend-alb-264483987.us-west-2.elb.amazonaws.com`), present different certificates through SNI on port
443 and behave identically. All certificates are ACM RSA-2048 and verify.

API host, default client:

```
$ openssl s_client -connect api.i2g.ucmerced.edu:443 -servername api.i2g.ucmerced.edu -brief </dev/null
CONNECTION ESTABLISHED
Protocol version: TLSv1.2
Ciphersuite: ECDHE-RSA-AES128-GCM-SHA256
Peer certificate: CN=api.i2g.ucmerced.edu
Verification: OK
Peer Temp Key: ECDH, prime256v1, 256 bits
```

API host, TLS 1.3 only (the server answers with a 7-byte alert):

```
$ openssl s_client -connect api.i2g.ucmerced.edu:443 -servername api.i2g.ucmerced.edu -tls1_3 </dev/null
...
SSL handshake has read 7 bytes and written 1489 bytes
New, (NONE), Cipher is (NONE)
```

API host, a client that offers only the hybrid group (the server falls back to RSA key transport):

```
$ openssl s_client -connect api.i2g.ucmerced.edu:443 -servername api.i2g.ucmerced.edu -brief -groups X25519MLKEM768 </dev/null
CONNECTION ESTABLISHED
Protocol version: TLSv1.2
Ciphersuite: AES128-GCM-SHA256
Peer certificate: CN=api.i2g.ucmerced.edu
Verification: OK
```

Frontend host, default client and classical-only client:

```
$ openssl s_client -connect i2g.ucmerced.edu:443 -servername i2g.ucmerced.edu -brief </dev/null
CONNECTION ESTABLISHED
Protocol version: TLSv1.3
Ciphersuite: TLS_AES_128_GCM_SHA256
Peer certificate: CN=i2g.ucmerced.edu
Verification: OK
Negotiated TLS1.3 group: X25519MLKEM768

$ openssl s_client -connect i2g.ucmerced.edu:443 -servername i2g.ucmerced.edu -brief -groups X25519:P-256 </dev/null
CONNECTION ESTABLISHED
Protocol version: TLSv1.3
Ciphersuite: TLS_AES_128_GCM_SHA256
Peer certificate: CN=i2g.ucmerced.edu
Verification: OK
Peer Temp Key: X25519, 253 bits
```

What else the API listener accepts today (one handshake per protocol / suite):

```
$ openssl s_client -connect api.i2g.ucmerced.edu:443 -servername api.i2g.ucmerced.edu -brief -tls1 -cipher 'DEFAULT:@SECLEVEL=0' </dev/null
Protocol version: TLSv1
Ciphersuite: ECDHE-RSA-AES128-SHA
$ ... -tls1_1 ...
Protocol version: TLSv1.1
Ciphersuite: ECDHE-RSA-AES128-SHA

TLS 1.2 suites accepted: ECDHE-RSA-AES128-GCM-SHA256, ECDHE-RSA-AES256-GCM-SHA384, ECDHE-RSA-AES128-SHA256,
ECDHE-RSA-AES128-SHA, AES128-GCM-SHA256, AES256-GCM-SHA384, AES128-SHA256, AES128-SHA, AES256-SHA
```

So the current policy still allows TLS 1.0 / 1.1 and RSA key-transport suites (no forward secrecy: a later
compromise of the certificate key, or a quantum computer breaking RSA, exposes recorded sessions). The recommended
`ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09` removes both (TLS 1.2 keeps only ECDHE-GCM suites). Clients that
speak only TLS 1.0 / 1.1 or support no ECDHE suite would stop connecting; every browser able to run the site
supports TLS 1.2 with ECDHE-GCM.

## 2. Outbound TLS from the backend image

Run in the backend's base image `python:3.14-slim-trixie`
(`sha256:38252129834048ebaf378a26f982717f92dc6328708291e8638eb3d9c5940e58`; Python 3.14.11, OpenSSL 3.5.10).

Does `ssl.create_default_context()` — what boto3, requests, smtplib and the Graph/SNS clients use — offer the
hybrid group? A local server that accepts **only** X25519MLKEM768 answers it; the control shows the server
really refuses a classical client:

```
--- control: classical-only client vs PQ-only server
error:0A000410:SSL routines:ssl3_read_bytes:ssl/tls alert handshake failure:...:SSL alert number 40
--- Python ssl.create_default_context() vs PQ-only server
handshake OK: TLSv1.3 TLS_AES_256_GCM_SHA384 -> Python offered X25519MLKEM768
```

What the services the backend calls choose (same OpenSSL defaults):

| Service | Protocol | Key exchange |
|---|---|---|
| `email.us-west-2.amazonaws.com` (SES), `sns`, `secretsmanager`, `bedrock-runtime`, `sts` (us-west-2) | TLS 1.3 | **X25519MLKEM768** |
| `oauth2.googleapis.com`, `gmail.googleapis.com`, `sheets.googleapis.com` | TLS 1.3 | **X25519MLKEM768** |
| `graph.microsoft.com`, `login.microsoftonline.com` | TLS 1.3 | ECDHE secp384r1 (classical — Microsoft's choice) |

No code change is needed for outbound TLS; Microsoft's endpoints are the remaining classical leg (see the
migration doc's "Remaining RSA / ECC" table). Not checked: RDS and Redis (VPC-internal, need production access).

## 3. Hybrid password transport, full stack

A real Django server (this branch, SQLite scratch database, `REQUIRE_ENCRYPTED_PASSWORDS = True`); the password is
sealed by the browser's pinned library (`scripts/pqc/seal_vectors.mjs` → `@hpke/core` 1.10.1 +
`@hpke/hybridkem-x-wing` 0.7.1) to the key the server advertised, then sent to the real `/authn/login/`.
Tokens are not printed.

```
===== AUTH_PASSWORD_ENCRYPTION=hybrid_preferred
GET /authn/public-key/ -> 200 fields: ['kem', 'key_id', 'public_key'] | kem: hpke-xwing-mlkem768-x25519-hkdf-sha384-aes-256-gcm
hybrid value: 1550 chars (1158 bytes sealed)
hybrid login, right password -> 200 ['access', 'message', 'next_step', 'refresh', 'requires_profile_completion', 'user']
hybrid login, wrong password -> 400 {'non_field_errors': ['Invalid credentials.']}
hybrid value under the RSA key id -> 400 {'password': ['Failed to decrypt secure field.']}
rsa value: 344 chars
RSA-OAEP login (hybrid_preferred) -> 200 ['access', 'message', 'next_step', 'refresh', 'requires_profile_completion', 'user']
plaintext login (REQUIRE_ENCRYPTED_PASSWORDS) -> 400 {'password': ['Encrypted password required.']}

===== AUTH_PASSWORD_ENCRYPTION=hybrid_only
(hybrid lines as above)
RSA-OAEP login (hybrid_only) -> 400 {'password': ['This sign-in method is no longer supported. Reload the page and try again.']}

===== AUTH_PASSWORD_ENCRYPTION=rsa
GET /authn/public-key/ -> 200 fields: ['key_id', 'public_key'] | kem: None
RSA-OAEP login (rsa) -> 200 ['access', 'message', 'next_step', 'refresh', 'requires_profile_completion', 'user']
```

The server's scheme log for the first run (one line per request; `client=other` because the script sends no
browser User-Agent):

```
password_transport scheme=hybrid path=/authn/login/ client=other
password_transport scheme=hybrid path=/authn/login/ client=other
password_transport scheme=hybrid path=/authn/login/ client=other
password_transport scheme=rsa path=/authn/login/ client=other
password_transport scheme=plaintext path=/authn/login/ client=other
```

Key tooling on the same database (prints counts and formats only):

```
stored formats:  RSA: [('87884dca', True, 'aes256gcm')]   hybrid: [('b6f3168e', True, 'aes256gcm')]
$ manage.py reencrypt_auth_private_keys --dry-run
authn.RSAKeypair: would rewrite 0, already aes256gcm or empty 1
authn.HybridKEMKeypair: would rewrite 0, already aes256gcm or empty 1
$ manage.py reencrypt_auth_private_keys --to fernet
authn.RSAKeypair: rewrote 1, already fernet or empty 0
authn.HybridKEMKeypair: rewrote 1, already fernet or empty 0
$ manage.py reencrypt_auth_private_keys
authn.RSAKeypair: rewrote 1, already aes256gcm or empty 0
authn.HybridKEMKeypair: rewrote 1, already aes256gcm or empty 0
```

## 4. Tests and gates (branch `feature/pqc-hybrid-password-envelope`)

| Check | Result |
|---|---|
| Backend, every app, PostgreSQL 16, CI `unit` settings | 12,868 tests OK |
| Frontend vitest with the coverage thresholds | 4,012 tests OK; 97.91 / 92.73 / 98.32 / 98.47 %; `lib/security/*` 100 % |
| Interoperability vectors (browser-sealed → server, server-sealed → browser, version pins) | OK in both suites |
| Playwright, real browsers: password and sign-in specs on Chromium, Firefox, WebKit | 57 OK |
| Playwright: hybrid sealing decrypted with the vector key, all 10 device projects | 10 OK |
| CLI suite | 305 OK |
| Ruff, Bandit 1.7.10 (baseline), ESLint, `tsc`, build, size limits, structure and quality checks, `makemigrations --check`, wiki link check | OK |
| gitleaks over every commit of the branch | no leaks |
| Each commit on its own (lint, affected backend suites, migrations) | OK |

## 5. Weekly probe

`scripts/pqc/probe_tls.py` in `debian:trixie-slim` (OpenSSL 3.5.10), as the workflow runs it, before the ALB change:

| Host | Protocol | Key exchange | Certificate | Classical-only client | Status |
|---|---|---|---|---|---|
| i2g.ucmerced.edu | TLSv1.3 | X25519MLKEM768 | verified | TLSv1.3 X25519 | OK |
| api.i2g.ucmerced.edu | TLSv1.2 | prime256v1 | verified | TLSv1.2 prime256v1 | **expected X25519MLKEM768** |

The workflow's first scheduled run after merge will open the tracking issue for the API host (and the archive host,
which the probe now also checks) until the ALB change; the next clean run closes it.

## 6. ALB change: scope and permissions

**What is known without AWS access:** one ALB, `i2g-prod-backend-alb` (us-west-2), serves `api.i2g.ucmerced.edu` and
`archive.i2g.ucmerced.edu` on port 443 with one TLS configuration and SNI certificates; port 80 answers plain HTTP
with a 301 to HTTPS; no TLS answered on 8443, 8080, 4443 or 9443. That is consistent with a single HTTPS:443
listener, but **an outside probe cannot prove there is no other secure listener** — list them before changing
anything.

AWS's rule (verbatim, [Update an HTTPS listener → Update the security policy → Compatibility](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/listener-update-certificates.html)):

> All secure listeners attached to the same load balancer must use compatible security policies. To migrate all
> secure listeners for a load balancer to security policies that are not compatible with the ones that are currently
> in use, remove all but one of the secure listeners, change the security policy of the secure listener, and then
> create additional secure listeners.
>
> - FIPS post-quantum TLS policies and FIPS policies - **Compatible**
> - Post-quantum TLS policies and FIPS or FIPS post-quantum TLS polices - **Compatible**
> - TLS polices (non-FIPS, non-post-quantum) and FIPS or FIPS post-quantum TLS policies - **Not Compatible**
> - TLS polices (non-FIPS, non-post-quantum) and post-quantum TLS policies - **Not Compatible**

(The spelling "polices" is AWS's.) If the inventory shows one secure listener, the change is one
`modify-listener` call; if it shows several, removing listeners interrupts their traffic and needs a plan first.

Read-only inventory (run by someone with access; changes nothing):

```bash
aws elbv2 describe-load-balancers --region us-west-2 --names i2g-prod-backend-alb \
  --query 'LoadBalancers[0].[LoadBalancerArn,DNSName]' --output text
aws elbv2 describe-listeners --region us-west-2 --load-balancer-arn <alb-arn> \
  --query 'Listeners[].{Port:Port,Protocol:Protocol,SslPolicy:SslPolicy,Arn:ListenerArn}' --output table
aws elbv2 describe-listener-certificates --region us-west-2 --listener-arn <each-https-listener-arn> \
  --query 'Certificates[].[CertificateArn,IsDefault]' --output table
aws elbv2 describe-rules --region us-west-2 --listener-arn <each-https-listener-arn> \
  --query 'Rules[].{Priority:Priority,Hosts:Conditions[?Field==`host-header`].Values|[]}' --output json
aws elbv2 describe-ssl-policies --region us-west-2 --names ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09
```

IAM actions to scope (Elastic Load Balancing v2):

- Inventory: `elasticloadbalancing:DescribeLoadBalancers`, `DescribeListeners`, `DescribeListenerCertificates`,
  `DescribeRules`, `DescribeSSLPolicies` (the Describe actions generally need `"Resource": "*"`; confirm in the
  Service Authorization Reference).
- Change and rollback: `elasticloadbalancing:ModifyListener` on the HTTPS listener ARN(s) only, e.g.
  `arn:aws:elasticloadbalancing:us-west-2:<account-id>:listener/app/i2g-prod-backend-alb/<lb-id>/<listener-id>`.
- Only if the inventory shows several secure listeners: `DeleteListener` / `CreateListener` (and
  `AddListenerCertificates` for the extra certificates) on that load balancer — plan this separately.

No AWS change has been made from this repository or this machine.

## 7. Part 2 (after the ALB change and deploy) — to be recorded

Run with OpenSSL 3.5+ and paste the output here:

```bash
for h in api.i2g.ucmerced.edu archive.i2g.ucmerced.edu i2g.ucmerced.edu; do
  openssl s_client -connect $h:443 -servername $h -brief </dev/null            # expect TLSv1.3 + X25519MLKEM768
  openssl s_client -connect $h:443 -servername $h -brief -tls1_2 </dev/null    # expect TLSv1.2 + ECDHE (classical)
  openssl s_client -connect $h:443 -servername $h -brief -groups X25519:P-256 </dev/null  # classical TLS 1.3 still works
done
```

Also after the deploy: `GET https://api.i2g.ucmerced.edu/authn/public-key/` contains `kem`; a browser sign-in logs
`scheme=hybrid` on `apps.authn.password_transport`; the Post-Quantum TLS Probe workflow (run by hand) closes its
issue; optionally run `reencrypt_auth_private_keys` once.

## 8. Still needs manual work

See [Post-quantum migration → Still needs manual work](../architecture/post-quantum-migration.md#still-needs-manual-work):
the ALB listener policy (API and archive), the SNS topic SignatureVersion, the production checks of Redis TLS, RDS
TLS and the archive image's OpenSSL, and the third parties (Microsoft Graph/Entra still classical for TLS key
exchange and RSA-only for signatures; Google RS256; AWS ACM RSA certificates). No HSMs or hardware devices are
involved.
