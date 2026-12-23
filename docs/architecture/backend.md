# Backend Architecture

The backend is a Django 5.2 application with Django REST Framework, rooted at `src/`. It serves a REST API consumed by the React frontend and provides a customized Django admin interface.

## Django apps

| App | Purpose | Key models |
|-----|---------|------------|
| `core` | Base models, reusable DRF building blocks, middleware, settings, management commands, shared utilities | `ProjectControlModel`, `TimeStampedModel`, `SiteMaintenanceControl`, `EmailServiceConfig`, `SMTPProviderConfig`, `MicrosoftGraphProviderConfig`, `MicrosoftGraphCertificate`, `MicrosoftGraphAccessCheck`, `GmailApiProviderConfig`, `GmailApiSubject`, `GoogleCredentialConfig`, `AWSCredentialConfig`, `BackgroundJob`, `DeliveryRatePolicy`, `DeliveryRateState`, `DeliveryUsageBucket`, `DeliveryRateLimit` (retired; dropped in a follow-up release), `RequestRateLimitPolicy`, `RequestRateLimitState`, `RequestLimitProcess`, `InboundMessage` |
| `authn` | Authentication, member management, contacts, admin invitations | `Member`, `ContactEmail`, `ContactPhone`, `EmailAuthChallenge`, `PhoneVerificationChallenge`, `RSAKeypair`, `HybridKEMKeypair`, `AdminInvitation` |
| `cms` | CMS pages and blocks, news, analytics, menus, footer, site settings | `CMSPage`, `CMSBlock`, `CMSAsset`, `NewsArticle`, `NewsFeedSource`, `PageView`, `Menu`, `FooterContent`, `SiteSettings` |
| `event` | Event registration, ticketing, schedule, check-in | `Event`, `EventRegistration`, `Ticket`, `Question`, `CheckIn`, `CheckInRecord`, `CurrentProjectSchedule`, `EventScheduleSection`, `EventScheduleTrack`, `EventScheduleSlot` |
| `projects` | Past project archives and sharing | `Semester`, `Project`, `PastProjectShare` |
| `mail` | Email campaigns and delivery | `EmailCampaign`, `RecipientLog`, `LoginLinkToken` |
| `helpdesk` | Tickets from the i2g@ mailbox, worked ServiceNow style (SLA clocks, resolution codes) but shared: tickets have no owner, every Admin works every ticket (last-reply display, reply collision warning, awaiting-reply view and sidebar badge); its own Inbox scan (intake) fills `core`'s inbound queue, and its ingest drains it; replies and acknowledgements go out through background jobs only while shadow mode is off (staff get no helpdesk email) | `Ticket`, `TicketMessage`, `TicketAttachment`, `TicketEvent`, `TicketCategory`, `SLATarget`, `ResponseTemplate`, `HelpdeskSettings`, `IntakeState` (`AssignmentGroup` deprecated: kept with its data, unused) |
| `dynamic_forms` | Native forms placed on CMS pages by the `dynamic_form` block: builder, immutable published versions, submissions with answer snapshots, private uploads, exports, per-form grants and audit trail ([Dynamic Forms](dynamic-forms.md)) | `DynamicForm`, `DynamicFormVersion`, `DynamicFormResponse`, `DynamicFormResponseRevision`, `DynamicFormUpload`, `DynamicFormExport`, `DynamicFormGrant`, `DynamicFormAuditEvent` |
| `system_intelligence` | Admin AI assistant (agents, actions, exports), the public assistant and AI search, and the AI platform other apps use (Bedrock client, token budgets, usage log) | `SystemIntelligenceConfig`, `AssistantConversationLog`, `AssistantMessageLog`, `PublicAssistantTokenBudget` |
| `cli_admin` | Migration-only compatibility package left from the retired `i2g-admin` CLI: no views, URLs, admin or model classes. It stays in `INSTALLED_APPS` until every deployed database has applied `cli_admin.0002_retire_cli_admin`, which drops the access-token and authorization-code tables and keeps `cli_admin_cliauditlog` as a read-only archive table (no FK constraint, no model, no code reads it); content types are left alone | none |
| `mcp_server` | Remote MCP server (`/mcp`): AI clients act in I2G Admin as the Admin who approved them, through the registered ModelAdmins' own forms and permissions, with OAuth 2.1 + PKCE, destructive calls approved by an Admin in I2G Admin, a call log kept 90 days and one-click rollback. See [MCP server](../operations/mcp-server.md) | `McpConnection`, `McpAuthorizationRequest`, `McpAuthorizationCode`, `McpAccessToken`, `McpRefreshToken`, `McpApproval`, `McpCallLog`, `McpChange` |

Allowed imports between these apps, and the registration hooks that keep `core` free of business-app imports, are in [Code Quality Rules](../standards/code-quality.md#dependency-directions).

## Base model: ProjectControlModel

Defined in `src/apps/core/models/base/abstract/control.py`. Nearly all domain models inherit from this abstract class.

```
ProjectControlModel (abstract)
├── id            — UUIDField, primary key (uuid4)
├── created_at    — DateTimeField (auto_now_add)
├── updated_at    — DateTimeField (auto_now)
└── objects       — ProjectControlManager
```

**Manager behavior:** The default `objects` manager uses `ProjectControlQuerySet`. There is no soft delete and no version tracking: deletes are hard.

### Model mixins

Additional abstract mixins in `src/apps/core/models/base/abstract/mixins.py`:

| Mixin | Fields |
|-------|--------|
| `AuthoredModel` | `created_by`, `updated_by` (FK to Member, SET_NULL) |
| `OrderedModel` | `order` (PositiveIntegerField, indexed) |
| `ActiveModel` | `is_active` (BooleanField, indexed) |

## Settings structure

Settings live in `src/config/settings/` with a modular import pattern:

```
config/settings/
├── __init__.py                       # Package marker; no flat settings modules
├── base/
│   ├── __init__.py                   # Shared settings assembly
│   ├── framework/
│   │   ├── environment.py            # BASE_DIR, .env loading, AWS SES, timezone
│   │   ├── django.py                 # INSTALLED_APPS, MIDDLEWARE, templates, auth
│   │   ├── cache.py                  # Dev/CI cache and the in-process `throttle` alias
│   │   └── legacy_imports.py         # Legacy app-import support for migrations
│   └── integrations/
│       ├── api/
│       │   └── __init__.py           # DRF config, JWT (1h access, 7d refresh)
│       ├── admin/                    # Unfold admin configuration
│       │   ├── __init__.py           # Assembles and exports UNFOLD
│       │   ├── theme.py              # Branding, colors, styles, and scripts
│       │   ├── tabs.py               # Model and custom-page tab groups
│       │   └── navigation.py         # Sidebar links and permission callbacks
│       ├── editor/
│       │   └── __init__.py           # CKEditor 5 toolbar and uploads
│       ├── credential_store/         # Private-key store backend and secret names
│       ├── microsoft_graph/          # Graph certificate and request limits
│       ├── gmail_api/                # GMAIL_API: request limits, token lifetimes, key entry (+ validation)
│       ├── delivery_rates/           # DELIVERY_RATES: channel seeds, controller, waits, lanes, signals (+ validation)
│       └── request_limits/           # REQUEST_RATE_LIMITS: scopes, per-view limits, routes, tiers, Smart limit (+ validation)
├── production/                       # Production-only overrides
│   ├── __init__.py                   # Side-effect-free package initializer
│   ├── env.py                        # Environment parsing helpers
│   ├── django.py                     # Core, database, email, and logging
│   ├── security.py                   # HTTP/cookie, proxy, CORS/CSRF, and CSP
│   ├── storage.py                    # S3 and static/media storage
│   ├── verification.py               # Send-verification policy overrides
│   └── cache.py                      # Redis or per-container file cache
└── environments/
    ├── __init__.py                   # No eager environment imports
    ├── local.py                      # DEBUG=True, SQLite, console email; request limiter on (off for `manage.py test`)
    ├── test.py                       # PostgreSQL container, test credentials; request limiter off unless the env enables it
    ├── unit.py                       # test.py with fast password hashers (CI unit jobs)
    └── production.py                 # Loads base and production overrides; request limiter on
```

**Import order matters:** `config.settings.base` installs the legacy import shim from `base/framework/legacy_imports.py`, then imports `environment` → `django` → `cache` → `admin` → `api` → `editor` → `credential_store` → `microsoft_graph` → `gmail_api` → `delivery_rates` → `request_limits`. `config.settings.environments.production` loads base before applying `config/settings/production/` in `django` → `security` → `storage` → `verification` → `cache` order. The production and environment package initializers stay side-effect-free because unittest discovery imports packages.

### Environment differences

| Concern | Local | Test/CI | Production |
|---------|-----|-----|------|
| Database | SQLite | PostgreSQL (GH Actions service) | PostgreSQL + SSL |
| Cache | LocMemCache | LocMemCache | Redis when `REDIS_URL` is set, else a per-container file cache (production today; see [Environments](../deployment/environments.md#production-cache-today)). Send quotas and the login lockout are in PostgreSQL either way; the assistant / AI-search token budgets use Redis when set, else PostgreSQL rows. Every environment also has the in-process `throttle` alias for throttles keyed on a caller-chosen value |
| Email | Console backend | Console backend | Application services use the provider selected under Notification Delivery: AWS SES, SMTP, Microsoft Graph or the Gmail API (see [Integrations](integrations.md#email-delivery-aws-ses-smtp-microsoft-graph-or-the-gmail-api)), paced by the delivery-rate limiter ([Delivery rates](../integrations/limits/delivery-rates.md)) |
| File storage | Local filesystem | Local filesystem | S3 via django-storages |
| Password transport | Plain text accepted | Plain text accepted | RSA encryption required |
| Debug | True | False | False |

## Auth system

Detailed in [API: Auth & Mail](../api/auth-and-mail.md). Summary:

- **Member model** (`src/apps/authn/models/members/member.py`): extends `AbstractUser` + `ProjectControlModel`. PK is a UUID. `USERNAME_FIELD = "id"`.
- **JWT**: SimpleJWT with 1-hour access tokens, 7-day refresh tokens, rotation, and blacklisting.
- **Session bootstrap**: `GET /authn/session/` requires JWT authentication and returns the current serialized member, the server-calculated profile-completion flag, and the next step. The frontend treats this response—not its persisted profile snapshot—as authoritative.
- **Email challenges**: `EmailAuthChallenge` provides time-limited codes for registration, login, password reset, account deletion, and contact verification. Attempt counts, expiry, verification, and token consumption use row locks or conditional status updates so errors do not roll state back and successful credentials are one-time.
- **SMS challenges**: `PhoneVerificationChallenge` stores a hashed OTP, purpose, attempt budget, expiry, and consumption state in the database. Request endpoints return its UUID as `challenge_id`; verification by phone number without that ID is a temporary compatibility path.
- **Code-guess degradation** (`services/email/challenges/degradation.py`): a destination (email address or phone number) with 10 or more failed code guesses in 24 hours gets single-guess codes until the failures age out; counted from the existing challenge rows, never from the client IP.
- **Password-login lockout** (`services/login_guard/`): 10 failures per 15 minutes or 30 per UTC day per HMAC-normalised identifier return `429 login_locked`; counters are rows of `LoginFailureWindow` in PostgreSQL (atomic, shared by every task). Site-wide failures are only *detected* (`login_guard.failure_spike` log line), never blocked. The admin-panel password login (`views/admin/login/password.py`) uses the same guard: its email + password form counts on the submitted email (the member login's counter, so it can be locked remotely by design), while its remembered-admin form counts on a `login_guard.ScopedKey` of the member id in the signed cookie, a counter no typed identifier reaches, so knowing a staff address is not enough to lock it. See [Auth & Mail](../api/auth-and-mail.md#login).
- **Password transport**: Clients encrypt password fields with a key from `/authn/public-key/`: the hybrid post-quantum key (`HybridKEMKeypair`, HPKE with ML-KEM-768 + X25519; values prefixed `hpke1:`) when offered and usable, else the RSA key (`RSAKeypair`, RSA-OAEP). `AUTH_PASSWORD_ENCRYPTION` selects `rsa` / `hybrid_preferred` / `hybrid_only`, and every request logs its scheme — see [Post-quantum migration](../operations/post-quantum-migration.md). Private keys of both are encrypted at rest with AES-256-GCM (Fernet rows still read). The rules below apply to both. The active `auth-encryption` key rotates after one day into a new row. Retired keys remain decryptable for 24 hours and are retained, then purged, at 48 hours. An unknown or expired `key_id` fails closed rather than falling back to the current private key. For RSA, each process caches up to 8 *parsed* private keys for 15 minutes, keyed on the key id plus a fingerprint of the stored material, because parsing costs about 45 ms per sign-in; the row and its active/grace checks are still read on every decrypt, so rotation and purge take effect immediately (`clear_private_key_cache()` empties it). Hybrid keys are not cached: rebuilding one from its stored seed costs about 0.2 ms.
- **Impersonation**: Admin-issued impersonation links (**Login as Member**) are short-lived and atomically consumed before JWTs are returned, so only one concurrent exchange can succeed. An Admin account is never impersonated, by any Admin.
- **Throttling**: see [Request limits](#request-limits) below.

## Request limits

Two layers, both described in [Request limits](../integrations/limits/request-limits.md):

- **The request limiter** (`apps.core.middleware.RequestRateLimitMiddleware`, placed after `CorsMiddleware`, `HealthCheckMiddleware` and `SessionMiddleware` and before `CsrfViewMiddleware`, so CSRF failures are counted too; the `core` system checks refuse another order) limits every request the site answers — DRF and plain views, the Django admin and webhooks — by **scope**. A view names its scope with a `rate_limit_scope` attribute or opts out with `rate_limit_exempt = "reason"`; Django-admin and third-party routes are in the `REQUEST_RATE_LIMITS["routes"]` table, and anything else falls back by path, method and sign-in, so no route is unlimited by accident (`apps.core.tests.request_limits.test_coverage` walks the URLconf). Every scope has a priority tier (P0 user-initiated sign-in and verification codes … P3 bulk); Smart limit (on by default, priority over the manual limit) sheds P3, then P2, then P1 under overload and never P0, and slots of the uvicorn concurrency are reserved for P0. Apps plug in from `AppConfig.ready()` (`register_scope`, `register_exemption`, `register_identity_resolver`, `register_priority_check`), so `core` imports no business app. Off when `REQUEST_RATE_LIMITS_ENABLED` is false (the `test` / `unit` settings and local test runs; dedicated tests switch it on with `override_settings`).
- **Per-view throttles** stay underneath as finer limits (`throttle_classes` on the view, keyed on the member, destination, visitor token or challenge). Their rates are request-limit policies (`view-…` scopes) read live, not `DEFAULT_THROTTLE_RATES` (now empty).

**Never set `DEFAULT_THROTTLE_CLASSES` globally** — it applies a DRF throttle to every view, including tests that all run from `127.0.0.1`, and duplicates what the middleware already does. Site-wide limiting belongs to the middleware; a new limit is a scope or a per-view throttle on a policy (`apps.core.services.request_limits.view_limits`). Sign-in and code flows are never keyed on the client IP (campus users share one); only anonymous callers of flood-prone public scopes are, with generous ceilings. What each throttle is keyed on: [API: Throttling](../api/index.md#throttling); every client-IP limiter: [Environments](../deployment/environments.md#what-still-keys-on-the-client-ip).

## Assistant, AI search and page-view limits

- **Actors** (`system_intelligence/services/public_assistant/chat/actors.py`): the public assistant and the past-project AI search key every limit on a member, on an anonymous visitor (a server-signed, stateless `visitor_token` issued by `GET /assistant/config/` and returned in the chat body), or on one shared `legacy` bucket for requests without a valid token. A bad token is never rejected.
- **Token budgets** (`services/public_assistant/budget/`: limits, usage accounting, reservations, counters, retention, and the database and cache stores): each model call reserves estimated input plus maximum output against the actor's budget and that feature's global budget (the public assistant and AI search each have their own global row) in a single transaction, then reconciles to actual usage. Rows of `PublicAssistantTokenBudget` in PostgreSQL (Redis when `REDIS_URL` is set). The global limit, `SystemIntelligenceConfig.public_assistant_global_token_limit`, is the per-feature ceiling per window (so the worst case is twice that value across both features) and is set in Django admin, which also shows each feature's usage in the current window. See [Assistant and AI search limits](../integrations/limits/assistant-limits.md).
- **Page views** (`cms/views/analytics.py`): `POST /analytics/pageview/` is throttled per browser `visitor_id` (a random id the frontend keeps in `localStorage`), with one shared bucket for requests without one. `PageView.visitor_id` is stored, and the admin dashboard counts unique visitors by it, falling back to `ip_address` for rows without an id.

## Middleware stack

Defined in `src/config/settings/base/framework/django.py`:

1. `GZipMiddleware` — Response compression
2. `CorsMiddleware` — Cross-origin headers (django-cors-headers)
3. `HealthCheckMiddleware` — Intercepts `/livez/`, `/readyz/`, and `/health/` before all other processing
4. `SecurityMiddleware` — HSTS, SSL redirect (prod only)
5. `ContentSecurityPolicyMiddleware` — request nonce plus report-only/enforcing CSP
6. `SessionMiddleware` — Session handling
7. `CommonMiddleware` — URL normalization
8. `CsrfViewMiddleware` — CSRF protection
9. `AuthenticationMiddleware` — User attachment to request
10. `RequestRateLimitMiddleware` — Request limits by scope and priority tier ([Request limits](#request-limits)); a 429 still carries CORS headers, and health probes never reach it
11. `MessageMiddleware` — Flash messages
12. `XFrameOptionsMiddleware` — Clickjacking protection

### HealthCheckMiddleware

`src/apps/core/middleware/health.py` provides three health endpoints:

| Path | Purpose | Database check |
|------|---------|----------------|
| `/livez/` | Container and ALB liveness | No |
| `/readyz/` | Deployment and monitoring readiness | Yes |
| `/health/` | Frontend-compatible health and maintenance status | Yes |

`/readyz/` and `/health/` return HTTP 503 when database connectivity fails. `/livez/` avoids DB access so database saturation does not trigger ECS task replacement loops.

## Active configuration models

The following configuration selectors enforce their single-active invariant in both model code and a partial database unique constraint:

| Model | Scope | Empty-state result |
|-------|-------|--------------------|
| `AWSCredentialConfig` | One active globally | Unsaved defaults; AWS-backed operations remain unconfigured |
| `EmailServiceConfig` | One active globally | Unsaved sender defaults; no inactive row is reused |
| `SMTPProviderConfig` | One active globally | Unsaved defaults; SMTP delivery remains unconfigured |
| `MicrosoftGraphProviderConfig` | One active globally | Unsaved defaults; Microsoft Graph delivery remains unconfigured |
| `GmailApiProviderConfig` | One active globally | Unsaved defaults; Gmail API delivery remains unconfigured |
| `GoogleCredentialConfig` | One active globally | Unsaved defaults; Sheets operations remain unconfigured |
| `GmailAccessAccount` | One active globally | Unsaved defaults; Gmail import remains unconfigured |
| `SystemIntelligenceConfig` | One active globally | Unsaved defaults |
| `CurrentProjectSchedule` | One active globally | `None` |
| `PastProjectsSheetConfig` | One active globally | `None` |
| `MemberSheetSyncConfig` | One enabled globally | Unsaved disabled defaults |
| `RSAKeypair` | One active per `name` | The auth service creates a new `auth-encryption` row |
| `HybridKEMKeypair` | One active per `name` | The auth service creates a new `auth-encryption` row |

`load()` reads only an explicitly active or enabled row. It never revives or silently uses the most recently updated inactive row. If corruption somehow produces multiple active rows, `.get()` raises instead of selecting one arbitrarily. See [CMS/Admin Operations](../cms-admin/operations.md#active-configuration-recovery) for verification and recovery.

## Management commands

| Command | Location | Purpose |
|---------|----------|---------|
| `resetdb` | `core/management/commands/resetdb.py` | Dev-only: drops DB, regenerates migrations, seeds admin user |
| `seed_service_configs` | `core/management/commands/seed_service_configs.py` | Creates skeleton EmailServiceConfig row and optional AWSCredentialConfig from local env |
| `migrate_aws_credentials` | `core/management/commands/migrate_aws_credentials.py` | Copies and verifies application AWS keys in Secrets Manager; `--clear-legacy` retires database plaintext after rollout |
| `verify_service_configs` | `core/management/commands/verify_service_configs.py` | Verifies active service configs exist before removing env vars |
| `verify_graph_access` | `core/management/commands/verify_graph_access.py` | Asks Microsoft what the Graph app may do (token roles, allowed and denied mailbox probes), records a `MicrosoftGraphAccessCheck` row and exits non-zero unless it matches the approval; the evidence the production go-live gate needs |
| `verify_gmail_access` | `core/management/commands/verify_gmail_access.py` | Runs the Gmail API access check (the pinned key, a token per allow-listed account, an unlisted address refused with no request to Google, every broader scope refused by Google, optional probe sends; `--deny-subject`, `--no-send`, `--skip-breadth`) and records the evidence that switching email to the Gmail API needs |
| `migrate_locked` | `authn/management/commands/migrate_locked.py` | Runs migrations on PostgreSQL while holding the repository advisory lock |
| `run_background_worker` | `core/management/commands/run_background_worker.py` | Claims and processes durable background jobs (`--once` processes one batch) and runs the hourly maintenance list (`MAINTENANCE_TASKS`: retired RSA keys, public-assistant budgets, send-verification cleanup, expired sessions, login failure windows, delivery-rate maintenance (provider limit reads, usage-bucket and idle-state purge), Microsoft Graph certificate expiry warning, dynamic forms cleanup; `--maintenance-seconds`, minimum 300). Jobs are claimed by priority, and a job held back by its delivery rate goes back to the queue without using an attempt |
| `cleanup_send_verification` | `authn/management/commands/cleanup_send_verification.py` | On-demand run of the send-verification retention cleanup (`--batch-size`, default 1000); the worker already runs it hourly |
| `dynamic_forms_cleanup` | `dynamic_forms/management/commands/dynamic_forms_cleanup.py` | On-demand run of the dynamic forms retention rules (`--dry-run` counts only); the worker already runs it hourly |
| `dynamic_forms_grant` | `dynamic_forms/management/commands/dynamic_forms_grant.py` | Grants or revokes an Admin's capabilities on one dynamic form (`--form`, `--member`, `--capabilities` (`all` or a comma-separated list), `--revoke`); audited |
| `createsuperuser` | `authn/management/commands/createsuperuser.py` | Custom: creates an Admin account; prompts for email, not username |
| `sync_news` | `cms/management/commands/sync_news.py` | Fetches and parses RSS feeds into NewsArticle records |

## Related pages

- [Frontend](frontend.md) — How the React app consumes this backend
- [Request Flow](request-flow.md) — End-to-end request lifecycle
- [Request limits](../integrations/limits/request-limits.md) — Scopes, priority tiers, Smart limit, counters and the operator runbook
- [API Reference](../api/index.md) — Endpoint documentation
- [Deployment: Backend](../deployment/backend.md) — Container and ECS configuration
