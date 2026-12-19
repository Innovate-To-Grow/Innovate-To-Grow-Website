# Events API

Event registration, ticketing, schedule, and check-in endpoints. All under `/event/`.

## Overview

The event system manages the Innovate To Grow showcase event lifecycle: registration with custom questions, ticket generation with barcodes, schedule display, and day-of check-in scanning. `Event.registration_open` is the sole event-registration availability flag, and multiple events can have it enabled at the same time. Schedule and current-project selection remain configured separately through `CurrentProjectSchedule`.

## Code locations

| Concern | Path |
|---------|------|
| Views | `src/apps/event/views/` |
| Serializers | `src/apps/event/serializers/` |
| Services | `src/apps/event/services/` |
| Models | `src/apps/event/models/` |
| URLs | `src/apps/event/urls.py` |

## Key models

| Model | Purpose |
|-------|---------|
| `Event` | Event configuration (name, slug, inclusive start/end dates, location, registration settings) |
| `EventRegistration` | One registration per member per event, with ticket code and custom answers |
| `Ticket` | Ticket types (free, paid, VIP, etc.) |
| `Question` | Custom registration form questions (stored as JSON answers) |
| `CheckIn` | Check-in configuration for an event |
| `CheckInRecord` | Individual check-in records linked to registrations |
| `CurrentProjectSchedule` | Schedule configuration (links to event and semester) |
| `EventScheduleSection` | Time blocks within the schedule |
| `EventScheduleTrack` | Parallel presentation tracks (by room) |
| `EventScheduleSlot` | Individual presentation or break slots |
| `EventAgendaItem` | Expo / Awards agenda rows shown on the schedule page (edited in the schedule admin) |

Event-bearing registration and ticket responses expose `date` as the inclusive start date and `end_date` as the inclusive end date. For a single-day event the values are equal. Calendar downloads convert the inclusive end date to the next day when emitting the exclusive end required for an all-day calendar event.

## Endpoints

### Registration

#### `GET /event/registration-options/`

Returns one open event's registration form structure: available ticket types, custom questions, the event date range, and independent contact collection, verification, and requiredness settings.

| Contact | Collect | Verify if provided | Required |
|---------|---------|--------------------|----------|
| Phone number | `collect_phone` | `verify_phone` | `require_phone` |
| Secondary email | `allow_secondary_email` | `verify_secondary_email` | `require_secondary_email` |

Verification and requiredness can only be enabled when collection is enabled. With collection enabled, an optional contact may be left blank even when verification is enabled. A supplied contact must have a valid format and, when verification is enabled, a valid verification proof. Requiredness alone does not require verification. Secondary email must differ from the member's primary email, ignoring case.

Authenticated responses retain `member_emails` and `member_phone`, and add `member_secondary_email`: either `null` or `{ "email_address": "personal@example.com", "verified": true }`. `member_primary_email` identifies the actual primary email, or an empty string when none exists; the first item in `member_emails` is not necessarily a primary email. Profile contacts are explicit form prefills; submitting a blank optional contact does not silently refill it from the account. The server independently checks account contact ownership and verification on submission.

**Query parameters:**
- `event_slug` — preferred event selector.
- `event` — legacy alias for `event_slug`.

When no event slug is provided, legacy behavior is preserved only if exactly one event is open for registration. If multiple events are open, the endpoint returns `400` with `detail: "Please choose an event."` and an `events` list.

**Permission:** AllowAny

#### `GET /event/registration-events/`

Returns all events with `registration_open=true`, sorted by start date then name. Each event includes `date` and `end_date`. If the request includes a valid authenticated user, each event also includes that user's existing registration for the event, or `null`.

**Permission:** AllowAny

#### `POST /event/registrations/`

Creates an event registration for an event whose `registration_open=true`.

**Request:**
```json
{
  "event_slug": "demo-day",
  "ticket_id": "<ticket_id>",
  "attendee_first_name": "Jane",
  "attendee_last_name": "Doe",
  "attendee_organization": "Example Co",
  "attendee_secondary_email": "personal@example.com",
  "secondary_email_verification_challenge_id": "<uuid>",
  "secondary_email_verification_token": "<short-lived-token>",
  "attendee_phone": "",
  "answers": [
    {"question_id": "<uuid>", "answer": "Computer Science"}
  ]
}
```

**Behavior:**
- Generates a unique ticket code (`I2G-{random}`)
- Creates durable ticket-email and registration-Sheets jobs in the same
  database transaction as the registration
- The worker sends the barcode email and idempotently syncs the bounded
  registration snapshot to Google Sheets
- One registration per member per event (unique constraint)
- The same member can register once for each different open event
- Optional contact fields may be omitted or set to an empty string. Collected values are validated against the selected event's current settings.
- A member's own matching verified account contact can be reused without another code. Otherwise secondary-email verification requires both its challenge ID and verification token; phone verification uses `phone_verification_challenge_id`.
- Verification proofs are bound to the member, event, purpose, and normalized contact. Proof consumption, registration, account synchronization, and durable delivery jobs commit atomically; failure rolls them back together.
- Contact synchronization preserves trusted verification and never transfers a contact owned by someone else. Sending or checking a registration code does not create or update account contacts.
- A secondary email new to the account becomes the member's one secondary address; an earlier secondary address becomes `other` (as the member import does), so the next registration form prefills the address just used.
- Registration responses include `phone_verified` and `secondary_email_verified`; they never return submitted verification tokens.
- Missing, expired, or invalid required proofs return `400` with a descriptive `detail` and `code` of `phone_verification_required` or `secondary_email_verification_required`. Clients clear that contact's stale verification state and allow a new code request without clearing its value.

**Barcode format:** `I2G|EVENT|{event_slug}|{ticket_code}`

#### `POST /event/send-secondary-email-code/`

**Permission:** Authenticated

Request: `{ "event_slug": "demo-day", "email": "personal@example.com" }`, together with the shared send-verification proof fields for operation `event.send_secondary_email_code`. The event must be open and have both secondary-email collection and verification enabled.

Returns `email` and `challenge_id` through the standard guarded-send response. The frontend uses `withVerifiedSend` for preflight, idempotency, and retry handling. Existing email delivery, resend cooldown, destination quotas, and per-member limits apply.

#### `POST /event/verify-secondary-email-code/`

**Permission:** Authenticated

Request: `{ "event_slug": "demo-day", "email": "personal@example.com", "challenge_id": "<uuid>", "code": "123456" }`.

Success returns `{ "email": "personal@example.com", "verified": true, "challenge_id": "<uuid>", "verification_token": "<short-lived-token>" }` plus a descriptive `detail`. Submit the challenge ID and token with registration. Editing the email or switching events invalidates the frontend's stored proof. Codes and tokens expire and cannot be replayed.

### Contact settings migration

Existing events initialize `require_phone` from their previous `verify_phone` value, preserving required phone entry. Secondary email remains optional and unverified by default. New events default all contact settings to false; existing registrations are not retroactively marked email-verified.

The additive migrations retain database defaults for old-version inserts and preserve the earlier event schema's deferred compatibility columns. During a future mixed-version rollout, contact settings must be edited through the new admin: an older admin cannot clear the new required flags, and conflicting edits are rejected atomically by database constraints. This change does not deploy or modify any production event settings by itself.

### Tickets

#### `GET /event/my-tickets/`

Returns the authenticated user's event registrations with ticket details.

**Permission:** Authenticated

Ticket confirmation emails no longer use a dedicated `/event/ticket-login/` endpoint. They embed a unified login link (`/login-link#token=...`, validated by `POST /mail/login-link/`; the legacy `?token=...` query form is still accepted) whose validity and reuse policy come from the event (`ticket_login_validity_days`, `ticket_login_reusable`) and which redirects to `/event-registration?event=<event-slug>` after login. See [auth-and-mail.md](auth-and-mail.md).

The link signs its holder in, so it goes only to the registration's own address (`attendee_email`) and to a secondary address with `secondary_email_verified` true. A secondary address nobody verified gets the same ticket in a separate email, sent once after the main one is accepted, whose button opens `/event-registration?event=<event-slug>` without a token (the visitor signs in as usual); that copy is best effort and never marks the ticket email failed. A registration with no email address at all (a phone-only registrant) gets no ticket email: nothing is sent, no link is issued and no error is recorded.

### Schedule

#### `GET /event/schedule/`

Returns the selected `CurrentProjectSchedule` (or the active/default schedule when no `schedule_id` is supplied): sections (time blocks), tracks (rooms), slots (presentations), and the `expo` / `awards` agenda tables.

**Query parameters:** `schedule_id` (optional UUID) — any `CurrentProjectSchedule` row, active or not (e.g. a previous year). An unknown id returns `404 {"detail": "No schedule configured."}`; a schedule that has never been synced returns `404 {"detail": "No schedule available."}`. CMS embed widgets and their page blocks use this to show different years side by side.

**Permission:** AllowAny

**Response structure** (abridged: one section, track and slot, one project):
```json
{
  "event": {
    "id": "<uuid>",
    "name": "2026 Fall I2G Event",
    "date": "2026-12-11",
    "location": "Conference Center",
    "description": "A day of capstone presentations."
  },
  "show_winners": true,
  "grand_winners": [
    { "section": "CAP", "winner": "CAP-202: Once Upon a Spine", "award": "TriCal Engineering Award" }
  ],
  "winners_display": {
    "version": 1,
    "heading": "Winners!",
    "show_event_name": true,
    "grand": { "show": true, "style": "line" },
    "award_labels": {},
    "tracks": { "show": true },
    "custom_html": [],
    "sizes": { "heading": "default", "grand_label": "default", "grand_winner": "default", "track": "default" }
  },
  "expo": {
    "title": "EXPO: POSTERS AND DEMOS",
    "location": "Gym",
    "items": [{ "id": "<uuid>", "time": "9:00", "title": "Registration and Coffee", "location": "Gym" }]
  },
  "presentations_title": "PRESENTATIONS",
  "sections": [
    {
      "id": "<uuid>",
      "code": "CAP",
      "label": "Engineering Capstone",
      "display_order": 1,
      "start_time": "1:00",
      "slot_minutes": 20,
      "accent_color": "#DAA520",
      "max_order": 6,
      "tracks": [
        {
          "id": "<uuid>",
          "track_number": 1,
          "label": "Track 1",
          "room": "COB 102",
          "zoom_link": "",
          "topic": "Mechanics",
          "winner": "CAP-203: Power Aspire",
          "display_order": 1,
          "slots": [
            {
              "id": "<uuid>",
              "order": 1,
              "is_break": false,
              "display_text": "CAP-203",
              "team_number": "CAP-203",
              "team_name": "Power Aspire",
              "project_title": "...",
              "organization": "...",
              "industry": "...",
              "abstract": "...",
              "student_names": "...",
              "tooltip": "...",
              "project_id": "<uuid>",
              "is_presenting": true
            }
          ]
        }
      ]
    }
  ],
  "awards": { "title": "AWARDS & RECEPTION", "location": "Gym", "items": [...] },
  "projects": [
    {
      "id": "<uuid>",
      "track": 1,
      "order": 1,
      "year_semester": "2026-2 Fall",
      "class_code": "CAP",
      "team_number": "CAP-203",
      "team_name": "Power Aspire",
      "project_title": "...",
      "organization": "...",
      "industry": "...",
      "abstract": "...",
      "student_names": "...",
      "is_presenting": true,
      "tooltip": "..."
    }
  ]
}
```

`event` carries the schedule row's own name, date, location and description, which editors set in the "Event" fieldset of the schedule's admin change form. `date` is an ISO date (`YYYY-MM-DD`); `date`, `location` and `description` are empty strings when left blank (location and description are trimmed). The SPA shows the date (formatted like the other event pages, e.g. "Friday, May 1, 2026") and location under the title and the description as the lead paragraph, skipping empty values.

`show_winners` is the schedule's **Show winners** setting (the reveal), set on its **Winners display** admin page
(see [Django admin](../cms-admin/django-admin.md#winners-display)). While it is off the response carries no winners at
all: `grand_winners` is `[]`, every track's `winner` is `""` and `winners_display.custom_html` is `[]`, so nobody can
read them (or a congratulations block naming them) from the API before the reveal. Once it is on, `grand_winners` lists the grand awards the last sync read from the sheet's `Award:` rows, as
`{"section": "CAP", "winner": "CAP-202: Once Upon a Spine", "award": "TriCal Engineering Award"}`, and each track's
`winner` is its winning team. `award` is the award's name from the sheet
(see [the sheet structure](../integrations/google-sheets/data-flow.md#sheet-structure)); it is an empty string when
the row names none, and it is missing on schedules last synced before it existed.

`winners_display` is how the winners section looks, set on the same page. It is always complete: the defaults (today's
look) fill every key the schedule has not changed, so a schedule nobody customised returns exactly the object above.

| Key | Values | Default |
|-----|--------|---------|
| `version` | `1` | `1` |
| `heading` | text, at most 60 characters | `"Winners!"` |
| `show_event_name` | the event's name after the heading | `true` |
| `grand.show` | show the grand awards | `true` |
| `grand.style` | `line` (one line per award), `large` (bigger text with a rule in the class colour), `card` (a card per award) | `line` |
| `award_labels` | a label per class code (`{"CSE": "TriCal Software Award"}`), at most 80 characters each | `{}` |
| `tracks.show` | show the winning team of each track | `true` |
| `custom_html` | the admin's HTML blocks, at most 10: `{"id", "position", "html", "enabled"}` (see below) | `[]` |
| `sizes.heading`, `sizes.grand_label`, `sizes.grand_winner`, `sizes.track` | the text size of the heading, the grand awards' labels, the grand awards' winners and the track winners: `small`, `default`, `large` or `extra_large` (see below) | `default` |

`custom_html` lists the blocks of HTML the admin added to the section, each at one of six points. In the order they
render: `before_heading`, `after_heading`, `after_grand_awards`, `between_grand_and_tracks` (after the grand awards,
before the track winners), `after_track_winners`, `end_of_section`. Blocks at the same point render in list order. Each
point has a fixed place in the section, so a point beside a hidden part (grand awards or track winners switched off, or
none synced yet) stays where it is: its blocks keep their order among themselves and around the parts that are shown,
and nothing moves elsewhere. The response holds only what visitors see. Blocks are sent only while the SPA shows the
section (`show_winners` on and something to show, the rule below), so they never make the section appear on their own
and a draft such as "Congratulations to …" stays private until then; otherwise `custom_html` is `[]`. A sent block is
switched on, its `html` cleaned by the CMS rich-text sanitizer (no scripts, `style=`, `on…=` handlers or
`javascript:` links; comments removed), and not blank once cleaned, so `enabled` is always `true` here. The SPA
cleans the HTML once more before rendering it (`SafeHtml`).

A block's `html` may name synced info in double curly brackets, which the API sends as typed: `{{event_name}}`,
`{{heading}}`, `{{winner N}}`, `{{winner N name}}`, `{{award N}}`, `{{track winner N}}`, `{{track N}}` and
`{{track N topic}}` ([the list and what each shows](../cms-admin/django-admin.md#winners-display)). The SPA fills them
in when it renders the section, from the same payload (`winnersPlaceholders.ts` in
`pages/src/routes/events/SchedulePage/winners/`), so the site and the admin's preview always agree. Reading is
forgiving (case, spaces, underscores, hyphens and leading zeros are ignored), a word with `{`, `}`, `<`, `>` or quotes
in it, or longer than 60 characters, is not a code, and each value goes in HTML-escaped, so it stays text even inside
an attribute, before `SafeHtml` cleans the result. A code that matches nothing renders as nothing; only the admin's
preview lists those codes. N counts the grand awards in `grand_winners` order, and the tracks with a `winner` class by
class in the page's class order.

`sizes` scales each part's text by a factor the SPA owns (`TEXT_SIZE_SCALE` in
`pages/src/routes/events/SchedulePage/winners/winnersModel.ts`): `small` 0.875, `default` 1, `large` 1.25,
`extra_large` 1.5. The factor multiplies the size the page and the grand-award style already give that text, so it
works with every style and on phones:

| Part | Elements | Size before the factor |
|------|----------|------------------------|
| `heading` | the heading and the event name after it | the h2 size, `--itg-font-size-h2` (28px), on phones `--itg-font-size-h2-mobile` (28px) |
| `grand_label` | each grand award's label | Line and Large: the size of its line; Card: `--itg-font-size-small` (14px) |
| `grand_winner` | each grand award's winning team | Line: `--itg-font-size-body` (16px); Large: 20px, 18px up to 720px; Card: 22–26px with the width |
| `track` | each class heading and each track's card: number, topic, winning team | 16px, the topic 14px |

So a large card label is 17.5px and an extra-large Line winner 24px. A label and its winner keep their own factors (in
Line and Large the label sits inside the winner's line and is scaled relative to it). A part at `default` is exactly
today's look: the SPA adds nothing for it.

The SPA labels a grand award with the label typed for its class in `award_labels`, else the sheet's `award`, else a
sponsor-neutral default for the class (CAP and ENGSL "Engineering Award", CSE "Software Award", CEE "Civil &
Environmental Award", else "Grand Award"). It shows the winners section only when `show_winners` is on and the
section has something to show: grand awards that are shown and exist, or track winners that are shown and exist. The
schedule row stores only the values that differ from the defaults, and the server drops unknown keys and replaces an
invalid value with its default, so an older frontend and a newer backend read each other's settings safely. An
invalid custom HTML block (one with an unknown position, say) is dropped, and a block whose `enabled` is set to
anything but `true` is off. The response's `ETag` comes from its content, so a changed setting changes it.

`expo` and `awards` come from the schedule's `EventAgendaItem` rows, which editors maintain in the schedule's admin change form (a sync only seeds them on a schedule's first run). Each table's `location` is the location of its first item, and a table with no items is not rendered by the SPA.

#### `GET /event/projects/`

Returns the current event with associated projects (linked via `CurrentProjectSchedule` → `Semester`).

**Permission:** AllowAny

`CurrentProject` ids are used by the projects app too. `GET /projects/all/` (the `/all-projects` page) lists the
active schedule's projects that are not archived yet ahead of the archive, and AI search with `scope: "all"` ranks
them; `/projects/{id}/` resolves one from any schedule, and a curation (`/projects/past-shares/`) may hold one. Once
the past-projects sync imports a team's semester, each of these shows the team's archive project instead. The projects app reads them
only through `apps/event/services/current_projects/` (`find_current_projects`, `active_schedule_references`). See
[Projects](projects.md).

### Check-in

#### `POST /event/check-in/scan/`

Scans a barcode/QR code to check in a registrant.

**Permission:** Staff only

#### `GET /event/check-in/status/`

Returns check-in statistics for the current event.

**Permission:** Staff only

### Phone verification

Used when **Prompt for Phone Number** and phone verification are both enabled for the event.

#### `POST /event/send-phone-code/`

Creates and sends a durable SMS verification challenge. Returns
`challenge_id`; the challenge is bound to the event-registration purpose and
event context. New clients send
`{ "phone": "...", "region": "1-US", "event_slug": "<event>" }`.

#### `POST /event/verify-phone-code/`

Verifies `{ "phone", "code", "challenge_id", "event_slug" }` and moves the
event-bound grant to `VERIFIED`. Registration submits
`phone_verification_challenge_id`; its transaction performs the one-time
`VERIFIED → CONSUMED` transition, so a failed registration does not burn the
proof.

For the one-release compatibility window ending no earlier than 2026-10-23,
`event_slug` may be omitted only when exactly one open event requires phone
verification; the server binds the challenge to that unambiguous event.
Verification without `challenge_id` may likewise resolve the newest matching
challenge. New clients must send both fields.

## Google Sheets sync

Event registrations can be synced to a Google Sheet configured on the `Event` model:
- `registration_sheet_id` — Google Sheets document ID
- `registration_sheet_gid` — Specific worksheet GID

The PostgreSQL outbox worker serializes syncs per event, captures a cutoff,
inserts or updates managed cells by a protected `Registration ID` column, and
advances the cursor only after a confirmed write. Column metadata keeps field
identity independent of header wording or position. Configure timing and field
mappings through the Event **Manage sync** page. See
[Google Sheets Integration](../integrations/google-sheets/index.md) for
details.

## Related pages

- [Auth & Mail](auth-and-mail.md) — Ticket auto-login and email challenges
- [Projects](projects.md) — Project data displayed in schedule
- [CMS & Admin: Operations](../cms-admin/operations.md) — Event admin operations
- [Google Sheets Integration](../integrations/google-sheets/index.md) — Registration sync details
