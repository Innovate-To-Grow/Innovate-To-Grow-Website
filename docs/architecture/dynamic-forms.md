# Dynamic Forms architecture

Native, Google Forms-style forms managed under **CMS → Dynamic Forms** (`apps.dynamic_forms`). An Admin builds one
reusable form, places it on any number of CMS pages with a **Dynamic Form** block, and manages every response,
attachment and export of that form in one place. Staff instructions: [Dynamic forms](../staff/09-dynamic-forms.md).
Endpoints: [Dynamic Forms API](../api/dynamic-forms.md). The CMS block: [Content Management](../cms-admin/content-management.md#dynamic-form-blocks).

## Where things live

| Part | Location |
|------|----------|
| App (models, services, admin, API) | `src/apps/dynamic_forms/`; dependency layer `dynamic_forms = ["core", "authn", "cms"]` (above `cms`; `cms` reaches it only through the block extension registered in `DynamicFormsConfig.ready()`) |
| Account step-up and verified profile update | `src/apps/authn/services/account/{step_up,verified_profile}.py`, `AccountStepUpGrant` |
| CMS block | `dynamic_form` block type, `cms/0037_dynamic_form_block.py`, extension registry `cms/models/content/cms/block_types/extensions.py` |
| SPA | `pages/src/features/forms/` (renderer, account fields, verification, uploads), `routes/forms/DynamicFormPage.tsx` (`/forms/:formSlug`), CMS wrapper `features/cms/components/blocks/forms/` |
| Admin builder | `src/apps/dynamic_forms/static/dynamic_forms/js/builder*/` (classic scripts, no inline handlers or `eval`) |
| Migrations | `dynamic_forms/0001_initial.py`, `dynamic_forms/0002_search_text_upload_source.py`, `authn/0028_dynamic_form_purposes_step_up_grant.py`, `authn/0029_scope_form_phone_challenges.py`, `cms/0037_dynamic_form_block.py` |

The CMS page stores only `{form_slug, show_title, show_description, width, show_progress}`. Responses, files,
account data and form settings never enter page JSON, page exports or the public page cache.

## Data model

All models inherit `ProjectControlModel` (UUID primary key). Member references are `SET_NULL`.

| Model | Holds |
|-------|-------|
| `DynamicForm` | Slug (portable reference; frozen once published or placed), title, description (plain text), stored state (`draft`, `published`, `closed`, `archived`), `draft_schema` / `draft_settings` with the `draft_revision` concurrency token, `published_version`, live settings (`opens_at`, `closes_at`, `max_responses`, `closed_message`), access (`access_mode`, `allowed_email_domains`, `allow_standalone_page`), owner and the per-form response counter |
| `DynamicFormVersion` | One immutable published version: number, schema (questions plus the title and description respondents see), settings, digest, publisher. `save()` refuses updates |
| `DynamicFormResponse` | A submitted response or a member's private draft: version, per-form number, answer snapshot, member reference (Login Required / Restricted forms only), respondent label snapshot, plain search text of the answers, guest hash, source page/block/route/title snapshot, idempotency key, limit key, edit deadline, revision, review state and internal notes |
| `DynamicFormResponseRevision` | Earlier answer snapshots of an edited response |
| `DynamicFormUpload` | A private file: form, version, question, principal, status (`temporary`, `attached`, `rejected`), scan status (`not_scanned`, `pending`, `clean`, `quarantined`), sanitized name, sniffed type, size, SHA-256, expiry, a keyed hash of the uploading client (cleared on attach) |
| `DynamicFormExport` | An export request: format, scope, frozen response ids, status, progress, private file, omissions, expiry |
| `DynamicFormGrant` | One Admin's capabilities on one form |
| `DynamicFormAuditEvent` | Append-only audit trail (ids, counts and field names only). Profile updates made from a form are audited by authn instead (the member's admin history and an id-only log line), since they change the account, not the form |

Key constraints: one version number per form; one response number per form; one submission key per form; one
submitted response per limit key (`member:<uuid>`, `email:<sha256>`, `phone:<sha256>`) per form; one draft per member
per form; one grant per member per form.

### Lifecycle and status

What respondents see is the **effective status**, derived on every request: Archived; Draft (never published, the
API answers `404`); Closed manually; Scheduled (before `opens_at`); Closed (past `closes_at`, or `max_responses`
reached); otherwise Open. The server re-checks status, access, eligibility, version and capacity inside the
submit transaction, under a lock on the form row, so concurrent submits across all placements cannot exceed the
limit.

- **Publish** validates the draft and creates the next immutable version (the same version is reused when nothing
  changed). **Schedule** is publish with a future `opens_at` (a manually closed form is reopened by it). Close,
  reopen (refused after the closing time unless it is cleared), archive and unarchive are explicit admin actions.
- The draft is edited independently: saving it never touches the published version. The title and description
  are versioned too: respondents see the published version's (a version published before they were versioned
  falls back to the form row). A save carries `draft_revision`, which covers the form's own fields (title,
  description, access, schedule, limits, closed message) as well as the questions and settings: any save that
  writes something bumps it once, and a save from a page opened before another save is refused and re-rendered with
  the posted input, so two admins (an editor and a publisher included) cannot silently overwrite each other.
- The access mode is not versioned. A published form cannot switch to Public while its live version uses
  member-only features (account-linked questions, one response per account, save and resume, response editing):
  publish a version without them first.

### Versioning and history guarantees

- Question and option ids are stable (`q_` + 8 hex) and independent of labels and order; a retired id may only
  return with a compatible type. Yes/no and consent have separate groups. A saved agreement is restored only
  on its original version. A changed or unknown version requires a new decision.
- Each response stores a **snapshot**: per question the id, type, label at submission, source, the value, its
  display text and, for email/phone, the verified flag and how it was verified (`account_contact`, `form_code`,
  `none`); files with name, size and type. Codes, tokens, challenge ids and contact ids are never stored. History is
  never rebuilt from the current schema or profile.
- Responses record version, number, timestamp, the source page and block id, the block position, and a snapshot of
  the route and page title, which survive page deletion (the page reference becomes empty). A standalone
  response uses the published form title even when a draft rename is pending.
- A stale submit gets `409 stale_version`; the SPA reloads the new version and keeps the answers that still fit.
- Respondent edits (when allowed) validate against the current version and keep the previous snapshot as a
  revision. The editor retains existing attachments on surviving file questions, subject to current rules.
  A removed file question requires confirmation before the update can drop its files. Admins cannot edit answers.
- One response per account counts prior submitted responses linked to the member across all versions of the form.
- Exports keep retired questions as "(retired)" columns and give a question whose type changed incompatibly its
  own column. If a response moves to a version outside the column plan during streaming, the worker discards
  the incomplete files and rebuilds once. Further changes follow the ordinary job retry policy. New requests
  and manual retries share the same per-requester limit of five queued or running exports.
- Duplicating a form creates a new draft with a new slug (`-copy`), the same questions and settings, and no
  versions, responses, files, exports, schedule or grants (the duplicator gets every capability). The portable
  design export/import (`i2g-dynamic-form`, version 1) carries the draft design only and imports as a new draft.
- Removing a block or a page never touches the form or its responses. A form with submitted responses or uploads
  cannot be deleted, only archived.

## Field types

| Category | Types |
|----------|-------|
| Text and identity | Short answer, Paragraph, Full name, First / Middle / Last name, Organization, Job title, Email, Phone (US), Website (URL) |
| Numeric and choice | Number, Single choice, Checkboxes, Dropdown, Yes / No, Rating, Linear scale |
| Temporal | Date, Time, Date and time (site time zone `America/Los_Angeles`) |
| Other | File upload, Consent / agreement |
| Layout (no answer, no export column) | Section, Page break, Heading, Description, Divider |

The registry (`services/schema/registry/`) drives server validation, the builder's settings, the SPA renderer,
response display and export cells. Every string is plain text; type settings are bounded (lengths, ranges,
option counts, selection limits, date/time limits, preset text patterns but no custom regular expressions, allowed
email domains, file types and sizes); unknown keys are refused. A confirmation redirect must be a site path or an
`https://` URL that passes the CMS URL check.

## Access and permissions

Every Admin (`is_staff`) may open **CMS → Dynamic Forms**, list forms (title, status, response count, pages),
create, duplicate, import and export a design, and open any form's builder read-only. Everything else is per form,
from `DynamicFormGrant` rows (`apps/dynamic_forms/access.py`). Django permissions and `is_superuser` are never
consulted. The creator, duplicator or importer receives every capability.

| Capability | Allows |
|------------|--------|
| `edit` | Save the draft: questions, title, slug, confirmation and response settings (and the access mode before the first publish) |
| `publish` | Publish, schedule, close, reopen, archive, unarchive; live dates, response limit, closed message; the access mode once published |
| `view_responses` | Responses list and detail, the response counts on the Responses tab, respondent identity |
| `review_responses` | Reviewed flag, internal notes, quarantine and release of files (with `view_responses`) |
| `export_responses` | CSV / XLSX exports, **only together with `view_responses`** |
| `download_files` | Attachment downloads; attachments-only and complete ZIP exports also need `view_responses` and `export_responses` |
| `delete_responses` | Delete responses and their files (typed `DELETE` confirmation, at most 10,000 at once, each audited) |
| `manage_access` | The **Access** page (grants) and deleting the form (only with zero submitted responses, zero uploads and no CMS block placing it) |

Export capabilities are checked when the export is requested, when it runs and at every status poll and download.
The Access page refuses a change that would leave no active Admin with `manage_access`. Editing a CMS page gives no
access to responses: the block picker shows **View responses** only to `view_responses` holders.

**Generic tools cannot reach the data.** The assistant's `safe_orm` blocks reads and writes for the
entire `dynamic_forms` app through `DENIED_READ_APP_LABELS` and `DENIED_WRITE_APP_LABELS`. It also
blocks `authn.accountstepupgrant` through `DENIED_MODEL_LABELS`. The dynamic forms admins remove `export_data` and `delete_selected`, filter every list to permitted forms,
apply object-level permissions to detail, history and autocomplete URLs, and never show answers as editable JSON.

**Residual authority (stated honestly).** The grants bound what an Admin can do *through the application*. They
do not stop someone with more power than the application gives:

- Anyone with a shell on a backend task, or `manage.py` access, can run `manage.py dynamic_forms_grant --form <slug>
  --member <email> [--capabilities all|a,b] [--revoke]` (audited as an operator change), open a Django shell, or read
  the database and the private bucket directly.
- Every Admin can change every other account, Admin accounts included (password, emails, phones). An Admin who
  takes over a grant holder's account can act as that holder; the admin log and the form audit log show it.
- **Login as Member** (never for Admin accounts) lets an Admin act as a member, including that member's own
  responses and saved progress on Login Required forms (an account change from a form still needs a code sent to
  the member's own verified contact).
- The Background Jobs (Developer Tools) and Admin Log (Site Settings) pages show job and log rows to every Admin (export jobs carry only ids).

## Account-linked fields

A question's **Source** is **User input** (the respondent types it) or **Member profile** (read from the signed-in
member's account). Member profile is allowed only on Login Required and Restricted forms, and only for these
pairs; nothing else on the account can be read or written by a form (no roles, passwords, account state,
subscriptions, security settings or primary-email management):

| Question type | Account field | How it is shown |
|---------------|---------------|-----------------|
| First / Middle / Last name | `first_name` / `middle_name` / `last_name` | Read-only value, inline **Edit** when allowed |
| Full name | the three name fields | Read-only; edited as three fields |
| Organization | `organization` | Read-only, inline **Edit** when allowed |
| Job title | `title` | Read-only, inline **Edit** when allowed |
| Email | the member's contact emails | A choice of all the member's addresses |
| Phone | the member's contact phones (US) | A choice of all the member's numbers |

New compatible questions default to **Member profile** on Login Required and Restricted forms.
Admins can select **User input** to collect information such as a teammate's name or a project contact.

**Prefill and Edit.** Values come from `GET /me/` and are shown read-only with "Automatically filled from your
account." beneath. With **Allow inline edit**, the member can change name, organization and job title without
leaving the form: **Edit** → change → **Verify & Save** → "Confirm it's you": choose one of the account's
**verified** email addresses **or** verified phone numbers (masked), receive a 6-digit code, enter it. The server
then issues a 10-minute grant bound to the member and current sign-in session (stored as a hash, reusable in that window,
revoked with the member's sessions on a password change or reset, and on sign-out) and saves the change **immediately**, before
and independent of the form submit: an abandoned or failing form keeps the saved change. **Cancel** leaves the
account unchanged. A concurrent change is reported, never overwritten (`409 profile_conflict`). The member's admin
history records the changed field names. Without any verified contact, the form explains that one must be verified
on the account page first. Other form instances on the page refresh without losing their answers.

**Contact selection.** The selector lists **all** the member's email addresses (with type, primary marker and
Verified / Unverified status) or phone numbers. The actual primary email is preselected (when it fits the
question's allowed domains). Phones have no primary flag, so the default is deterministic: verified first, then
the oldest. Choosing a contact changes only the answer, never the account; an optional question can be cleared. The
response stores the chosen address or number and its verification state, not the contact id.

- **Verify** is offered for every unverified contact, even when verification is optional. It runs the account's
  own contact verification, so success marks that exact contact verified on the account, immediately.
- **Allow inline edit** controls adding contacts and removing unverified contacts added here. Selecting and
  verifying existing contacts remain available with this setting off.
- **Add New Email Address** / **Add New Phone Number** use the account page's endpoints and rules (ownership, limits,
  US numbers only, the phone terms). A new email is created as *secondary* (or *other* if a secondary exists),
  never primary unless it is the member's first address (the server's existing rule), and with `subscribe: false`;
  a new phone with `subscribe: false`. Nothing opts anyone into communications. A new contact stays unverified until
  its code is confirmed, and only then is it selected; an unverified one added from the form can be removed there.

**Verification settings are independent.** **Require login** (the access mode), **Required** (an answer is needed)
and **Verification: Required** are separate switches. Requiredness never sends a code. An optional verified
question may be left blank; a supplied value must be verified.

- Typed-in (User input) email/phone: verified by, in order, the same value already verified on the response being
  edited; a signed-in member's matching **verified** account contact, when **Accept previously verified contacts**
  is on; or a form-scoped code. Form codes work for guests, are bound to form, version, question, respondent and
  destination, are single-use and consumed at submit, and never create, verify or change an account record, sign
  anyone in or subscribe anyone.
- Account-linked email/phone: the chosen contact must be verified **on the account** (the selector offers Verify).
  With **Accept previously verified contacts** turned off, each submission or edit also needs a fresh form code
  sent to that contact. Switching contacts clears the pending code and proof. A blank optional answer needs no code.
- The server re-checks ownership and verification at submit; client flags are never trusted.

**Public forms.** Responses are never linked to an account, even for signed-in visitors ("Responses to this form are
not linked to your account."). They cannot have account-linked questions. Nothing a public or User input field
holds ever updates a profile.

**UI copy** (fixed in the SPA, independent of admin help text):

| Situation | Text |
|-----------|------|
| Prefilled value | "Automatically filled from your account." |
| Contact selection | "Choose an email address from your account." / "Choose a phone number from your account." |
| Verified contact | "This email address is already verified." / "This phone number is already verified." |
| Editing | "Saving will update your account immediately, even if you don't submit this form." |
| Adding | "This email address will be added to your account." / "This phone number will be added to your account." |
| Verifying | "Verification will also mark this email as verified in your account." / "Verification will also mark this phone number as verified in your account." |
| Success | "Your account information has been updated." |

## Previews and embeds

The builder preview, the CMS per-block preview, page previews and preview links render the form in preview mode:
synthetic profile ("Alex Example"), simulated codes, files listed locally, and a confirmation that says nothing was
submitted. The builder uses the current confirmation message, including unsaved edits. The CMS block preview
uses the saved draft message. Both pass it as `settings.confirmation_message` in the private preview definition.
The public form supplies the message only after submission. No preview sends a code, issues a grant, updates a
profile, stores a file, submits a response or starts a job.
A page shown through a CMS embed widget on another site shows the title, description and an **Open form**
link to the first-party site, never the live form. Answers typed before a sign-in are kept in `sessionStorage` for
30 minutes for the same tab and person only (no account values, consent, files or proofs).

## Private file storage

Uploads and exports use the storage alias `dynamic_form_files`, never `MEDIA_ROOT` or the public asset bucket:

| Environment | Backend |
|-------------|---------|
| Local, CI, tests | `FileSystemStorage` at `src/private_form_files/` (git- and docker-ignored; tests use in-memory storage) |
| Production | `S3Boto3Storage` on `AWS_PRIVATE_EXPORT_BUCKET_NAME` (the System Intelligence private export bucket): private, signed URLs only, no custom domain, no overwrite, `Cache-Control: private, no-store` |

Keys are generated and never contain a respondent's file name: `dynamic_forms/uploads/<form>/<upload>/file.<type>`
and `dynamic_forms/exports/<form>/<export>/<name>`. Files reach admins only through authorized views: attachment
links are signed for the requesting Admin and expire after 5 minutes; every download is an attachment with
`nosniff`, `sandbox` CSP, `no-referrer` and `private, no-store` (PDF/PNG/JPEG may open inline only when their content
was sniffed as such). Deleting an upload or export row deletes its file after commit.

**Manual rollout step (IAM).** `aws/ecs/private-exports.yaml` now grants the ECS task role
`${ExportBucket.Arn}/dynamic_forms/*` next to `system_intelligence_exports/*`. Deploying the application does
**not** apply it: update the `private-exports` CloudFormation stack (same parameters) before forms with file
uploads or exports are used in production. Until then, S3 refuses the writes and uploads and exports fail.

## Scanning and quarantine

No malware scanner is wired, and the system never pretends a file was scanned. Every upload is validated by type
and magic bytes, stored privately and marked `not_scanned`. Admins with `review_responses` (and `view_responses`)
can **Quarantine** a file with a reason, or **Release** it back to `not_scanned` (never `clean`). Quarantined files
are excluded from every download and export (listed as omissions). A possible later step is enabling Amazon
GuardDuty Malware Protection for S3 on the private bucket's `dynamic_forms/uploads/` prefix and adding a hook that
sets `scan_status` from its results; that is **not implemented**.

## Retention and cleanup

`run_cleanup` (`services/exports/upkeep/`) runs as the background worker's last maintenance task, **Dynamic forms
cleanup** (hourly by default), and on demand with `manage.py dynamic_forms_cleanup [--dry-run]` (counts only):

| What | Rule |
|------|------|
| Temporary uploads | Deleted 24 hours after creation if never submitted |
| Rejected uploads (deleted or replaced by the respondent) | File removed at once; row purged after 24 hours (it still counts toward guest quotas until then) |
| Stalled exports | Failed after 1 hour running or 1 day queued without progress ("Retry it") |
| Completed exports | File deleted 7 days after completion; the row is kept as Expired |
| Export rows | Expired or failed rows deleted 90 days after they finished; finished export jobs after 7 days |
| Response drafts | Deleted 90 days after the last save, or 30 days after the form was archived, closed or passed its closing time |
| Audit events | Deleted after 2 years |
| Submitted responses and their files | **Never deleted automatically**; only an Admin with `delete_responses` deletes them |

Files replaced in a respondent edit stay attached to the response (its earlier revisions reference them) and are
deleted with it; they are not listed, linked, counted, downloadable or exported. Batches lock rows with
`SKIP LOCKED` on PostgreSQL, so a submit attaching a file at its expiry never loses it.

## Background worker requirements

- Exports run as background job kind `dynamic_forms.export_responses` (3 attempts, claim priority 90, after login
  codes and notifications); only the export id enters the job payload.
- With `BACKGROUND_JOBS_ENABLED` false, an export runs in a daemon thread of the web process after the request
  commits. A web restart kills it; the cleanup then fails it and the requester can retry.
- The worker runs one job at a time: a large export delays every job queued behind it (verification codes,
  notifications) until it finishes. Run exports outside busy periods, or add a worker task.
- XLSX and ZIP files are built in a local temporary directory before upload, so the container's ephemeral storage
  bounds the export size; running out of disk fails the export with a generic message.
- At most 5 queued or running exports per requester; at most 50,000 selected ids per request.

## Request limits

| Scope | Routes |
|-------|--------|
| `public-read` | Form definition |
| `member-read` / `member-write` | `/me/`, own response, draft |
| `public-write` | Initialize session, submit, upload, delete upload |
| `auth-code-send` / `auth-code-verify` | Form verification send / verify, the step-up request / verify |
| `staff-polling` | Admin preview definition, export status |
| `staff-bulk` | Attachment and export downloads, design import / export, export requests |

`public-write` counts anonymous callers **per client IP** (120 per minute, 1,200 site-wide). A campus event where
many guests submit from one shared address can reach it; raise the scope in **Site Settings → Request Limits** for
such an event, or use a Login Required form (signed-in members are counted per member). The form's own upload
quotas are keyed on the respondent and the form. Because a guest respondent is a free browser session, a per-form
flood ceiling per client source (500 unsubmitted uploads and 2 GB an hour, a keyed hash of the IP) keeps one
source from using up the form's allowance (2,000 unsubmitted uploads and 10 GB an hour); it sits far above a
campus burst. A stronger follow-up would be an ALTCHA proof (or a signed server-issued guest token) before a guest's
first upload, which needs a client change.

## Rollout checklist

1. Run `python manage.py migrate` and verify that `dynamic_forms 0001` and `0002`, `authn 0028` and `0029`,
   and `cms 0037` are applied with `python manage.py showmigrations dynamic_forms authn cms`.
2. Update the `private-exports` stack for the `dynamic_forms/*` IAM grant (above).
3. Confirm `BACKGROUND_JOBS_ENABLED` and the background worker task are running (exports and cleanup).
4. Create a test form, publish it on a draft page, submit, export, and delete the test responses.
5. Grant capabilities to the staff who manage responses (Access page, or `dynamic_forms_grant`).

## Roadmap (not implemented)

- Conditional branching between questions and sections.
- Reusable form templates.
- Richer response analytics (charts, summaries).
- Revision comparison and rollback of form designs.
- Configurable receipt emails to respondents and admin notifications of new responses.
- Optional Google Sheets synchronization and webhooks.
- Approval / rejection workflows for responses.
- Explicit, opt-in conversion of a response into a Sponsor, Project, Member, Helpdesk ticket or Event feedback.

Today **no submission triggers anything outside the form**: no external sync, no email to the respondent or to
staff, no marketing enrollment and no creation of other business records.
