# Dynamic Forms API

The public and member endpoints behind **CMS → Dynamic Forms**: the form definition, submitting, a member's own
response and saved progress, private uploads and form-scoped verification codes. The SPA calls them under
`/api/dynamic-forms/<slug>/...` (Django mounts `apps.dynamic_forms.urls` at `dynamic-forms/`). How forms are built,
published and managed is in [Dynamic Forms architecture](../architecture/dynamic-forms.md) and the staff chapter
[Dynamic forms](../staff/09-dynamic-forms.md); the CMS block that places a form is in
[Content Management](../cms-admin/content-management.md#dynamic-form-blocks).

## Endpoints

| Method | Path | Auth | Request-limit scope | Success |
|--------|------|------|---------------------|---------|
| `GET` | `/dynamic-forms/<slug>/` | None (`authentication_classes = []`) | `public-read` | `200`, `Cache-Control: public, max-age=15, stale-while-revalidate=15`, ETag / `304` |
| `GET` | `/dynamic-forms/<slug>/me/` | Strict JWT, `IsAuthenticated` | `member-read` | `200` |
| `POST` | `/dynamic-forms/<slug>/responses/` | `SoftJWTAuthentication`, `AllowAny` | `public-write` | `201`, or `200` for an idempotent replay |
| `GET` / `PUT` | `/dynamic-forms/<slug>/responses/<uuid>/` | Strict JWT, owner only | `member-read` / `member-write` | `200` |
| `GET` / `PUT` / `DELETE` | `/dynamic-forms/<slug>/draft/` | Strict JWT | `member-read` / `member-write` | `200` / `200` / `204` |
| `POST` | `/dynamic-forms/<slug>/session/` | `SoftJWTAuthentication`, `AllowAny` | `public-write` | `204` |
| `POST` (multipart) | `/dynamic-forms/<slug>/uploads/` | `SoftJWTAuthentication`, `AllowAny` | `public-write` | `201` |
| `DELETE` | `/dynamic-forms/<slug>/uploads/<uuid>/` | `SoftJWTAuthentication`, `AllowAny` | `public-write` | `204` |
| `POST` | `/dynamic-forms/<slug>/verification/send/` | `SoftJWTAuthentication`, `AllowAny`, through `guarded_send` | `auth-code-send` | `200` |
| `POST` | `/dynamic-forms/<slug>/verification/verify/` | `SoftJWTAuthentication`, `AllowAny`; `EmailCodeVerifyThrottle` | `auth-code-verify` | `200` |

Every answer except the definition carries `Cache-Control: private, no-store`. The SPA sends the soft-JWT calls
with `requireFreshIdentity: true`, so an expired access token is refreshed first instead of being read as a guest.

**Who the respondent is (the principal).** A signed-in member is identified by their account. A guest is identified
by a hash of the Django session (`hash_value("dynamic-form-session:" + session_key)`; the session is created when
missing, so guests need the session cookie). On a **Public** form a signed-in member's rows are stored as guest rows
(`member = NULL`, `guest_ref = hash("dynamic-form-member:<pk>")`): retries, uploads and proofs still match, but the
response is not linked to the account. Uploads, proofs, idempotency keys and own-response access are all checked
against the principal; a lookup by someone else answers `404`, never `403`.

## Errors

Every refusal is `{"detail": "<fixed English sentence>", "code": "<code>"}`, plus `field_errors`
(`{"<item id>": ["..."]}`) for answer problems. Details never echo answers, codes, tokens or storage keys. A
malformed body is `400 {"detail": "The request is not valid.", "code": "invalid_request", "errors": {...}}`. DRF's
own refusals add DRF's code (`not_authenticated`, `method_not_allowed`, `unsupported_media_type`, `throttled`).

| Status | Code | When |
|--------|------|------|
| 400 | `invalid_request` | Malformed body, unknown or forged placement, a question that does not take codes or files, a member-only question on a public form |
| 400 | `invalid_answers` | Answer validation failed (`field_errors`; unknown keys are refused, at most 20 listed by name) |
| 400 | `invalid_file`, `file_too_large`, `upload_quota_exceeded` | Upload refused |
| 400 | `draft_too_large` | Saved progress over 200 KB |
| 400 | `invalid_destination` | A verification destination that is not a valid email / US phone number (or fails the question's own rules) |
| 400 | `verification_invalid` | Wrong, expired or replayed code |
| 403 | `login_required` | Guest on a Login Required or Restricted form |
| 403 | `not_eligible` | Signed-in member without a verified email in a Restricted form's domains |
| 404 | `not_found` | Unknown slug, a never-published form, or someone else's response / upload |
| 409 | `form_not_open`, `form_closed`, `form_full` | Scheduled; closed, past its closing time or archived; response limit reached |
| 409 | `stale_version` | `version_id` is not the published version; the body adds `"version": {"id", "number"}` |
| 409 | `already_submitted` | The submission limit already holds a response for this account / email / phone; `response_id` only when it is the caller's own |
| 409 | `account_value_changed` | An account-linked value changed since the form showed it (`field_errors`) |
| 409 | `verification_required` | A verified answer has no valid proof (`field_errors`) |
| 409 | `submission_conflict` | The idempotency key belongs to another principal, or a concurrent submit won a unique constraint |
| 409 | `edit_not_allowed` | Editing is off, the edit window passed, or the form is not open |
| 429 | `verification_throttled` | Code attempts or sends throttled (sends without an ALTCHA proof keep the guard's own `400 verification_required`) |
| 503 | `verification_unavailable` | The email/SMS service failed; the log names only the exception class |

The request limiter's own `429 rate_limited` applies on top ([Throttling](index.md#throttling)).

## Form definition

`GET /dynamic-forms/<slug>/` returns the **published** version, the same JSON for everyone (it is publicly cached):

```json
{
  "id": "<uuid>", "slug": "project-proposal", "title": "Project Proposal", "description": "Plain text",
  "status": "open", "status_reason": "", "opens_at": null, "closes_at": "2027-01-31T23:59:00-08:00",
  "closed_message": "",
  "access": {"mode": "login_required", "requires_login": true, "allowed_email_domains": []},
  "version": {"id": "<uuid>", "number": 3},
  "items": [{"id": "q_4f9a2c1b", "type": "short_text", "label": "Project title", "required": true, "...": "..."}],
  "settings": {"confirmation_type": "message", "allow_save_resume": false, "allow_response_editing": false,
               "edit_window_hours": 72, "max_total_upload_mb": 50, "submission_limit_mode": "multiple",
               "submission_limit_field_id": null},
  "standalone_url": "/forms/project-proposal",
  "live_url": "/apply#dynamic-form-project-proposal-0"
}
```

`status` is `open`, `scheduled`, `closed` or `archived` (`status_reason`: `not_open`, `manual`, `deadline`,
`capacity`, `archived`). `items` is empty unless the form is open. `allowed_email_domains` is filled only for
Restricted forms. `standalone_url` is `null` when the form's standalone page is off. `live_url` is the first
published CMS page (by route) that places the form, anchored to its first instance there
(`#dynamic-form-<slug>-<sort order>`), or `null`; an embedded form without a standalone page links to it. The draft,
grants, owner, response counts and the confirmation message/redirect never appear here.

## Member context

`GET /dynamic-forms/<slug>/me/` returns only what this form needs from the signed-in member:

```json
{
  "eligibility": {"eligible": true, "code": "", "detail": ""},
  "existing_response": {"id": "<uuid>", "number": 4, "submitted_at": "...", "editable_until": null, "can_edit": false},
  "draft": {"answers": {}, "updated_at": "...", "version_id": "<uuid>"},
  "profile": {"first_name": "Ada", "last_name": "Lovelace", "organization": ""},
  "emails": [{"id": "<uuid>", "address": "ada@example.com", "type": "primary", "is_primary": true, "verified": true}],
  "phones": [{"id": "<uuid>", "e164": "+12095550100", "display": "(209) 555-0100", "verified": false, "is_default": true}],
  "trusted_channels": [{"kind": "email", "contact_id": "<uuid>", "masked": "a•••@example.com"}]
}
```

- `existing_response` and `draft` are `null` on Public forms (their responses are not linked to accounts); `draft`
  is also `null` unless the version allows save and resume. Restore consent only when the draft's `version_id`
  matches the displayed version. An absent version also requires fresh agreement.
- `profile` holds only the account fields the form's account-linked questions map (`job_title` is `Member.title`; a
  full-name question reads `first_name`, `middle_name`, `last_name`).
- `emails` / `phones` are present only when the form has an account-linked email / phone question. They list **all**
  of the member's records, unverified included. Emails: primary first, then oldest first. Phones have no primary
  flag: verified first, then oldest first, and the first one is `is_default`.
- `trusted_channels` (verified emails and verified US phones, masked) is filled only when the form has
  account-linked questions; it is what the [step-up](#account-updates-from-a-form) offers.

## Submitting

`POST /dynamic-forms/<slug>/responses/`

```json
{"version_id": "<uuid>", "submission_key": "<uuid>",
 "source": {"kind": "page", "route": "/apply", "sort_order": 2},
 "answers": {"q_title": "Solar canopy", "q_track": "opt_a", "q_files": ["<upload uuid>"]}}
```

`source` is `{"kind": "page", "route", "sort_order"}` for a CMS block or `{"kind": "standalone"}` for
`/forms/<slug>`. The server checks the placement: a **published** page at that route (the configured homepage for
`/`) must have a `dynamic_form` block for this form at that `sort_order`; standalone needs the form's standalone
page. A forged placement is `400 invalid_request`.

Answer encodings: text types, `url`, `date` (`YYYY-MM-DD`), `time` (`HH:MM`) and `datetime`
(`YYYY-MM-DDTHH:MM`, site time zone) are strings; `number` a number; `single_choice` / `dropdown` an option id;
`checkboxes` a list of option ids; `yes_no` and `consent` booleans; `rating` / `linear_scale` integers; `full_name`
`{"first", "middle", "last"}`; `file_upload` a list of upload ids. Email and phone answers:

| Question | Encoding |
|----------|----------|
| Typed in (User Input), no verification | `"ada@example.com"` / `"2095550100"` |
| Typed in, verification required | `{"value": "...", "challenge_id": "<uuid>", "verification_token": "..."}` (`verification_token` for email only) |
| Account-linked email / phone, no fresh code needed | `{"contact_id": "<uuid>"}` or `{"contact_id": null}` |
| Account-linked, verification required and `accept_account_verified: false` | `{"contact_id": "<uuid>", "challenge_id": "<uuid>", "verification_token": "..."}` (token for email only) |
| Account-linked text or full name | `{"expected": <the value the form displayed>}` |

Account-linked values are always read from the **current** account at submit; `expected` only detects a change
(`409 account_value_changed`). Send `expected` for every displayed account value: an omitted one counts as `""`.

The server returns `201` with `{"id", "number", "submitted_at", "confirmation": {"type", "message", "redirect_url"}, "form_open", "editable_until"}`.
The same `submission_key` from the same principal returns the stored response with `200`. The server checks
`form_open` and `editable_until` after the write and again on replay. When the last slot is taken,
`form_open` is false and `editable_until` is null. Hide both the edit and submit-another actions in that case.
Inside one transaction the
server locks the form row, re-checks status, access, eligibility, version, placement, answers and capacity, consumes
the verification proofs (rolled back if the submit is refused later, and consumed before the limit check, so a
forged proof cannot probe whether an address already responded), assigns the per-form number, attaches the uploads
and deletes the member's draft. Submitting never writes to the account, never sends email and never enqueues a job.

## Own response and saved progress

Only on Login Required and Restricted forms (responses are linked to the account there).

- `GET /dynamic-forms/<slug>/responses/<uuid>/` → `{"id", "number", "answers", "verified_fields", "files", "version",
  "editable_until", "form_open", "can_edit"}`. `answers` uses the submit encoding. An account-linked email/phone maps to the
  member's current contact with that value. A cleared selection returns `{"contact_id": null}`. A deleted
  contact is omitted. Leave both blank when editing. Check `can_edit` again before opening the editor.
  `verified_fields` lists previously verified typed contacts
  by question id. The server compares the submitted value to the stored answer before reusing verification.
  `files` is
  `{"<item id>": [{"upload_id", "name", "size", "content_type"}]}` for the files in the current answers, so the
  edit view shows real file names. Only the owner gets it (`404` otherwise; guest
  responses are never reachable).
- `PUT` the same URL with `{"version_id", "answers"}` while the **current** version allows editing, `now <
  edit_until` and the form is open (`409 edit_not_allowed` / the status code otherwise). It validates against the
  current published version, applies the submission limit excluding itself, stores the previous answers as a
  revision and returns the submit body with `200`. An attached file may be kept across versions on the same
  response and question if it passes the current rules. Temporary uploads are bound to the original version.
- Both drafts and own responses preserve an explicit `null` for a cleared question that supports defaults.
  Keep it empty when restoring. A missing question, such as one added in a later version, starts at its default.
- `GET|PUT|DELETE /dynamic-forms/<slug>/draft/` exists only when the current version allows save and resume (`404`
  otherwise). Send `PUT {"version_id", "submission_key", "answers"}` with the key intended for the eventual
  submission. A delayed save after that submission receives `409 already_submitted`. Starting another response
  creates a fresh key. Older clients may omit it. The draft holds up to 200 KB of known answers without account
  values or proofs. Account contacts use `{"contact_id"}` only. Send only completed uploads.
- `GET`, `PUT` and the `draft` in `/me/` return `{"answers", "updated_at", "version_id"}` with two optional fields.
  `files` has the same shape as the own response metadata. It includes only usable temporary uploads for the same
  member, form, published version and question. `unavailable_file_fields` lists question labels to show when files
  could not be restored. Saving does not extend the 24-hour lifetime of a temporary upload.

## Uploads

Before parallel uploads or code sends, share a single credentialed `POST /dynamic-forms/<slug>/session/` with
an empty JSON object. Wait for `204` and send the resulting cookie with each request. The public definition stays
cacheable and sets no guest cookie. The session response is private and carries no identity data.

`POST /dynamic-forms/<slug>/uploads/` (multipart `version_id`, `field_id`, `file`) →
`201 {"id", "name", "size", "content_type", "expires_at", "scan_status"}`.

- The question must be a `file_upload` question of that version. A request whose `Content-Length` exceeds 26 MB is
  refused before the body is read.
- The extension must be one of the question's allowed types (`pdf`, `docx`, `xlsx`, `pptx`, `png`, `jpeg`, `txt`,
  `csv`), the size within `max_file_size_mb` (at most 25), and the content must match the type by magic bytes
  (OOXML files are checked with a bounded read of the ZIP directory; TXT/CSV must be UTF-8). Empty files are refused.
- Names are sanitized (NFKC, no path, control or bidi characters, at most 120 characters); the storage key is
  generated and never contains the name. Nothing returned contains a key or URL.
- Uploads are temporary for 24 hours and bound to form, version, question and principal. Quotas
  (`upload_quota_exceeded`): 20 uploads per guest per form per hour and 200 MB per guest per form per day; per form,
  2,000 unsubmitted uploads and 10 GB of them per hour. A guest principal is a browser session that costs nothing
  to replace, so one client source (a keyed hash of the client IP, stored only until the file is attached) may use
  at most 500 of a form's unsubmitted uploads and 2 GB of them per hour. This flood ceiling sits far above a campus
  burst (the campus shares one address); the user-facing quotas stay per principal. Removed and replaced files keep
  counting at their real size for the window. Older unsubmitted files of the same question make way (at most twice
  `max_files` are kept), so a reload never locks a question; the per-response total (`max_total_upload_mb`) is
  checked at intake and again at submit, together with `max_files`.
- `DELETE .../uploads/<uuid>/` removes one of the caller's own temporary uploads (the file is deleted at once).

## Form-scoped verification

Typed email and phone questions can require a code even for guests. A linked question with verification
**Required** and `accept_account_verified: false` requires a fresh code for each submission or edit. The destination
must match one of the signed-in member's verified contacts. A form proof never changes an account or signs anyone
in. Drafts save the contact selection without the proof.

- `POST .../verification/send/` with `{"version_id", "field_id", "destination"}` plus the ALTCHA proof fields of
  [Send verification](../operations/send-verification.md) (operations `dynamic_form.send_email_code` and
  `dynamic_form.send_phone_code`) → `200 {"detail": "Verification code sent.", "challenge_id": "<uuid>"}`. The
  destination is normalized with `normalize_dynamic_form_destination` (phones: US only, stored `+1XXXXXXXXXX`); the
  per-member email/SMS throttles apply to signed-in callers, and SMS uses the SMS readiness check and daily budget.
- `POST .../verification/verify/` with `{"version_id", "field_id", "destination", "challenge_id", "code"}` (six
  digits) → `200 {"verified": true, "challenge_id", "verification_token"}` (token for email only).

Codes use purpose `dynamic_form` (10-minute expiry, the usual cooldown, hourly cap and attempt limit). The proof's
context is `"dynamic-form:" + sha256("<form>:<version>:<field>:<principal>")[:48]`, so it is valid only for that
form, version, question and respondent, and it is consumed once, at submit. A new send replaces only the caller's
own earlier code for the same context (one active SMS challenge per number and context): a stranger sending a code
to the same number or address never expires another respondent's pending or verified proof. The email resend
cooldown and hourly count are per address and context; the send-verification guard's per-destination cooldown and
hourly limit, and the SMS per-number hourly cap, still apply across all callers.

## Account updates from a form

Account-linked fields change the account only through the existing authn endpoints, never through a submit:

- Name, organization and job title: the step-up endpoints `POST /authn/profile/step-up/request-code/`,
  `POST /authn/profile/step-up/verify-code/` and `PATCH /authn/profile/verified-update/` (one code to an already
  verified email **or** phone of the account, then a 10-minute grant). See
  [Verified profile updates](auth-and-mail.md#verified-profile-updates-step-up).
- Contacts: the account page's own [contact email](auth-and-mail.md#contact-emails) and contact phone endpoints
  (create with `subscribe: false`, request and confirm verification).

Semantics and UI copy: [Account-linked fields](../architecture/dynamic-forms.md#account-linked-fields).

## Admin endpoints

Admin JSON endpoints live under `/admin/dynamic_forms/` and use the admin session: `dynamicform/picker-options/`
(the CMS block picker's form list), `dynamicform/preview-definition/?slug=` (the draft in the definition shape, for
previews; scope `staff-polling`), and the export status poll `dynamicformexport/<uuid>/status/` (requester only,
`staff-polling`). Attachment downloads, export downloads and design import/export are `staff-bulk`. See
[Dynamic forms](../staff/09-dynamic-forms.md) for what they do.
