# Operations

Maintenance tasks, data management, and operational guidance for administrators.

## Maintenance mode

### Enabling

The `SiteMaintenanceControl` model (`src/apps/core/models/base/site_controls/maintenance.py`) controls maintenance mode:

1. In Django admin → Site Settings → Site Maintenance Control
2. Set `is_maintenance = True`
3. Optionally set a custom `message` and `bypass_password`
4. Save

### Behavior

- The `/health/` endpoint returns `{"maintenance": true}` in its response
- The frontend `HealthCheckProvider` detects this and shows the maintenance overlay
- The bypass password allows specific users to access the site during maintenance via `/maintenance/bypass/`

### Disabling

Set `is_maintenance = False` in the admin. The frontend polls every 10 seconds and will automatically recover.

## Database management

### Development reset

```bash
cd src && python manage.py resetdb --force
```

**Warning:** Destroys all data. Creates a fresh database with migrations applied and seeds a default admin user. Has safety guards — refuses to run against PostgreSQL in production-like settings.

### Migrations

```bash
cd src && python manage.py makemigrations    # Generate
cd src && python manage.py migrate           # Apply
```

**Critical rule:** Never edit a migration that has been merged to `main`. Create a new migration instead. The CI pipeline validates migrations against PostgreSQL to catch issues SQLite won't surface.

#### Event date-range rollout cleanup

Migration `event.0008_event_date_range_and_registration_status` uses an expand/contract rollout because ECS tasks run migrations while the previous task revision may still be serving traffic. Django removes `is_live` immediately, but its physical database column is temporarily retained with a `false` database default. `end_date` is required and range-validated by the new application state and forms, but existing values remain `NULL`, the physical column remains nullable, and the physical date-range constraint is deferred so an old task can finish an insert or move its single Event date safely.

After the new revision is fully deployed and every old task has drained, add a follow-up migration that backfills `end_date IS NULL` rows from `date`, materializes the `event_end_date_gte_start_date` check constraint, makes `end_date` physically `NOT NULL`, and drops the physical `is_live` column. Normalize invalid phone settings again before the contract step as a defensive check. Do not combine that contract step into the first rolling deployment.

#### Admin role rollout cleanup

`authn.0025_retire_member_admin_apps` retires `Member.admin_apps` the same way: the field is gone from Django's state,
but its physical column stays, with a database default of `[]`, so tasks of the previous release can still read and
write it during the rolling deploy and after an image rollback. **Follow-up (tracked):** once no task of a release
before the single Admin role can run, add a contract migration in `authn` that adds the field back to the state and
then removes it (as `event.0012` does for `is_live`), dropping the column. Do not combine it with the first
deployment. The release steps are in [Production → Single Admin role release](../deployment/production.md#single-admin-role-release).

## Service configuration

### Seeding skeleton configs

```bash
cd src && python manage.py seed_service_configs
```

Creates an empty active `EmailServiceConfig` row for backend defaults; it selects AWS SES until you choose SMTP or Microsoft Graph under Mail → Notification Delivery. SMTP credentials are entered there; the Microsoft Graph configuration and its certificate are managed on the Graph configuration's admin page and selected there. Neither is seeded from the environment. Create application AWS keys in Secrets Manager under `itg/backend/aws-credentials/`, then enter the secret ARN and AWS region in the AWS Credentials admin UI. Production stores no key values in the database. `AWS_SERVICE_CREDENTIALS_SECRET_ARN` can seed that reference; `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` seeding is supported only outside production. SMS origination and OTP settings remain service metadata.

### Verifying configs before deploy

```bash
cd src && python manage.py verify_service_configs --strict
```

Confirms the active `EmailServiceConfig` has a valid From address and that the provider it selects is structurally configured: an AWS credential reference for SES, an active `SMTPProviderConfig` for SMTP, an active `MicrosoftGraphProviderConfig` (tenant ID, client ID, an installed certificate that is valid now, and a mailbox scope that lets the sender mailbox and From address send) for Microsoft Graph, or an active `GmailApiProviderConfig` (an installed key, the From address on the account allow-list, and a passed access check for the installed key) for the Gmail API; it also warns `GRAPH_CERTIFICATE_EXPIRY_WARNING_DAYS` (default 60) days before the Graph certificate expires, and from `GRAPH_CERTIFICATE_EXPIRY_CRITICAL_DAYS` (default 14) days before it fails `--strict` while Graph is the selected provider. This does not prove that Secrets Manager or provider calls succeed. Providers that are not selected only produce warnings, and `MicrosoftGraphProviderConfig` is reported only when Graph is selected or configured. The Graph and Gmail API checks read the stored settings and contact neither Microsoft nor Google (the Gmail API's own access check is **Run access check** on its configuration page, or `python manage.py verify_gmail_access`); the access check (**Run access check** on the Graph configuration's page, or `python manage.py verify_graph_access`, against the designated deny mailbox) proves the credentials, the mailbox restriction and the token's roles against Microsoft and records the evidence that production's go-live gate requires; **Send test** on each method's card under Broadcast Delivery → Email Sending Method proves delivery through that method ([Microsoft Graph email](../integrations/messaging/microsoft-graph-email.md)). Add `--require-sms`, `--require-google`, or `--require-aws` to harden the check before removing env vars or rotating secrets.

### Managing via admin

Configuration models are available in Django admin:

| Model | Admin area | Purpose |
|-------|------------|---------|
| `AWSCredentialConfig` | Site Settings | Shared AWS Secrets Manager reference, region, SMS origination number, and OTP template for SES, SMS, and Bedrock |
| `EmailServiceConfig` | Mail → Notification Delivery | Sender identity and the selected email provider (AWS SES, SMTP, Microsoft Graph or the Gmail API), switched with **Use for email** under Broadcast Delivery → **Email Sending Method** or **Provider** on the edit page |
| `DeliveryRatePolicy` | Mail → Delivery Rates | One row per delivery channel (email providers, SMS, inbox reading): the Smart rate switch, the manual rate and the provider limits, seeded from `DELIVERY_RATES`; an Admin can lower a documented limit, never raise it |
| `SMTPProviderConfig` | Mail → Notification Delivery, or Site Settings → Service Credentials → SMTP | SMTP host, port, TLS/SSL, optional authentication, and timeout |
| `MicrosoftGraphProviderConfig` | Site Settings → Service Credentials → Microsoft Graph (`/admin/core/microsoftgraphproviderconfig/`; shown read-only under Mail → Notification Delivery) | Entra tenant ID, client ID and optional sender mailbox for Microsoft Graph (its rate is on Mail → Delivery Rates), plus the installed certificates (`MicrosoftGraphCertificate`: public data and the pinned credential-store version; the private key is in AWS Secrets Manager in production, never the database); its **mailbox scope** (mailboxes and permission levels, `MicrosoftGraphMailboxScope`) is edited on the same page (the Service Credentials tab bar also lists **Graph Access Checks**, the access-check history); certificates are installed, rolled back and removed there by an Admin, who also runs the access check |
| `GmailApiProviderConfig` | Site Settings → Service Credentials → Gmail API (`/admin/core/gmailapiproviderconfig/`; shown read-only under Mail → Notification Delivery) | The Gmail API service account's public facts (key ID, service account, numeric client ID, project) and the pinned credential-store version of its key (the key is in AWS Secrets Manager in production, never the database), the **account allow-list** (`GmailApiSubject`, edited on the same page), the access-check evidence, and what to do with mail that carries a sign-in code or link. Install key, Remove key and Run access check are on the same page ([Gmail API email](../integrations/messaging/gmail-api-email.md)) |
| `MicrosoftGraphAccessCheck` | Site Settings → Service Credentials → Graph Access Checks (`/admin/core/microsoftgraphaccesscheck/`, read-only; also linked from the Graph certificate panel) | One row per Microsoft Graph access check (**Run access check** or `verify_graph_access`): the certificate, the deny mailbox, every probe line, the token's roles and the verdict. Production's go-live gate reads the latest one for the current certificate. A Graph configuration with recorded checks cannot be deleted |
| `GoogleCredentialConfig` | Site Settings | Google service-account JSON |
| `GmailAccessAccount` | Site Settings → Service Credentials → Gmail IMAP (Template Import) | Gmail IMAP import account (not the Gmail API sender) |
| `MemberSheetSyncConfig` | Members & Auth | Member-to-Sheets selection |
| `CurrentProjectSchedule` | Events | Published current-project schedule/source |
| `PastProjectsSheetConfig` | Projects | Past-project Sheets source |
| `SystemIntelligenceConfig` | System Intelligence | Bedrock and public-assistant behavior, including the per-visitor/member and global token limits that bound assistant and AI-search spend ([sizing](../integrations/limits/assistant-limits.md#sizing-the-global-limit)) |
| `SiteMaintenanceControl` | Site Settings | Maintenance mode toggle |

The selector models permit only one active/enabled row in their scope; saving a replacement demotes the previous row. `SiteMaintenanceControl` is a separate true singleton stored at primary key `1`.

### Active configuration recovery

Active selection is fail-closed. Runtime `load()` methods never fall back to an inactive row:

- AWS, email, SMTP, Microsoft Graph, Gmail API, Google, Gmail, system-intelligence, current-schedule, and past-project selectors permit at most one active row.
- Member Sheet Sync permits at most one enabled row.
- RSA permits at most one active row per key name.
- AWS, SMTP, Microsoft Graph, Gmail API, Google, and Gmail loaders return an unsaved, unconfigured default; Email returns unsaved sender defaults; Member Sheet Sync returns an unsaved disabled default; System Intelligence returns unsaved defaults; schedule/project loaders return `None`.
- An unexpected duplicate raises instead of letting `.load()` choose a row. The database constraints should make that state impossible after the invariant migrations.

Check active-row counts without printing credentials:

```bash
cd src
python manage.py shell -c "from apps.core.models import AWSCredentialConfig as A, EmailServiceConfig as E, GoogleCredentialConfig as G, GmailAccessAccount as M, SMTPProviderConfig as S, MicrosoftGraphProviderConfig as H, GmailApiProviderConfig as J; print({'aws': A.objects.filter(is_active=True).count(), 'email': E.objects.filter(is_active=True).count(), 'smtp': S.objects.filter(is_active=True).count(), 'graph': H.objects.filter(is_active=True).count(), 'gmail_api': J.objects.filter(is_active=True).count(), 'google': G.objects.filter(is_active=True).count(), 'gmail': M.objects.filter(is_active=True).count()})"
python manage.py shell -c "from apps.authn.models import MemberSheetSyncConfig as M, RSAKeypair as R; print({'member_sync': M.objects.filter(is_enabled=True).count(), 'auth_rsa': R.objects.filter(name='auth-encryption', is_active=True).count()})"
python manage.py shell -c "from apps.event.models import CurrentProjectSchedule as E; from apps.projects.models import PastProjectsSheetConfig as P; from apps.system_intelligence.models import SystemIntelligenceConfig as S; print({'schedule': E.objects.filter(is_active=True).count(), 'past_projects': P.objects.filter(is_active=True).count(), 'system_intelligence': S.objects.filter(is_active=True).count()})"
```

Every value must be `0` or `1`. A required service showing `0` is an explicit outage/configuration state, not permission to use an old row. In Django admin, inspect the inactive records, select the intended row, mark it active/enabled, and save normally; model save logic deactivates the previous row transactionally. Do not use bulk SQL to bypass model logic.

Then verify the services required by this environment:

```bash
python manage.py verify_service_configs --strict --require-aws --require-sms --require-google
```

If an invariant migration kept the wrong deterministic winner, reactivate the intended row through the admin after the migration finishes. Do not fake or reverse the constraint migration as a configuration-recovery technique.

## Authentication incident and handoff runbook

### Migration verification

The current security/configuration rollout must preserve these app-local dependency chains:

| App | Ordering |
|-----|----------|
| `authn` | `0015` → `0016` → `0017_auth_security_invariants` |
| `core` | `0027_backgroundjob` → `0028_active_config_invariants` → `0029_deliveryratelimit` |
| `event` | `0009_registration_sheet_sync_audit` → `0010_active_schedule_invariant` |
| `projects` | `0007_project_resource_admin_names` → `0009_active_sheet_config_invariant` |
| `system_intelligence` | `0005_active_config_invariant` → `0006_public_assistant_input_limits` |

Inspect the graph and plan first:

```bash
cd src
python manage.py showmigrations authn core event projects system_intelligence
python manage.py migrate --plan
```

For PostgreSQL, run the migration through the advisory-lock command:

```bash
python manage.py migrate_locked --noinput --lock-timeout-seconds 600
python manage.py migrate_locked --check --lock-timeout-seconds 60
```

`migrate_locked` refuses non-PostgreSQL databases. It waits up to the configured timeout for the repository-specific session advisory lock and exits without migrating if it cannot acquire it.

### Session/bootstrap failures

`GET /authn/session/` is the authoritative authenticated profile bootstrap. Expected triage:

| Result | Meaning | Recovery |
|--------|---------|----------|
| `200` | JWT is valid; response contains current profile state and next step | Do not replace it with stale browser profile data |
| First `401`, then `200` | Access token expired and the client refreshed successfully | Expected |
| Repeated `401` | Refresh is missing, rejected, blacklisted, or belongs to an obsolete local generation | Sign in again; do not copy tokens between accounts/tabs |
| `5xx` | Backend/database/profile serialization failure | Check application logs and database readiness; a client retry must not overwrite a newer session generation |

The endpoint itself never issues tokens. Token rotation remains the responsibility of `/authn/refresh/`.

### SMS challenge failures

SMS request endpoints need an explicitly active, configured AWS record to send. Verification of a code that was already sent uses only `PhoneVerificationChallenge`; it does not make an AWS call.

Inspect recent challenge metadata without displaying phone numbers or code hashes:

```bash
python manage.py shell -c "from apps.authn.models import PhoneVerificationChallenge as C; print(list(C.objects.order_by('-created_at').values('id', 'purpose', 'status', 'attempts', 'max_attempts', 'expires_at', 'sent_at', 'consumed_at')[:20]))"
```

A `phone_auth` row that is `pending` with no `sent_at` is a **withheld** code: a sign-in request for a number saved
on an account but not verified. No SMS went out and none will (the log line is `Phone verification withheld, nothing
sent`); its send request still reads `provider_accepted`, so that its public status matches a real send. The member
verifies the number from the account page, or staff use **Verify by SMS code** (see
[Member & Mail Tools](member-and-mail-tools.md#phone-numbers-and-sms-sign-in)).

The supported purposes are `phone_auth`, `contact_phone_verify`,
`password_reset`, `password_change`, and `event_registration`. A successful
verification changes exactly one matching row from `pending` to `consumed`.
Wrong attempts persist; five attempts or expiry changes the row to `expired`.
A new request for the same phone and purpose/context expires the prior pending
row before creating another.

When verification fails:

1. Confirm the caller returned the `challenge_id` from the matching request and did not mix purposes or browser tabs.
2. Check status, expiry, and attempt count. Do not reset a used/expired row or try to recover the hashed OTP.
3. Issue a new request and use its new ID. Phone-only lookup is a one-release compatibility path, not an operator recovery mechanism.
4. If requesting the replacement returns `503`, run `verify_service_configs --strict --require-aws --require-sms` and repair the active AWS config.

Password-reset request responses always contain a `challenge_id`; email and unknown identifiers receive a decoy UUID to preserve the enumeration-safe response shape. Do not infer account existence from that field.

### Password encryption failures (RSA and hybrid)

List auth key metadata without exposing private key material:

```bash
python manage.py shell -c "from apps.authn.models import RSAKeypair as R; print(list(R.objects.filter(name='auth-encryption').order_by('-created_at').values('key_id', 'is_active', 'created_at', 'rotated_at')))"
```

The hybrid post-quantum keys are listed the same way with `HybridKEMKeypair as R` (the private key is not among the
fields shown). Exactly one row of each should be active. It rotates after one day into a new row;
retired rows remain decryptable for 24 hours, remain stored until 48 hours, and
are then purged opportunistically. An unknown or expired `key_id`
intentionally fails closed.

- For an isolated stale-key error, have the client discard its cached key, fetch `/authn/public-key/`, and encrypt the password again. Never retry the old ciphertext against the current key.
- If no active row exists, requesting `/authn/public-key/` creates one. The equivalent controlled recovery command is:

  ```bash
  python manage.py shell -c "from apps.authn.services.security.rsa.rsa_manager import get_or_create_auth_keypair; key = get_or_create_auth_keypair(); print({'key_id': str(key.key_id), 'created': key.created_at.isoformat()})"
  ```

- The request log `apps.authn.password_transport` shows which scheme each sign-in used (`scheme=hybrid|rsa`). To
  stop offering the hybrid scheme, set the deploy-config key `AUTH_PASSWORD_ENCRYPTION=rsa` and redeploy; browsers
  return to RSA within five minutes ([rollback](../architecture/post-quantum-migration.md#rollback)).
- If private-key decryption began failing after `DJANGO_SECRET_KEY` changed,
  confirm the secret change first. Restore the prior secret when continuity is
  required, or deliberately regenerate the active `auth-encryption` key in
  Django admin and require clients to refetch. Do not reactivate a retired key;
  preserve it through the 48-hour retention window.

### One-time credential replay

- Email login/registration codes, password/deletion verification tokens, and SMS challenges use locked or conditional state transitions. One concurrent caller succeeds; later callers receive an invalid/expired response.
- Impersonation links expire after five minutes and are conditionally marked used before JWT issuance. An already-used result is expected replay protection; issue a fresh link instead of changing `is_used`.
- Failed email/SMS attempts and expiry transitions are deliberately committed before error responses. Do not treat a rising attempt counter as a transaction bug.

### Deactivated-member reactivation audit

Only members created by the self-service signup flows and never activated (`Member.registration_pending`) can be activated by an email code. Before that flag existed, any inactive member counted as pending, so an admin-deactivated account could request a REGISTER code and reactivate itself. The "Deactivate selected members" action writes no `LogEntry`, so the audit looks for REGISTER codes issued to a member that was already active instead:

Migration `authn.0022` leaves every existing inactive member with `registration_pending=False`.
Old challenge, login, and contact records cannot reliably distinguish an unfinished signup
from an account that an administrator activated and later deactivated. Administrators must
review any pre-deployment unfinished registrations and explicitly activate those accounts
after confirming their identity; the old email-code flow cannot resume them. New signups
created after the application update receive the pending flag automatically. During a
rolling deployment, signups created by old application instances after the migration
also need that administrator review.

```bash
python manage.py audit_register_reactivations
```

The command is read-only and prints one line per flagged code (times in UTC) with the evidence that the member was already active: `earlier_other_code`, `earlier_consumed_register`, `not_created_by_signup`, `logged_in_before`, or `staff`.

- `consumed` lines are accounts that were reactivated. Review each one and redeactivate with the admin action if the reactivation was not intended.
- `pending`/`expired` lines are attempts that never completed. Verification now rejects those codes.
- A signup whose first code email failed and was retried more than 10 minutes later shows `not_created_by_signup` on its own. Treat that reason alone as weak evidence.

### Handoff acceptance checklist

- [ ] `showmigrations` marks the five invariant migrations applied and `migrate_locked --check` exits successfully on PostgreSQL.
- [ ] `python manage.py check` and `python manage.py makemigrations --check --dry-run` pass.
- [ ] The public-key endpoint returns one current `auth-encryption` key ID; an authenticated session request returns the current profile/next-step state.
- [ ] Every SMS consumer persists and returns `challenge_id`, including phone auth, contact verification, password change, and phone password reset.
- [ ] The active-row count commands show no value above `1`, and required services pass `verify_service_configs --strict` with the appropriate requirement flags.
- [ ] Operators know that SMS verification survives a post-send AWS outage,
  retired RSA keys decrypt for 24 hours and remain stored for 48, and replayed
  codes/tokens must not be reset for reuse.
- [ ] Before removing phone-number-only verification, tests and observed traffic confirm no supported client still uses the compatibility path.

## News sync

```bash
cd src && python manage.py sync_news --settings=config.settings.environments.local
```

Fetches articles from all configured `NewsFeedSource` records. Results logged in `NewsSyncLog`.

For production, this should be run on a schedule (cron or scheduled task).

## Route redirect operations

Create exact legacy-path mappings in **Content Management System → Route Redirects**. Confirm that the destination is already public, save the inactive record, review the conflict result, and then activate it. Do not create redirect records through migrations or fixtures for one-off business URLs.

An active record takes effect in the SPA immediately. The admin separately reports the Amplify edge state:

- **Synced** — the corresponding HTTP 301 rules have been reconciled ahead of the SPA fallback.
- **Pending** — the database change is live in the SPA but the background worker or Amplify configuration has not completed edge publication.
- **Failed** — inspect the sanitized error, correct IAM/configuration, and use **Retry edge sync**.

Edge publication requires the durable-job worker to run continuously with the
same database and environment configuration as the Web service. Production
runs it as the no-port `itg-background-worker` sidecar:

```bash
python manage.py run_background_worker --settings=config.settings.environments.production
```

The sidecar overrides the Docker entrypoint and waits for the Web container to
be healthy, so it does not race the Web startup migration or run Uvicorn. Deploy
the schema and sidecar first with `BACKGROUND_JOBS_ENABLED=false`, confirm the
`worker` CloudWatch stream is polling, then set the flag to true and redeploy so
saved redirects begin queueing reconciliation work. On that enabled startup,
the worker also queues one immediate full Amplify reconciliation to bootstrap
or repair the environment's canonical edge rules. If active
mappings were saved while jobs or Amplify configuration were unavailable,
select them in Admin and run **Retry edge sync** after enabling the worker.

The backend reconciler is the sole repository-managed `UpdateApp` writer. It
owns the canonical sitemap, API, optional admin/static/media proxy, CMS 301,
and final SPA fallback rules while preserving unrelated rules already on the
app. The frontend deployment publishes the build but does not read or replace
the Amplify custom-rule list. Backend deploys stamp both Web and worker with the
numeric `AMPLIFY_CONFIG_REVISION=<run_id>.<run_attempt>` generation; the deploy
workflow owns this value, so operators should not override it manually.

After deployment, create and verify these initial mappings manually in Admin;
they are intentionally not included in a migration, fixture, or seed script:

| Source | Destination |
|--------|-------------|
| `/I2G-project-sponsor-acknowledgement` | `/sponsor-acknowledgement` |
| `/I2G-student-agreement` | `/student-agreement` |
| `/FAQs` | `/faqs` |

For each mapping, confirm the destination returns 200 before activation, then
verify both source variants (with and without a trailing slash), an original
query string, and the final browser URL. Once edge status is **Synced**, also
verify the source response itself is HTTP 301.

Production requires `AMPLIFY_APP_ID`. For this feature, add only
`amplify:GetApp` and `amplify:UpdateApp` to the ECS task role, scoped to the
production `arn:aws:amplify:<region>:<account>:apps/<app-id>`
resource. Route records are disabled rather than deleted so reconciliation can
identify and remove edge rules it previously owned.

For retirement of `innovatetogrow.ucmerced.edu`, coordinate DNS and TLS with OIT, inventory legacy paths first, then configure an HTTP/HTTPS whole-domain 301 to `https://i2g.ucmerced.edu` that preserves path and query. Test the old host, the same path on the canonical host, and any CMS path remap as separate redirect hops.

## Event operations

### Opening and closing registration

Public registration is controlled per event by the **Registration open** checkbox in Event admin, and multiple events can accept registrations at once. Event date ranges include both the start and end dates. Schedule/current-project publication is configured separately through `CurrentProjectSchedule`.

### Registration sheet sync

From Event admin:
- **Automatic**: The registration transaction creates a durable Sheets job;
  the worker serializes by event and appends only missing `Registration ID`
  values
- **Full replace**: Admin action backs up a populated legacy/drifted tab,
  replaces it from PostgreSQL, and protects the final ID column

### Schedule import

From Events → Current Project and Schedule (one row per event schedule, e.g. per year, each with its own
Google Sheet):
- **Pull Current Projects & Schedule** (changelist button) syncs the *active* row (or the only row, when there is
  just one)
- **Sync from Google Sheets** (per-row action and change-form button) syncs *that* row — previous years can be
  refreshed without activating them
- **Open Google Sheet** (change-form button under the Sheet ID) opens that row's sheet in a new tab; it appears
  once the row is saved with a Sheet ID
- `python manage.py sync_schedule` syncs every row whose auto-sync is enabled and due; `--schedule <uuid>` syncs
  one row now regardless of its auto-sync settings; `--force` syncs the active row now regardless of its interval
- A sync replaces that row's `CurrentProject` and schedule sections/tracks/slots only. Agenda items (the Expo and
  Awards tables) are seeded with defaults on the row's first sync and are then maintained in the **Agenda items**
  block of the row's change form; later syncs leave them untouched

### Check-in

- Staff-only barcode scanning via `POST /event/check-in/scan/`
- Barcode format: `I2G|EVENT|{event_slug}|{ticket_code}`
- Check-in status dashboard: `GET /event/check-in/status/`

## Project import

Projects are imported via CSV in the Semester admin page. The CSV service (`src/apps/projects/services/`) maps columns to `Project` model fields.

## Member operations

### Admin creation

`createsuperuser` (Django's name, kept) creates an **Admin**; there is no separate superuser tier. Every Admin has
every permission ([account types](member-and-mail-tools.md#account-types-admin-and-regular-member)). In a running
site, prefer an Admin invitation.

```bash
cd src && python manage.py createsuperuser
# Prompts for email (not username)

# Non-interactive:
cd src && python manage.py createsuperuser --email admin@example.com
```

### Member import/export

Available through the Member admin:
- **Import Members** (Members → Import): `.xlsx` only, up to 2,000 rows per file
- **Export to Excel**: its file can be edited and imported again; its **Member UUID** column matches each row to its
  member

**Import: Upload → Review → Confirm → Result** (`src/apps/authn/services/members/import_/`). Nothing is written to
member data until you confirm.

1. **Upload** the sheet. Choose what a row that matches an existing member does by default (**Update them** or **Skip
   them**) and, optionally, a default password for new members (only its hash is kept, until the import is applied).
   Uploading a file that is already in review, or was imported in the last 30 days, asks first.
2. **Review.** Each row is one of:
   - **Ready**: a new member, or an update of the member whose primary email (or Member UUID) the row names. Applied
     unless you tick its **Skip** box. Updates list each change ("Organization: 'A' → 'B'").
   - **Needs a decision**: skipped until you choose otherwise. Each card shows the sheet's cells, every member and
     contact involved (with their roles and Verified/Subscribed flags), why the row needs a decision, the choices, and
     exactly what the selected choice will change.
   - **Cannot import**: no Primary Email, an invalid new address, or a new member without a first and last name. Fix
     the sheet and upload it again.
3. **Confirm**: the counts per outcome and per decision, and every risky change spelled out. Type `import`.
4. **Result**: one line per row with what changed and a link to the member. Each member's History shows the change
   ("Member import 1a2b3c4d, row 5: matched by secondary email; …").

**Decisions** (each group has an "apply to all N rows" control that offers only the choices that are safe in bulk):

| Code | When | Choices |
|---|---|---|
| C1 | The same person is in several rows (one member, or one new address) | Use one of the rows; skip the others |
| C2 | Retired (staff and superuser accounts are ordinary rows now); a stored row that still carries it is listed under "Analysed under a rule that no longer applies; it is checked again when you confirm" | Skip |
| C3 | The address exists more than once, differing only in letter case | Use one of the members; skip. Merge the duplicates under Contact Emails |
| C4 | The Member UUID and the Primary Email name different members | Use the UUID's member (the address is not moved), use the address's member, or skip |
| C5 | The Member UUID matches nobody (deleted member, typo, a staging export) | Match by email instead, or skip |
| C6 | Found by email, but the name differs | Same person (with or without the name), or skip |
| C7 | The address is a member's **secondary** or "other" email (the "Row 5" case) | Update the member and keep the email roles; update and make the address the primary (only if it is verified: the old primary becomes secondary, nothing is deleted); or skip |
| C8 | The address exists but belongs to no member | Create a new member with it; attach it to the member the row's other cells found; or skip |
| C9 | The row matches a member and the upload said "Skip them" | Skip, or update the member |

**Risky changes** are never made unless you tick them, one tick per change: removing a secondary email (the Secondary
cell is blank, or names another address), removing a phone number (blank cell, or a new number), re-subscribing an
address or number (only with the person's consent), marking an email address unverified, **marking one verified** (a
verified address is a working sign-in: email codes), and deactivating or reactivating a member. There is no
tick to verify or un-verify a phone number (see Phone Verified below). A tick is disabled for the address the row was
matched on, for a member's last verified sign-in contact, and for a deactivation of your own Admin account or of the
last active Admin. A self-service sign-up the person never finished can't be activated or verified by an import:
only the person can finish it. Confirm lists every risky change and every change to an Admin account. An import
never grants or removes Admin access: the Admin column (Staff in older exports) is ignored.

**Always:**
- A blank cell, or a missing column, keeps the stored value. Nothing is deleted, re-subscribed or un-verified without
  its tick, Active never changes without its tick, and Admin access never changes.
- The Primary/Secondary Verified and the Subscribed cells apply only to the contact the cell names, and only when the
  member owns it: FALSE unsubscribes; verifying, un-verifying and re-subscribing need their ticks.
- The **Phone Verified** column is ignored: an import never verifies or un-verifies a phone number. Every number it
  adds, for a new or an existing member, is saved unverified, and a stored number keeps its status. A verified number
  is a sign-in factor, so only the member's own one-time code (sent by SMS) verifies it; there is no override.
  Export to Excel still writes the column: the review lists it under "Not imported", and the
  review, confirm and result pages say it was ignored. The download template no longer has it.
- A new address or number on an existing member starts unverified; a new secondary becomes the secondary and the old
  one becomes "other"; a new number is added next to the old ones. A contact email that belongs to no member is
  attached (unverified), or taken by a new member (C8), and keeps its Subscribed flag: the sheet can unsubscribe it
  but never re-subscribe it (it may carry the person's opt-out). An address or number held by another member is never
  moved.
- No email or SMS is sent. TRUE/FALSE cells accept TRUE, FALSE, Yes, No, Y, N, 1 and 0; other text is ignored.
  Malformed addresses, non-US phone numbers and unreadable dates are reported and ignored.
- The apply is all or nothing. If a member or contact the review showed changed in the meantime, nothing is written
  and those rows go back to the review, marked "Changed since you reviewed it".
- Any Admin can change, apply or discard an import, whoever uploaded it (an import whose uploader was deleted
  included). The apply runs for the Admin who applies it: a deactivation of their own Admin account goes back to the
  review.

**History and retention** (Members → Member Imports, read-only, no export): an import that is not applied is deleted
24 hours after the upload. An applied import keeps its sheet values and change details for 30 days and its record (who
chose what for each row, and the outcome) for a year. The members' History entries stay. The defaults are in
`settings.MEMBER_IMPORT`; the background worker's hourly maintenance and each visit to the upload page apply them.

The import without a review (`import_members_from_excel`) remains for scripts and tests: it applies the ready rows,
skips every row that needs a decision, and makes no risky change. Design notes:
[Member import review](../architecture/member-import-review.md).

## Stylesheets and design tokens

The public site's CSS ships with the frontend bundle: the header, footer and page styles live next to the
components that render them under `pages/src`, and the styles CMS content relies on live in
`pages/src/styles/contract/` (see [CSS contract](css-contract.md)). Change CSS in the repository.
`/api/layout/theme.css` serves the Site Settings design tokens and custom CSS (see
[Theme: design tokens and custom CSS](theme-and-custom-css.md)).

The site used to serve CSS from **Style Sheets** rows in the database. Migrations `cms.0026` and `cms.0027`
switched them off once the frontend shipped their rules, and `cms.0030` deleted the table.
`src/apps/cms/migrations/data/stylesheets.json` stays, frozen: the earlier migrations read it on every new
database.

Pages used to carry their own **Page CSS** as well. `cms.0031` removed the field, and it refuses to delete
anyone's CSS: if a page (published or draft) still has some, the migration stops before changing anything
and names the pages. The container entrypoint runs migrations, so the new tasks then fail to start and the
deploy does not finish (ECS's default rolling update keeps the running tasks on the previous release). Move
the rules those pages still need into the repository, clear their Page CSS in the admin, and deploy again.

### Classes used by stored CMS content

```bash
cd src && python manage.py audit_css_classes                   # every class in stored content and what styles it
cd src && python manage.py audit_css_classes --undefined-only  # only classes nothing styles site-wide or hooks on
cd src && python manage.py audit_css_classes --json            # the full report, incl. the pages and footers using each class
cd src && python manage.py audit_css_classes --no-frontend --json   # on a server without pages/src: usage only
```

The audit reads the class attributes in every `*_html` field of every CMS block (pages of any status) and of
the active footer, and every page's `page_css_class`. For each class it lists how often and in how many
places it is used, and what styles it:

- a path under `pages/src`: frontend CSS in the entry bundle, which loads on every page;
- `route-only:<files>`: frontend CSS that loads only once a lazily loaded route using it has been opened, so
  CMS content cannot rely on it;
- `scoped:<sources>`: CSS that styles the class only in context: inside another element (`.event-page .x`
  scopes `x`), together with another class (`.btn.is-active` and `.a:is(.b)` scope both), inside `:not()`,
  `:has()` or `:nth-child(... of S)`, in a nested rule, or inside `@scope`;
- `hook:<sources>`: CSS that uses the class as context for other elements (`.event-page .x` makes
  `event-page` a hook), typical for page wrapper classes;
- `NOWHERE`: none of the above.

A class counts as defined when an entry-bundle file targets it on its own: it is the only class the element
must have, in a selector with no ancestor or sibling part (`.x`, `.x:hover`, `a.x`, `.x:not(.y)`;
`:is(.a, .b)` defines both; a leading `html`, `body` or `:root` followed by a space is ignored). The summary
line counts the classes that are neither defined nor a hook as having no site-wide definition, and
`--undefined-only` lists those. CSS is parsed with tinycss2, so strings, escapes and `@media` / `@supports` /
`@layer` blocks are read the way a browser reads them. Rich-text HTML can use any class, so this audit is how
to find which CSS stored content depends on before a class in `pages/src` is renamed or removed. It never
fails because of what it finds.

The backend image does not contain `pages/src`, so in production run it with `--no-frontend --json`. That
reports usage only: which classes stored content uses and where. No frontend CSS is read, so no class counts
as defined. Definitions need a run with the frontend sources: run the audit locally from a checkout, or check
the classes the production report lists against one (for example
`grep -rn "\.<class>\b" pages/src --include=*.css`). Without `--no-frontend`, a missing frontend directory is
an error rather than a silently incomplete report.

### Design token values

Site Settings → Design Tokens is written into a `:root { --itg-* }` block in the `itg.tokens` layer of
`/api/layout/theme.css`. A token is left out, with a warning in the log, when its key is not lowercase letters, digits
and underscores, or its value

- is longer than 200 characters;
- contains `;`, `{`, `}`, `<`, `>`, a backslash, a CSS comment or a control character (line
  breaks, tabs);
- has unbalanced brackets `()` / `[]` or an unclosed quote;
- calls a function other than the colour, maths, gradient and timing ones (`rgb()`, `rgba()`, `hsl()`,
  `color-mix()`, `var()`, `calc()`, `min()`, `max()`, `clamp()`, the gradients, `cubic-bezier()`,
  `steps()` and a few transform and grid helpers), so `url()`, `image-set()` and similar are refused.

The other tokens still render, so one bad value cannot end the token block early, swallow the next token or
make visitors load a URL.

## Request limits

**Site Settings → Request Limits** (`/admin/core/request-limits/`; every Admin) shows and
edits every request-limit scope: its priority tier, the Smart limit switch, the manual limit and, under *Advanced*,
the period, Smart floor, fixed and enabled switches and the ceilings. Every save is an admin log entry.

- **Users get `429`**: find the card with recent 429s. *By the view's own limits* is a finer limit (code cooldown,
  sign-in lockout) and usually intended. *By this limiter* with a Smart factor below ×1.00 and an *overload* reason:
  the site is overloaded and Smart restores the tier on its own once it is healthy. At ×1.00 and still refused, turn
  Smart limit off on that card and raise the manual limit (applies within 10 seconds), then turn Smart back on later.
- **A flood**: lower the manual limit or the aggregate cap, or move the scope to P3.
- **Switch one scope off**: clear *Enabled* under *Advanced*. **Everything**: set `REQUEST_RATE_LIMITS_ENABLED=false`
  in the backend environment and redeploy.

Full runbook: [Request limits](../integrations/limits/request-limits.md#runbook).

## Monitoring

### Health check

`GET /health/` returns:
```json
{"status": "ok", "database": "ok", "maintenance": false, "maintenance_message": ""}
```

Use `/livez/` for container liveness and `/readyz/` for database-backed readiness monitoring.

### Sync logs

| Log model | Location in admin | Tracks |
|-----------|------------------|--------|
| `RegistrationSheetSyncLog` | Events section | Google Sheets sync success/failure |
| `NewsSyncLog` | CMS section | RSS feed sync results |
| `RecipientLog` | Mail section (inline) | Email delivery per recipient |

### Application logs

- **Local**: Console output from `python manage.py runserver`
- **Production**: CloudWatch at `/ecs/itg-backend` (us-west-2)

## Related pages

- [Django Admin](django-admin.md) — Admin interface navigation
- [Content Management](content-management.md) — CMS publishing workflow
- [API: Auth & Mail](../api/auth-and-mail.md) — Session, challenge, key, and one-time credential contracts
- [Local Development](../deployment/local-development.md) — Migration graph and authentication smoke checks
- [Google Sheets: Operations](../integrations/google-sheets/operations.md) — Sheets-specific troubleshooting
- [Deployment: Environments](../deployment/environments.md) — Environment configuration
