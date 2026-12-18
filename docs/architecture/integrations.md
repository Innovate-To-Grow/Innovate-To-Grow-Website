# Integration Points

External services the platform connects to, with references to implementation code.

## Google Sheets

Used for event registration data sync and schedule/project data import.

| Integration | Direction | Service file |
|-------------|-----------|-------------|
| Registration sheet sync | PostgreSQL outbox worker → Google Sheets (managed-cell reconciliation) | `src/apps/event/services/registration_sheet_sync/` |
| Schedule sync | Google Sheets → Django (import tracks, projects) | `src/apps/event/services/schedule_sync/` |

**Authentication**: Google service account credentials are stored in
`GoogleCredentialConfig`
(`src/apps/core/models/base/service_credentials/shared/google.py`). The credential
JSON is validated for required fields (`type`, `project_id`, `private_key`,
`client_email`, `token_uri`).

**Libraries**: `gspread` 6.2.1, `google-auth` 2.56.2,
`google-api-python-client` 2.198.0.

See [Google Sheets Integration](../integrations/google-sheets/index.md) for full details.

## AWS shared credentials

A single IAM credential pair in AWS Secrets Manager powers SES, SMS (End User Messaging), and Bedrock. `AWSCredentialConfig` stores its `credentials_secret_arn`, region, and service metadata. The shared resolver in `src/apps/core/services/aws/credentials.py` reads the secret with the ECS task identity; production rejects database plaintext fallback. See the [production migration procedure](../deployment/production.md#application-aws-credentials-and-background-jobs).

| Field | Used by |
|-------|--------|
| `credentials_secret_arn` | Reference to the secret JSON containing `access_key_id` / `secret_access_key` for SES, SMS, and Bedrock |
| `default_region` | Shared AWS region for SES, SMS, and Bedrock |
| `sms_from_number` | SMS origination number for OTP SMS (optional override; auto-detected from End User Messaging when blank) |

**Bedrock model discovery.** System Intelligence groups models by Bedrock's `providerName` metadata. The shared IAM credential uses `bedrock:ListFoundationModels` for on-demand text models and `bedrock:ListInferenceProfiles` for active system-defined inference profiles. When a profile references a foundation model absent from the list, `bedrock:GetFoundationModel` on the referenced model supplies its metadata. If the metadata is unavailable, the profile appears under **Other**. The catalog is cached for 10 minutes.

**Required infra change for Smart rate (delivery-rate discovery).** Smart rate reads the account's sending limits with this same credential. It needs `ses:GetAccount`, which gives the SES rate and 24-hour quota and whether sending is paused. It also needs `sms-voice:DescribePhoneNumbers` (already required, below), `sms-voice:DescribeSenderIds` and `sms-voice:DescribeSpendLimits`, which give the number's message parts per second and the monthly spend limit. The credential's IAM policy lives outside this repository: `aws/cicd/identity-stack.json` grants the ECS task role only the Secrets Manager and Amplify actions, so grant these four read-only actions to the IAM user behind `credentials_secret_arn` (`ses:GetSendQuota` is an optional fallback for the SES read). Until `ses:GetAccount` is granted, Smart rate bounds SES by the provider limit that migration `core.0036` seeded from the active email config's campaign send rate, or by the 1 recipient/sec sandbox fallback when that rate was 0. That seeded value is stored as the **Provider rate limit**, flagged as carried over, so the first limit AWS reports for the account replaces it (an operator limit staff enter later applies as usual). Whether the IAM user already has any of these actions is not visible from the repository [CONFIRM LIVE]. See [Delivery rates](../integrations/limits/delivery-rates.md#provider-limit-reads-discovery-and-the-iam-they-need).

## Email delivery (AWS SES, SMTP, Microsoft Graph, or the Gmail API)

The application has one globally active email provider at a time. Administrators
select AWS SES, SMTP, Microsoft Graph, or the Gmail API under **Mail → Notification Delivery**;
authentication, tickets, campaigns, inbox replies, and test messages all use that
selection. There is no per-message routing or automatic failover.

| Concern | Implementation |
|---------|---------------|
| Email settings | `EmailServiceConfig` (`src/apps/core/models/base/service_credentials/email/service.py`) — active sender identity and selected provider |
| Delivery rates | `DeliveryRatePolicy` per channel (`src/apps/core/models/base/delivery_rates/`), edited on **Mail → Delivery Rates** (`src/apps/mail/admin/settings/rates/`, any Admin); enforced by `src/apps/core/services/delivery_rates/` for every email, SMS and inbox read ([Delivery rates](../integrations/limits/delivery-rates.md)) |
| AWS credentials | Shared `AWSCredentialConfig` Secrets Manager reference + `default_region` |
| SMTP credentials | Active `SMTPProviderConfig` host, port, TLS/SSL, optional authentication, and timeout |
| Microsoft Graph credentials | Active `MicrosoftGraphProviderConfig` (`src/apps/core/models/base/service_credentials/microsoft_graph/`) — Entra tenant ID, client ID and optional sender mailbox; its current certificate (`MicrosoftGraphCertificate`) pins the private key's version in the credential store (AWS Secrets Manager in production). Certificate authentication only |
| Gmail API credentials | Active `GmailApiProviderConfig` (`src/apps/core/models/base/service_credentials/gmail_api/`) — the pinned version of the service-account key in the credential store (AWS Secrets Manager in production), its public facts, and the account allow-list (`GmailApiSubject`). Domain-wide delegation for gmail.send only; managed under Site Settings by any Admin |
| Provider layer | `src/apps/core/services/email/` (SES in `ses.py`, SMTP in `smtp.py`, Microsoft Graph in `graph/`, the Gmail API in `gmail/`, the bounded HTTPS client both use in `transport.py`) |
| Campaign sending | `src/apps/mail/services/campaign/send/` |
| Auth challenge emails | `src/apps/authn/services/email/send_email/` |
| Ticket confirmation | `src/apps/event/services/ticket/mail.py` |

Microsoft Graph sends each message as base64 MIME with `POST /users/{mailbox}/sendMail`,
authenticated by an app-only access token (OAuth 2.0 client-credentials flow).
A message that carries a credential (`EmailMessage(keep_sent_copy=False)`: verification
codes, admin invitations, tickets, and campaign messages that contain the recipient's
`{{login_link}}`) is sent in Graph's JSON format with `saveToSentItems: false` instead,
so no copy stays in the mailbox's Sent Items (such a campaign message then has no
`List-Unsubscribe` header, only the footer link).
Tokens are cached in process memory only, never in the database or the shared cache.
The private key is never in the database: an Admin installs the
certificate on the Graph configuration's admin page, the key goes to the credential
store (`apps.core.services.credential_store`; in production the Secrets Manager secret
`itg/backend/microsoft-graph/certificate-key`, which the task role may write), and the
`MicrosoftGraphCertificate` row pins its version. The Graph transport refuses every
request except the token request, `sendMail` and three read-only GETs before
connecting. Graph answers `202 Accepted` with no message ID, so the MIME `Message-ID`
is recorded instead. The admin inbox (**Mail → Inbox**) is a universal inbox: it reads
every scoped mailbox with read permission through Graph alongside the Gmail IMAP accounts, and a
reply may be sent From any configured sending address
([Universal inbox](../cms-admin/member-and-mail-tools.md#universal-inbox-mail--inbox)).

`verify_graph_access` (or **Run access check** in the admin) asks Microsoft what the
app may do, compares it with the approved roles and mailbox scope, and records a
`MicrosoftGraphAccessCheck` row. In production (`GRAPH_REQUIRE_ACCESS_EVIDENCE`)
email can switch to Graph only with a recent passing check for the current
certificate, and email already on Graph can move to another Graph configuration or
Entra app only on the same terms (`takeover_problem`). See [Microsoft Graph email](../integrations/messaging/microsoft-graph-email.md) for
the Microsoft-side setup, key storage, validation, limits, and error reference.

The Gmail API provider signs an RS256 service-account assertion for the From
account (which must be on the config's account allow-list, checked before any key
read or request), exchanges it at `oauth2.googleapis.com/token` for a gmail.send
token kept in process memory only, and uploads the raw MIME to `messages.send`. Its
key is installed by an Admin on the config's admin page and kept in
the credential store (the Secrets Manager secret
`itg/backend/gmail-api/service-account-key`, with the same narrow task-role grant and
resource policy as the Graph key in `aws/cicd/identity-stack.json`). `verify_gmail_access` (or **Run access check**)
records the evidence switching email to it needs. Gmail keeps a Sent copy of
everything, so mail with a credential carries a protected `X-I2G-Mail-Class:
credential` header that the admin inbox's Sent view and the Gmail import filter
out (only in Sent: the header is not authenticated, so received mail is listed as
before); every Admin can open the inbox's Sent folder. See [Gmail API email](../integrations/messaging/gmail-api-email.md).

Delivery fails closed unless the selected provider and sender are structurally
configured. A failed or uncertain request is never retried through the other
provider. Jobs resolve the active provider when execution begins, so queued work
that has not started follows the current global selection.

Verification emails with uncertain provider acceptance retain their pending
challenge and continue to code entry. The normal code hash, expiry, attempt
limit, and resend limits still apply; no authentication is granted until the
code is verified.

SES Configuration Set and SNS delivery-event tracking remain SES-specific.
Campaigns include recipient and attempt tags so configuration-set events can
be recorded even before the send response returns. Older untagged messages
continue to match by their saved provider message ID.
SMTP, Microsoft Graph and the Gmail API record successful submission acceptance only
(for Graph, an HTTP 202; for the Gmail API, a 200) in the campaign's recipient log; they never claim delivered or
complained status there. Graph's later non-delivery reports arrive in the
sender mailbox, where bounce processing reads and records them and marks the matched email's delivery as failed
([Email monitoring](../integrations/messaging/email-monitoring.md)); the recipient log is not changed and nothing acts on them
automatically. The SES
account-level suppression list applies only to SES sends. The site's own bulk-mail
suppression list is the one staff keep on Email Monitoring → Bounced addresses
(**Suppress address**, **Mark undeliverable**): every campaign skips those addresses,
whatever the provider, and transactional mail is never suppressed. Nothing is added to
it automatically, so under SMTP, Microsoft Graph or the Gmail API an address that bounced
or complained is mailed again until staff suppress it
([Email monitoring](../integrations/messaging/email-monitoring.md#bounced-addresses)).

## AWS End User Messaging (SMS)

Used for sign-in and verification codes (phone sign-up, phone sign-in with a number verified on the account, password
reset and password create/change codes, and the account and event-registration phone checks), the admin's test SMS,
Broadcast SMS and ticket texts.

| Concern | Implementation |
|---------|---------------|
| SMS settings | Shared `AWSCredentialConfig` Secrets Manager reference + `default_region` + optional `sms_from_number` override + OTP template |
| Origination resolution | `src/apps/core/services/aws/sms.py` (`describe_phone_numbers`, cached) |
| Sending | `src/apps/core/services/aws/sms_send.py` (`send_text_message`, the only `SendTextMessage` call, paced by the delivery-rate limiter) |
| Send verification | `src/apps/authn/services/sms/` (`sns_verify.py` is the public entry point; `checks.py` holds the code checks, `errors.py` the error types) |
| Event phone verify | `src/apps/event/views/registration/contacts/sms.py` (`SendPhoneCodeView`, `VerifyPhoneCodeView`) |

OTP codes are generated locally, stored only as hashes in
`PhoneVerificationChallenge`, and delivered via AWS End User Messaging
(`pinpoint-sms-voice-v2:SendTextMessage`). Challenges are bound to purpose,
phone, optional member, and context, with persistent attempt/send limits and
one-time consumption. The origination number is auto-detected from the
account's End User Messaging phone numbers (`DescribePhoneNumbers`), or set
manually via `AWSCredentialConfig.sms_from_number`. Requires IAM permissions
`sms-voice:SendTextMessage` and `sms-voice:DescribePhoneNumbers`, plus `sms-voice:DescribeOptedOutNumbers` for the
hourly opt-out sync (without it each sync is recorded as failed; sending is unaffected). The opt-out list, footer,
quiet hours, links in texts and ticket texts are in [AWS SMS](../integrations/messaging/aws-sms.md).

Every SMS (codes, the admin test SMS, campaigns) is sent by `send_text_message` on the `sms_send` delivery
channel, for the identity `<region>:<origination>`; the SendTextMessage quota is per account and Region, so a
throttle pauses every number of the Region. AWS's answer is matched against `DELIVERY_RATES["signals"]["sms"]`:
`ThrottlingException` slows the channel down, `ServiceQuotaExceededException` with the reason
`MONTHLY_SPEND_LIMIT_REACHED_FOR_TEXT` stops all SMS until the hourly probe (or a raised spend limit), and a
disabled account or a missing origination identity stops it until fixed. A number already at its hourly cap is
refused (a plain read) before it takes the shared slot. An OTP takes its slot before it locks the
number or reserves anything, so SMS delivery held back answers `PhoneVerificationBusy` (HTTP 503 with
`Retry-After`, "SMS delivery is busy right now; please try again in about N seconds.") without spending the
number's hourly cap or the daily SMS budget. `PhoneVerificationThrottled` (429) stays the per-number cap. A queued
campaign recipient held back runs again at its slot; the in-process sender retries a throttled recipient after the
cooldown and pauses the rest on a long hold ("Resume paused recipients" on the SMS campaign admin).

### Gmail IMAP (admin inbox, Import from Gmail)

Each uncached Gmail read is one IMAP login session on the `gmail_imap` delivery channel for
`<imap host>:<username>` (`src/apps/mail/services/campaign/gmail_import/session.py`), connected with
`channels.gmail_imap.timeout_seconds`. Google publishes no IMAP rate, so the channel only reacts to Gmail's
answers (`DELIVERY_RATES["signals"]["imap"]`): "Too many simultaneous connections" pauses reads, a bandwidth
suspension (`[OVERQUOTA]`) stops them for `bandwidth_breaker_seconds` with no connection attempted, `[UNAVAILABLE]`
and a login marked `[THROTTLED]` slow them down, and refused credentials stop them until the Gmail account is saved.
While reads are held back the inbox list shows the last list read with a banner, and Import from Gmail says when to
try again. A cached list or message never takes a slot.

## Amazon Bedrock (System Intelligence)

| Concern | Implementation |
|---------|---------------|
| AI behavior | `SystemIntelligenceConfig` (`src/apps/system_intelligence/models/config.py`) |
| Public spend limits | Per-visitor/member and global token budgets in PostgreSQL, set on the same config; see [Assistant and AI search limits](../integrations/limits/assistant-limits.md) |
| AWS credentials | Shared `AWSCredentialConfig` Secrets Manager reference + `default_region` |
| Runtime | `src/apps/system_intelligence/services/bedrock/` |
| Record writes (admin assistant) | Single-record writes through `core`'s `safe_orm`, proposed by the assistant and applied only when the conversation's owner approves (`src/apps/system_intelligence/services/actions/`). Readable but never written (`DENIED_WRITE_MODEL_LABELS`): contact emails and phones, the email and phone verification challenges, admin invitations, the RSA sign-in key, the CLI audit log and background jobs; Django's auto-created many-to-many tables are never written either. Neither read nor written (`DENIED_MODEL_LABELS`): the CLI's authorization codes and access tokens, the assistant's exports and the account step-up grants; the whole `dynamic_forms` app is denied by app label (`DENIED_READ_APP_LABELS`), so the assistant never reads form responses, files or grants ([Dynamic Forms](dynamic-forms.md#access-and-permissions)). Member writes (`db/member_guard.py`): any Admin may change, deactivate or delete any member through the assistant, another Admin included, but never writes `is_staff` or `is_superuser` (refused at proposal by `safe_orm` and again at approval: "Admin status is changed only on the member's page in the admin, not through the assistant."), and a delete or an update that sets `is_active` to false follows the Admin lockout rules (never the approver's own Admin account, never the last active Admin), checked at proposal and again on the locked row at approval. A refused approval fails the request and shows the reason in the chat panel. |

Known Claude models with fixed sampling (including Fable 5) omit `temperature` in both Converse and agent calls. Older models retain the configured value. The admin connectivity test also omits optional sampling settings and reads text after any reasoning blocks. See [Anthropic sampling limits](https://platform.claude.com/docs/en/about-claude/models/extended-thinking-models).

## Other AI providers (System Intelligence)

Besides Bedrock, System Intelligence can call any **OpenAI-compatible Chat Completions** API (OpenAI, DeepSeek, Kimi / Moonshot AI, a gateway) or any **Anthropic Messages**-format API (Anthropic, and the Anthropic-format endpoints DeepSeek and Kimi offer). All calls go through LiteLLM (`openai/<model>` or `anthropic/<model>` with an explicit base URL and key).

| Concern | Implementation |
|---------|---------------|
| Provider rows | `LLMProviderConfig` (`src/apps/system_intelligence/models/llm_provider.py`), admin under System Intelligence → AI Providers. Any Admin may add, change, key, test or delete a provider, and choose which provider a role uses. |
| Which provider a feature uses | `SystemIntelligenceConfig.default_provider` (admin assistant, context summaries, mail scam review) and `public_assistant_provider` (public chat, past-project AI search, only when the Public Assistant Model is set). Blank = Bedrock. |
| Presets | `services/agents/providers/presets.py`: OpenAI, DeepSeek (OpenAI and Anthropic format), Kimi global / China (OpenAI format), Kimi (Anthropic format), Anthropic. **Custom endpoint** takes any https base URL that resolves only to public addresses (checked at save and before each call). Custom endpoints never follow HTTP redirects. |
| API keys | Credential store secret `itg/backend/system-intelligence/llm-api-key` (`SystemIntelligenceLlmApiKeySecret` in `aws/cicd/identity-stack.json`): one version per installed key, pinned by the provider row. Installed and removed on the provider's own admin pages; never in the database, `.env` or `os.environ`. Changing a provider's endpoint unpins its key and disables it. After about 100 installs Secrets Manager may delete older unlabelled versions; reinstall a provider's key if its pin stops resolving. |
| Runtime | `services/agents/providers/` (routing, LiteLLM arguments, temperature and context-window facts, fixed-text error messages) |

Operational notes:

- **Rollout:** deploy the identity stack (new secret, grant and resource policy) before installing a key in production, and confirm ECS tasks have outbound HTTPS to the provider hosts (Bedrock traffic does not prove this).
- **Data handling:** a provider receives everything its role sends — staff chats and tool results (default), inbox mail content for the scam review (default), visitor questions (public). Keep a role on Bedrock if its data must stay in AWS.
- **Usage dashboard:** the CloudWatch panel shows Bedrock traffic only. Token budgets and the audit log (`AssistantMessageLog.model_id` is `<preset>/<model>` for provider calls) cover every provider.
- **Token usage:** OpenAI-format calls request streamed usage (`stream_options.include_usage`); when a provider returns none, the public features fall back to estimates.

## AWS S3 / Cloudflare R2

File storage in production. Configured via `django-storages` with boto3.

| Concern | Setting |
|---------|---------|
| Static files | `STATICFILES_STORAGE` → S3 at `/static/` |
| Media files | `DEFAULT_FILE_STORAGE` → S3 at `/media/` |
| Bucket | `AWS_STORAGE_BUCKET_NAME` env var |
| Region | `AWS_S3_REGION_NAME` env var |
| Custom endpoint | `AWS_S3_ENDPOINT_URL` (for R2 compatibility) |

Configuration in `src/config/settings/production/storage.py`.

## CKEditor 5

Rich text editing in Django admin for CMS blocks and email campaign bodies.

| Concern | Implementation |
|---------|---------------|
| Toolbar config | `src/config/settings/base/integrations/editor/__init__.py` |
| File uploads | `/ckeditor5/` URL path, staff-only permission |
| Storage | Uses the active file storage backend (local or S3) |

## RSS feeds (News sync)

The `sync_news` management command fetches articles from configured RSS feed sources.

| Concern | Implementation |
|---------|---------------|
| Feed sources | `NewsFeedSource` model in `src/apps/cms/models/` |
| Sync service | `src/apps/cms/management/commands/sync_news.py` |
| Sync logs | `NewsSyncLog` model tracks success/failure per sync |

## Third-party frontend services

Loaded via `<script>` tags in `pages/index.html`:

| Service | Purpose |
|---------|---------|
| UserWay | Accessibility widget |
| Site Improve Analytics | Usage analytics |
| Font Awesome 4.7 (local vendor static) | Icon library |

## Related pages

- [Google Sheets Integration](../integrations/google-sheets/index.md) — Detailed sync documentation
- [Microsoft Graph email](../integrations/messaging/microsoft-graph-email.md) — Entra app setup, mailbox scoping, limits, and errors for the Graph email provider
- [Gmail API email](../integrations/messaging/gmail-api-email.md) — service account, domain-wide delegation, key install and rotation, the access check, Sent copies, and errors for the Gmail API provider
- [Delivery rates](../integrations/limits/delivery-rates.md) — Smart rate and manual rate for every delivery channel: precedence, seeds and sources, budgets, stops, provider limit reads and the IAM they need
- [Deployment: Environments](../deployment/environments.md) — Environment variable reference
- [CMS & Admin: Member & Mail Tools](../cms-admin/member-and-mail-tools.md) — Email campaign operations
