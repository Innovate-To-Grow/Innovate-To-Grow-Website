# Django Admin

Admin interface customization, theme configuration, and extension patterns.

## Unfold theme

The admin uses the [Unfold](https://github.com/unfoldadmin/django-unfold) theme with a custom OKLch color palette (purple primary). Configuration is in `src/config/settings/base/integrations/admin/layout/theme.py`.

### Base classes

All admin classes **must** inherit from `apps.core.admin.BaseModelAdmin` or `ReadOnlyModelAdmin`, not Django's stock `ModelAdmin`. This ensures consistent theming and behavior.

`BaseModelAdmin.lookup_allowed` also refuses changelist query-string lookups on secret-looking field names (`SENSITIVE_FIELD_RE`, for example `?password__startswith=a` or `?private_key__regex=…`) with `400`, so the result count can never be used to guess a stored secret one character at a time.

```python
from apps.core.admin import BaseModelAdmin

class MyModelAdmin(BaseModelAdmin):
    ...
```

`ReadOnlyModelAdmin` is a `BaseModelAdmin` with no add, change or delete, so none of those asks for the typed confirmation. A read-only page whose list action does change something sets `require_action_confirmation = True`: choosing the action then opens the same type-to-confirm page as any other admin's list action (the word is the model's name), while `ADMIN_REQUIRE_CONFIRMATION` is on (it is in production). Background Jobs (retry) and CSS History (restore) do. Do not set `require_confirmation = True` for this: it would also hold a delete POST on the confirmation page, ahead of Django's own check of the delete permission.

### Sidebar organization

The admin sidebar is organized into nine sections. Every Admin sees every section: there is one Admin tier, and each entry uses the same visibility rule.

| Section | Entries |
|---------|---------|
| Content Management System | Page Content, Route Redirects, News Management, Page Analytics, Dynamic Forms |
| Events | Events & Registrations, Current Projects & Schedule |
| Projects | Projects, Project Resources |
| Members & Authentication | Members, Emails & Phones, Admin Invitations |
| Broadcast Delivery | Delivery Operations, Email Sending Method, Broadcast Campaigns, Inbox |
| Helpdesk | Queue, Settings |
| System Intelligence | AI Providers, Assistant Settings, Usage & Logs |
| Site Settings | Site Maintenance Control, Service Credentials, Request Limits ([Request limits](../integrations/limits/request-limits.md)), MCP Connections, Legacy Viewer (only when the legacy viewer is enabled), Admin Log |
| Developer Tools | Background Jobs, Encryption Keys, Token Blacklist |

**Developer Tools** holds what the system keeps for itself, not content or settings an Admin edits:

- **Background Jobs** is the durable job queue (notification emails and texts, sheet syncs, inbox polling, bounce scans and more): each job's kind, status, attempts and last error, with an action that explicitly retries the selected failed or uncertain jobs (it asks you to type *background job* first, as list actions do elsewhere). The page is view-only.
- **Encryption Keys** lists the RSA keypairs that encrypt passwords in the browser. The active key rotates to a new row after one day (checked when the browser asks for the public key), and the worker purges retired keys after 48 hours.
- **Token Blacklist** has two tabs: **Outstanding Tokens** (every sign-in refresh token issued) and **Blacklisted Tokens** (those that can no longer be used: after a sign-out or a password change, or once a refresh has replaced them). Both pages are view-only (list, search, open a row): the sign-in, sign-out and password flows maintain these tables, and deleting a blacklisted row would make a revoked token usable again, so nobody can add, change or delete a row here, and there are no bulk actions. The pages are `src/apps/authn/admin/security/token_blacklist.py`; they replace the admin pages SimpleJWT registers for the same tables.

### Tab groups

Related models are grouped into tabs in the admin interface; a few pages sit in a row that belongs to a sibling page (Check-in Records beside Check-ins, Link Revocations at the end of the Broadcast Campaigns row, CSS History beside Footer under Page Content). Unfold moves the last tabs of a row that does not fit the window behind **···**, so the order of a row decides which ones those are; Link Revocations is last so that SMS Settings stays in view. Tab configuration is in `src/config/settings/base/integrations/admin/tabs/` (one module per app); the groups of Helpdesk, Dynamic Forms, MCP Connections, System Intelligence and Developer Tools are in `src/config/settings/base/integrations/admin/sections/`. For example, event-related models appear as tabs when viewing an event.

## Custom admin views

### Admin login

`AdminLoginView` (`src/apps/authn/views/admin/login/view.py`) replaces the default Django admin login at `/admin/login/`. It integrates with the platform's auth system.

Password guessing is bounded per account by the same lockout as member sign-in (`apps.authn.services.security.login_guard`: 10 failures per 15 minutes or 30 per UTC day, counted in PostgreSQL), never per client IP, so one admin's typos cannot lock out other staff on the campus network. The two password forms count separately:

- The email + password form counts on the submitted email, the same counter as the member login for that address. Anyone who knows a staff address can lock this form for it by failing on purpose (by design: an anonymous request can only be counted by the address it names).
- The remembered-admin form (it shows your name instead of an email field, and is offered to a browser holding the signed `i2g_last_admin_member` cookie from an earlier admin sign-in) counts on the member in that cookie, in a counter that no typed email or phone number can reach. Failed attempts against a staff address elsewhere do not lock it; only wrong passwords entered on that form do.

A locked form shows "Too many login attempts. Please try again later." even with the correct password, and a successful sign-in clears the counter of the form that was used. If the email + password form is locked for your address, use the remembered form in a browser you have signed in from before, or the email-code login, which this lockout never applies to. When a new admin code is refused because one was sent a moment ago and that code is still usable, the page opens the code step anyway ("If a code already reached this address, enter the most recent one below."), so requests made by someone else do not hold you on the first step. This narrows one lever and does not remove it. Someone who knows your address can still keep you out of the email-code login in two ways. The send limits (one code a minute, ten an hour per address) are shared by every code endpoint, so requests through the public sign-in can hold them; that is noisy, because each accepted request emails you. Wrong guesses from any browser use up a pending code; that is silent, causes no email, and can start from a refused request made while your code is pending, so a correct code may be answered "invalid or has expired". If that happens, the remembered form on a browser you have signed in from before is the path nobody else can interfere with; otherwise ask another administrator, and consider the off-campus edge rules in [WAF rate limits](../operations/waf-rate-limits.md). See [Auth & Mail](../api/auth-and-mail.md#login).

### Member and contact admin search

`MemberAdmin`, `ContactEmailAdmin` and `ContactPhoneAdmin` share `RankedSearchMixin`
(`src/apps/authn/admin/members/shared/search.py`). It runs Django's stock search first: every word of the term must match
one of the `search_fields` (`icontains`). Members search every contact email, first/middle/last name, `id`,
organization and title. On top of that:

- **Phone numbers, only for a phone-shaped term.** `ContactPhone.phone_number` holds national digits, so a typed
  number is matched by its digits (`phone_number__contains`). That happens only when the *whole* term is digits plus
  spaces and `( ) - . +`, with at least `MIN_PHONE_DIGITS` (3) digits.
  - A leading `+1`, or the `1` of an 11-digit `1XXXXXXXXXX`, is the US country code and is dropped. So
    `+1 555 123 4567`, `15551234567`, `(555) 123-4567` and partials such as `555123` or `555` all work.
  - A term with a letter or an `@` is never a phone search. Until November 2026 the member search reduced *any*
    term to its digits, so `jdoe32@example.edu` also listed every member whose phone contains "32". The member
    pickers (20 per page) then filled up with those and never showed the member.
  - Phone matches are OR-ed in from the same base queryset, so list filters still apply. The changelist
    de-duplicates a member who owns several matching phones.
- **Exact matches first.** Results are ordered by a `search_rank` alias, then by the list's own order:
  - 0: an address equal to the term, in any letter case;
  - 1: an address that starts with the term (a single word without `@` counts as the part before the `@`:
    `jdoe` ranks `jdoe@…` above `jdoe2@…`), or, for members, a phone equal to the term's digits;
  - 2: everything else.

  Contact Phones has no addresses: the number equal to the term's digits is its tier 0, then everything else.

  A column sort the user picks (`?o=`) replaces the rank. `alias()` keeps the rank out of the paginator's
  `count()`. The rank's `EXISTS` subqueries are correlated on the indexed `member_id` foreign keys. On 6,000
  members, an area-code search (`209`, every member matching) took about 57 ms for a ranked page of 50 on
  PostgreSQL 16, against 26 ms before.
- **Member pickers.** Django's `AutocompleteJsonView` calls `MemberAdmin.get_search_results`, so every
  `autocomplete_fields = ["member"]` picker (Contact Emails, Contact Phones, Event Registrations) gets the same
  results and order.
- Contact Emails has no phone search. Contact Phones searches its own `phone_number` the same way, which also makes
  formatted numbers findable there.

`phone_number` is indexed, but a leading-wildcard `contains` can't use a btree index. The contact tables are small; a
`pg_trgm` GIN index is a possible future optimization. Not changed: the `id` field still matches any part of the
Member UUID, so a short term made only of the letters a–f and digits can also match a few UUIDs.

### Member flags, list filters and the primary-email switch

Also in `src/apps/authn/admin/members/` (details in
[Member & Mail Tools](member-and-mail-tools.md#account-active-verified-and-subscribed)):

- `shared/filters.py`: `SimpleListFilter`s built on `EXISTS` subqueries over the member's own rows, so a filter never
  duplicates a member. Members: Account active, Primary email, Unverified emails, Newsletter, Phone, Account type
  (Admin / Regular member). Contact Emails:
  Verified (sign-in), Subscribed (newsletters), Member account; Contact Phones: Member account.
- `shared/help_texts.py`: the "Account active" and "Admin" labels and the help text of every flag, applied through the admin forms'
  `Meta.labels` / `Meta.help_texts` (Django uses them for read-only fields too), so no model field or migration
  changes.
- `shared/sign_in_warning.py`: warns, never blocks, when a save, a bulk "mark unverified" or a delete leaves a member with no
  verified email or phone. `get_confirmation_diff` adds the warning as a row of the type-to-confirm page; `save_related`
  / `save_model` / the actions add a message after the write.
- `primary_switch/switch.py` (+ `primary_switch/notes.py`, template `admin/authn/member/switch_primary.html`): the **Switch
  primary email** detail action and its page, shown on every member's page to every Admin (Unfold wraps the
  detail-action URL in `admin_view`, which admits active Admins only). The write goes through `apps.authn.services.contacts.primary_switch` (member lock, fingerprint,
  history).
- `member/lockout.py`: the Admin lockout rules on the Member admin (`MemberAdminLockoutMixin`): your own page shows
  Admin and Account active read-only, the change form refuses unticking either when it would remove your own Admin
  account or the last active Admin, and the delete page, `delete_model`, `delete_queryset` and **Delete selected
  members** refuse the same removals (the bulk **Deactivate selected members** checks the whole selection too). The
  rules themselves are in `apps.authn.services.members.admins`.

### Email campaign admin

`EmailCampaignAdmin` (`src/apps/mail/admin/campaign/admin/`) provides:
- Inline recipient logs
- Campaign status display
- Gmail template import action
- **Resume paused recipients** action: sends the recipients a delivery limit paused
  ([Delivery rates](../integrations/limits/delivery-rates.md)); the SMS campaign admin has the same action
- Audience selection by type

### Event admin

Event admin includes:
- Registration management with filtering
- Inclusive start/end dates for single-day and multi-day events
- Safe prefill from an existing event when creating a new event; identity, registration availability, and sync state are reset before review
- Google Sheets sync actions (registration sync, full replace)
- Check-in record management

**Registration open** controls whether the event appears in public registration and accepts new registrations. Multiple events can be open at the same time; there is no separate featured/live Event flag. Schedule and current-project selection are managed independently through `CurrentProjectSchedule`.

### Current Project and Schedule admin

One `CurrentProjectSchedule` row per event schedule (typically per year), each with its own Google Sheet ID and
worksheet GIDs. Exactly one row is **Active**: it backs `/schedule` when no schedule is selected,
`/event/projects/` and the assistant context. All rows can be selected from CMS embed widgets and their blocks
(see [content management](content-management.md#embed-widget-blocks-and-schedule-selection)).

The changelist's overview (Current Schedule card, **Pull** button, **Auto Sync** form, winners and project
tables) shows the **Active** row. When only one row exists it is shown even if it is not active, so a freshly
added schedule is visible before you activate it; with several rows only the active one is shown.

- **Pull Current Projects & Schedule** (changelist button) syncs the row shown in the overview from its sheet
  (the active row, or the only row when there is just one)
- **Sync from Google Sheets** (per-row action, also on the change form) syncs that row from its own sheet
- **Agenda items** (change form) are the rows of the schedule page's **Expo: Posters and Demos** and **Awards &
  Reception** tables — time, title and location, ordered by *Display order* (unique per table). Leave it blank on a
  new row to add the row at the end; rows can be swapped, shifted or moved to the other table in one save. The tables'
  *Room:* header shows the location of the first row. Syncs seed the defaults once and never overwrite your edits; delete
  every row of a table to hide it
- **Auto Sync** + interval are per row; `python manage.py sync_schedule` honours them for every row. A row that
  stops being active (you activate another schedule — a one-step change that archives the previous row — or untick
  **Active**) has Auto Sync switched off; re-enable it per row on purpose
- **Winners display** (per-row action, also on the change form and in its *Winners* row) opens the page below

#### Winners display

Each schedule's **Winners display** page sets its winners section wherever the schedule appears: `/schedule` and
every CMS page that embeds it. The change form keeps a one-line summary in its *Winners* row (for example
"Hidden · Card style · Custom labels: CSE · Text sizes: heading large · 2 custom HTML blocks") and the button to the
page.

- **Show winners on the site** is the reveal (it used to be on the change form). While it is off, visitors see no
  winners section and the public API sends no winners ([events API](../api/events.md#get-eventschedule)).
- **Heading** (blank for "Winners!") and **Add the event name after the heading**.
- **Show the grand awards** and their style: **Line** (the original look), **Large** (bigger text with a rule in
  the class colour) or **Card** (each award on its own card, in the class colour).
- **Award labels**, one per class on the schedule or with a grand winner. A typed label wins; leave it blank for
  the name in the sheet's `Award:` row, else a neutral default. The hint under each field says which one the site
  shows.
- **Show the track winners**.
- **Text sizes**: one drop-down each for the **Heading** (with the event name after it), the **Grand award labels**,
  the **Grand award winners** and the **Track winners** (each class's heading and each track's number, topic and
  winning team): *Small*, *Default*, *Large* or *Extra large*. Each size scales its text on top of the grand-award
  style, so it works with Line, Large and Card and on phones: Small is 87.5%, Large 125% and Extra large 150% of the
  size that style gives it, and Default keeps the original look. A label and its winner take their own sizes, in every
  style. The preview follows each change.
- **Custom HTML**: up to 10 blocks of your own HTML inside the section (**Add HTML block**). Each block has a
  **Position**: *Before the heading*, *After the heading*, *After the grand awards*, *Before the track winners*,
  *After the track winners* or *At the end of the winners section* (the order they render in; blocks at the same
  position keep their order on the page; **Move up** and **Move down** change it). **Show this block** switches it off
  without losing it, and **Remove** deletes it. A new block starts with a commented example, a thank-you box with a
  link that uses the site's `itg-well` style and the event's name, ready to edit. Up to 20,000 characters per block.
  Above each HTML box:
  - **Start from an example** puts a ready-made block in the box: *Big congratulations banner* (white on navy),
    *Winner spotlight card* (the first grand award's name and project on a card) or *Sponsor thank-you line*. It asks
    first when the box holds HTML of your own.
  - **Insert synced info** has a button for each piece of synced info, showing its value now, for example
    "Winner 1 — CAP-202: Once Upon a Spine" (the track winners are folded away under *Track winners*). A button adds
    a short code such as `{{winner 1}}` where the cursor is in the box, or at the end if you have not clicked in it.

  The site shows each code's value in its place, so a block stays right after the next sync. The table under the
  blocks (**Synced info you can insert, and what it shows now**) lists every code with its value for this event:

  | Code | Shows |
  |------|-------|
  | `{{event_name}}` | the event's name |
  | `{{heading}}` | the section's heading |
  | `{{winner N}}` | grand award N's winning team and project, as the section shows it (N counts the grand awards in the order the section lists them) |
  | `{{winner N name}}` | only the project's name, the part after the team number and colon ("Once Upon a Spine" for "CAP-202: Once Upon a Spine"); a winner with no team number in front shows whole |
  | `{{award N}}` | grand award N's name as the section shows it: typed on this page, else the sheet's, else the default |
  | `{{track winner N}}` | the winning team and project of track winner N (N counts the track winners as the section shows them, class by class) |
  | `{{track N}}` | that winner's track as its card shows it, "Track" and the track's number ("Track 3") |
  | `{{track N topic}}` | that winner's track topic |

  Capitals, spaces, underscores and hyphens make no difference: `{{Winner 1}}`, `{{winner_1}}` and `{{winner1}}` are
  the same. The values come from the winners whether or not their part of the section is shown. A code that matches
  nothing (a typo, or `{{winner 9}}` with fewer grand awards) shows nothing on the site; the preview says which codes
  match nothing, above the section, and visitors never see that warning.

Custom HTML is stored as typed (comments included) and cleaned every time the site or the preview sends it, by the
same sanitizer as CMS rich text: headings, paragraphs, lists, links, images, tables, `class="…"` and iframes from a
host listed under **CMS Embed Allowed Hosts** stay; scripts, `style="…"`, `on…=` attributes and `javascript:` links
are left out, so style a block with the site's classes or with Site Settings custom CSS. The notes under the preview
name what the site leaves out of each block, and a block that is empty once cleaned is not shown. The values of the
codes go in as plain text after this cleaning, and the site cleans the result once more, so a winner's name can't add
markup or a link of its own. A position beside a part that is hidden
(grand awards or track winners switched off, or none synced yet) keeps its place, so the blocks keep their order
around the parts that are shown. Blocks show only inside a winners section that visitors see (Show winners on and
winners to show), and until then the public API sends none of them, so a congratulations block can be drafted ahead
of the reveal.

The preview beside the form is the site's own winners section (the frontend's `/_winners-preview`, framed at
`FRONTEND_URL`) with the unsaved settings, at desktop, tablet or phone width. It stays in view while you scroll down
the form, and a preview taller than the window scrolls inside its own panel; in a window 1100px wide or less it sits
above the form and scrolls with the page. Each change has the server check the settings as Save would and send the
schedule's winners; it writes nothing. The notes under the preview say where each label comes from and why visitors
would not see the section (Show winners off, no winners synced, everything hidden). When the frontend can't be
reached the page says so, and Save still works; in local development start it with `npm run dev`.

**Save** writes only Show winners and the display settings, and a save that changes nothing writes nothing. Only a
Save that turns **Show winners** on or off asks for a typed confirmation, as the admin's other typed confirmations do
while `ADMIN_REQUIRE_CONFIRMATION` is on (it is in production): as soon as the checkbox differs from the saved value, a
box under it asks for **show winners** (turning it on) or **hide winners** (turning it off). Without the phrase the
page comes back as submitted, says so, and saves nothing. Every other change saves in one click without the change
form's type-to-confirm step, and the preview never asks. Visitors see a saved change within about 1–6 minutes (the
CDN cache).
The schedule stores only the settings that differ from the defaults; **Reset to defaults** puts the form back to
the original look, text sizes included (it leaves Show winners and the custom HTML blocks alone), and saves nothing
until Save. Opening the page needs view
permission on the schedule; the preview and Save need change permission (the schedule admin grants both to
Admins only). A CMS embed block's **Winners** hidden-section preset still hides the whole section on its page.

Registration form settings use **Prompt for Phone Number** and **Verify phone**. Verification is disabled and cleared when the phone prompt is off. Registration exports provide separate **Event Start Date** and **Event End Date** columns.

### Project admin

Semester admin includes:
- Project import from CSV
- Filtering by semester, class code, track

## CKEditor 5 integration

Rich text editing for CMS block content and email campaign bodies.

**Configuration:** `src/config/settings/base/integrations/editor/__init__.py`

- Toolbar: heading, bold, italic, link, list, image, table, blockquote, code, alignment
- File uploads: `/ckeditor5/` endpoint, restricted to staff users
- Storage: uses the active file storage backend (local or S3)

## Adding new admin pages

1. Create an admin class inheriting from `apps.core.admin.BaseModelAdmin`
2. Register it in the app's `admin.py`
3. Add it to the appropriate sidebar section in `config/settings/base/integrations/admin/layout/navigation.py`
4. If it should appear in a tab group with related models, add it to the app's module in `config/settings/base/integrations/admin/tabs/` (list the model in the group's `models` and give it a tab in `items`)

A test (`apps.core.tests.project.config.admin.test_every_admin_model_is_reachable`) fails until every registered model is linked from the sidebar or from a tab row.

## Related pages

- [Content Management](content-management.md) — CMS workflows
- [Member & Mail Tools](member-and-mail-tools.md) — Member and email admin
- [Architecture: Backend](../architecture/backend.md) — Settings structure
