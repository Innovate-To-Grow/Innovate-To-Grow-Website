# MCP server

A remote [Model Context Protocol](https://modelcontextprotocol.io) server that lets an AI client (Claude.ai, ChatGPT,
the Codex app, Claude Code) operate **I2G Admin** on behalf of one Admin. The AI searches, reads and edits records
through the same admin forms, validation, permission checks and save logic a person uses in the browser. The server
logs each tool call and lets an Admin roll back captured database changes from the call log.

- **Backend app**: `src/apps/mcp_server/`, mounted at the site root (`/mcp`, `/mcp/oauth/…`, `/.well-known/…`).
- **Admin**: Site Settings → **MCP Connections** (tabs *Connections*, *Approvals*, *Call log*, *Connect a client*).
- **Audience**: Admins who want to work in I2G Admin from an AI chat, and engineers maintaining the server.

There are no API keys or static tokens. A client connects with OAuth: the Admin pastes the MCP URL, signs in to
I2G Admin in the browser, and approves the connection on a consent page.

## URL

```
https://api.i2g.ucmerced.edu/mcp
```

Always the **backend** host, never the Amplify frontend host. OAuth discovery fetches `/.well-known/...` documents
from the MCP URL's host; on the frontend host those paths reach the single-page app, which answers with HTML and
breaks discovery. The URLs the server advertises (issuer, resource, metadata) all come from `settings.BACKEND_URL` and
are compared by clients as exact strings, so they are never built from the request's `Host` header and carry no
trailing slash.

| Path | What it is |
|---|---|
| `POST /mcp` | The MCP endpoint (Streamable HTTP, stateless, one JSON-RPC message per POST, JSON responses). `GET` and `DELETE` answer 405: the server keeps no sessions and never pushes |
| `/.well-known/oauth-protected-resource/mcp` | Protected-resource metadata (RFC 9728); also at `/.well-known/oauth-protected-resource` |
| `/.well-known/oauth-authorization-server` | Authorization-server metadata (RFC 8414) |
| `/mcp/oauth/authorize` | Starts a grant: checks the client, then the Admin signs in and consents |
| `/mcp/oauth/consent/<uuid>` | The consent page (access level, delivery opt-in and duration) |
| `/mcp/oauth/token` | Authorization-code (PKCE) and refresh-token grants |
| `/mcp/oauth/revoke` | Token revocation (RFC 7009) |

The server speaks MCP revisions `2025-03-26`, `2025-06-18` and `2025-11-25` (opened with `initialize`) and the
stateless `2026-07-28` revision (`server/discover`, the version on every request).

## Connecting a client

The *Connect a client* tab in the admin shows these steps with the URL filled in. In every case: paste the URL,
leave any client ID / secret fields empty, sign in to I2G Admin when the browser opens, and approve.

| Client | How |
|---|---|
| **Claude.ai** (web, desktop, mobile) | Settings → Connectors → *Add custom connector*, name it "I2G Admin", paste the URL, *Add*, then *Connect*. On Team and Enterprise plans an owner adds the connector under Organization settings → Connectors first; each member then clicks *Connect* and acts as themselves |
| **ChatGPT web** | Plugins → + → *Add custom MCP server*; URL as above, Authentication *OAuth*; *Create*, then sign in. Business, Enterprise and Edu workspace admins may have to allow custom MCP servers (developer mode) first |
| **ChatGPT desktop / Codex app** | Settings → MCP servers → *Add server*, type Streamable HTTP, URL as above; *Save*, then *Authenticate*. From a terminal: `codex mcp add i2g-admin --url <URL>` then `codex mcp login i2g-admin` |
| **Claude Code** | `claude mcp add --transport http i2g-admin <URL>`, then `/mcp` → *Authenticate* (or `claude mcp login i2g-admin`). For a project, put `{"mcpServers": {"i2g-admin": {"type": "http", "url": "<URL>"}}}` in `.mcp.json` |

Each approval creates one **connection** (Site Settings → MCP Connections). It lasts for the period chosen on the
consent page; after that the client must sign in again.

## Tool catalog

The original 22 tools have three minimum access levels. Each call also checks the owner's Admin permissions.

| Minimum grant | Tools |
|---|---|
| Read (10) | `list_models`, `describe_model`, `search_records`, `get_record`, `find_members`, `get_member`, `cms_list_pages`, `cms_get_page`, `cms_check_route`, `cms_block_types` |
| Write (9) | `create_record`, `update_record`, `run_admin_action` (see below), `cms_create_page`, `cms_update_page`, `cms_insert_block`, `cms_update_block`, `cms_move_blocks`, `cms_replace_blocks` |
| Full (3) | `delete_record`, `cms_delete_page`, `cms_delete_block` |

`run_admin_action` is open at *Read and edit* for two actions only: *duplicate campaigns* (`mail.EmailCampaign`,
it only adds a draft) and *publish selected* semesters (`projects.Semester`), the same changes `create_record` and
`update_record` make at that level. Every other action still needs full access and an Admin's approval of the exact
call ([Approvals](#approvals)); a *Read and edit* connection is refused before anything runs.
`create_record` and `update_record` also write the inline rows of the change page (an event's ticket types and
questions, a sponsor's years and spellings, a schedule's agenda items) through their `inlines` argument; see
[Security model](#security-model).

**What some calls need or say.** `cms_replace_blocks` requires `expected_updated_at`: the page's `updated_at` from
`cms_get_page`, or from the last CMS write's result. A whole block list built from an older read would put back the
old text of every block edited since, so a replace against a page that changed since is refused (the other block tools
and `cms_update_page` take it too, optionally). A page looked up by a slug holding "/" is answered with a hint that a
path such as /about goes in `route`. `update_record` on a news article a news feed sync rewrites says so: the feed's
next sync (*Sync this feed* or *Sync all active feeds*) puts back its title, link, summary, image, author and date, and
the article page's text and hero image, so the edit belongs at the source.

Version 1.1 adds five tools. A full connection with delivery enabled can discover all 27.

| Minimum grant | Tool | How to use it |
|---|---|---|
| Read | `get_campaign_status` | Supply `channel` (`email` or `sms`) and `campaign_id`. Check eligible and skipped counts, SMS quiet hours or delivery progress (`uncertain` deliveries counted apart from `failed` ones). A draft's `recipient_limit` is the most recipients one send may queue; a larger audience is `blocked` (see [Recipient limit](#recipient-limit)). |
| Read | `get_registration_sheet_status` | Supply `event_id` to check the configured destination hint, state, generations, conflicts and the latest sync job (`latest_job`) locally. |
| Full with delivery | `send_email_campaign` | Queue a saved email draft with the status result's `send_arguments`. An audience over the [recipient limit](#recipient-limit) is refused. |
| Full with delivery | `send_sms_campaign` | Queue a saved SMS draft the same way. Opt-outs and quiet hours still apply, and so does the recipient limit. |
| Full with delivery | `sync_registration_sheet` | Queue an immediate sync with the status result's `sync_arguments`; the answer's `job_id` follows it. Only the event's configured managed table is in scope. |

Version 1.2 adds eight Google Sheet and background job tools (see
[Google Sheet syncs and background jobs](#google-sheet-syncs-and-background-jobs)). A full connection with both
opt-ins can discover all **35** tools.

| Minimum grant | Tool | Inputs | What it does |
|---|---|---|---|
| Read | `get_member_sheet_status` | none | Member sheet sync settings (sheet hint only), last run, rows written, latest job, redacted error, impact and `sync_arguments` |
| Read | `preview_schedule_sync` | none | Reads the active schedule's sheet; projects created/updated/deleted, sections, tracks, slots, skipped, duplicate and conflicting rows; `sync_arguments` |
| Read | `preview_past_projects_sync` | none | Reads the Project Resources sheet; projects created/updated/deleted, new or republished semesters, skipped and duplicate rows, large-deletion warning; `sync_arguments` |
| Read | `get_background_job_status` | `job_id` | State, timing, attempts, redacted failure of a member or registration sheet sync job; whether a retry is safe; `retry_arguments` |
| Full with sheet sync | `sync_member_sheet` | `revision` | Queues a full rewrite of the configured member sheet on the worker |
| Full with sheet sync | `sync_project_schedule` | `schedule_id`, `revision` | Rebuilds the active schedule from its sheet (not rollbackable) |
| Full with sheet sync | `sync_past_projects` | `config_id`, `revision` | Creates, updates and deletes sheet-synced past projects (rollbackable) |
| Full with sheet sync | `retry_background_job` | `job_id`, `revision` | Requeues one failed or uncertain sheet sync job |

Ten dedicated tools run admin pages and buttons the generic tools cannot drive (see
[Dedicated content and delivery tools](#dedicated-content-and-delivery-tools)). A full connection with both opt-ins
can discover all **45** tools.

| Minimum grant | Tool | Inputs | What it does |
|---|---|---|---|
| Read | `get_winners_display` | `schedule_id` (optional) | The schedule page's winners section as its admin form shows it, with each setting's choices |
| Read | `get_ticket_email_status` | `registration_ids` | Where each registration's ticket email stands; `send_arguments` for those that may be emailed again |
| Read | `get_email_monitoring_summary` | `range`, `provider`, `start`, `end` (optional) | Email Monitoring's Overview figures, without addresses or message text |
| Write | `update_winners_display` | `schedule_id`, the settings to change | Saves the winners section through its admin form; Show winners on or off needs full access and an approval |
| Write | `cms_duplicate_page` | `page_id`, `slug` or `route` | The page list's *Duplicate*: a draft copy at a free `<slug>-copy` route (rollbackable) |
| Write | `cms_upload_asset` | `filename`, `content_base64`, `name` (optional) | Uploads a file to the CMS assets through the model's own validation, at most 5 MB |
| Write | `cms_sync_news_feeds` | `source_id` (optional) | The news feeds' *Sync now*: reads the public feeds, creates or updates articles (not rollbackable) |
| Write | `cms_scan_project_sponsors` | none | The Sponsors list's *Scan projects*: adds missing sponsors and sponsor years (only adds; not rollbackable) |
| Full with delivery | `send_ticket_emails` | `registration_ids`, `revision` | Queues the ticket email again for the registrations the status offers |
| Full with delivery | `send_test_email` | none | Queues one test email to the caller's own primary address |

`get_record` and `cms_get_page` also read a value longer than a result holds in chunks (`field` or `block_id` with
`offset`); see [Long values in chunks](#dedicated-content-and-delivery-tools).

**What the generic tools tell the AI.** Beside a model's form, filters and actions, `describe_model` lists
`unavailable_actions` (each admin action the connection cannot run, with the reason), `admin_only` (the buttons and
pages only I2G Admin has, such as member imports, campaign previews, the check-in scanner and the winners display;
`over_mcp` names a tool that does the same where one exists) and `notes` (rows a Google Sheet sync rewrites, members
created without an email). `create_record` and `update_record` repeat the note that applies to the row they wrote,
and `run_admin_action` returns the ids of the rows an action created (`created`, for models the tools can read).
`get_record` and `search_records` show a CMS asset's `public_url`, `extension` and `is_image` (`get_record` also its
`size`) and the Site Settings `design_tokens`. A search offers no `next_offset` past offset 1,000. The CMS block tools
take block ids in any case, and a block write warns about sponsors a `sponsor_custom_wall` block picks that the
sponsor wall will not show (hidden, or with no visible sponsor year).

## Admin approval and delivery

Apply the MCP migrations and run the normal worker with `BACKGROUND_JOBS_ENABLED` enabled. The new writes refuse
to start an in-process sender. On the OAuth consent page, choose full access and enable campaign sends, ticket and
test emails, and registration sheet sync. Existing connections keep that capability off until the owner reconnects,
and so do the ones the previous release creates during a rolling deploy: the column defaults to off in the database
itself. With background jobs off, the status tools say so under `blocked` and the send and sync tools refuse (the
campaign and registration sheet tools in the same words as their status): the work can then only be done in I2G
Admin.

The three tools are full-access tools, so each call waits for an **Admin's approval in I2G Admin** like the other
destructive calls (see [Approvals](#approvals)). They also set `readOnlyHint=false`, `destructiveHint=true`,
`openWorldHint=true` and `idempotentHint=false`, so a client can show its own prompt too. The first call queues
nothing: it stores an approval request whose preview shows the campaign name, channel, audience, recipient and
skipped counts, SMS quiet-hours hold, the start of the message, when the draft last changed and a link to it in
I2G Admin (or the event, sheet suffix, worksheet and mode), and answers with that preview
and the request's `approval_url`. Only the same call repeated after an Admin approves it queues the work.

1. Identify the draft with `get_record` or the event with `search_records`, and read its status.
2. Call the write tool with the returned `send_arguments` or `sync_arguments`. Show the preview and the approval link
   to the user; once an Admin has approved, call again with exactly the same arguments. The opaque revision is specific to
   this connection and the saved state: when the request is made and again at enqueue time the server checks the actual
   audience and draft, or the event, sheet destination and column settings. If these change, or the revision was read
   on another connection, read status again (on this connection) and ask again. (New registrations arriving meanwhile
   do not invalidate a sync.)
3. A `queued` response means the worker has work to do. Read status again to check progress. A campaign's progress
   counts `uncertain` deliveries apart from `failed` ones, with a note: the provider call ended without a clear
   answer, so they may have reached the person; review them in I2G Admin before any resend. SMS opt-outs count as
   `skipped`. A registration sync answers with its `job_id` (follow it with `get_background_job_status`), and the sheet
   status shows the event's `latest_job`. A sync can coalesce changes and uses the live registrations and configured
   destination when the worker runs. Keep sheet settings stable until it finishes. Manage destinations, conflicts and
   structural sheet operations in Admin.

MCP and Admin use the same application database. Queue creation and Admin history share a transaction. Successful
outbound calls are audited as irreversible. Rolling back a database edit cannot recall messages or undo a sheet
update. The registration sync action is excluded from `run_admin_action` so it cannot bypass the dedicated tool, and
the campaigns' *resume paused recipients* actions (which deliver messages) are offered through `run_admin_action`
only to a full connection with delivery enabled while background jobs are on. The registrations' *resend ticket
email* action and the members' *sync all members to sheet* action run inside the request, so they are never offered
(`send_ticket_emails` queues the ticket email on the worker instead); neither is the redirects' *retry Amplify edge
sync*, which pushes to the hosting provider. Actions that always open
their own page or only download a file are never offered either (`export_data`, the sponsors' *merge*, the members'
Excel and vCard exports, the pages' export): over MCP they could only fail, and only after an Admin approved them.
Every other admin action of a model the tools can change has been reviewed as changing only this site's data, and
`tests/admin_tools/bridge/test_action_review.py` fails on a new action until someone reviews it. `describe_model`
lists the actions a connection cannot run under `unavailable_actions`, each with its reason (the delivery opt-in,
background jobs being off, its own page or file, a read-only model), and `run_admin_action` refuses one with that
reason before any approval is requested. The Connections list marks grants with delivery enabled "+ campaign sends and
sheet sync".

### Recipient limit

One call may queue at most **500 recipients**. A campaign send (`send_email_campaign`, `send_sms_campaign`) counts the
campaign's eligible recipients: the audience as `get_campaign_status` reports it (`total`), without the addresses left
out (`skipped`, for example bounced addresses and SMS opt-outs). The campaigns' *resume paused recipients* action, which queues again the recipients the delivery limits held back,
counts the paused recipients it would queue; a campaign that is still sending is left alone by the action, so its
paused recipients do not count. `send_ticket_emails` keeps its own bound (at most 100 registrations, and the email
channel's current batch limit).

- `get_campaign_status` reports the limit as `recipient_limit`. For a draft over it, the status leaves out
  `send_arguments` and answers `blocked`, so there is nothing to ask an Admin to approve.
- A send or resume that still reaches the server over the limit (arguments from before the limit fell, a resume of
  many campaigns) is refused with the count and the limit **before any approval is requested**.
- An approved call is checked again when it queues, against the audience or the paused recipients as they are then. An
  audience that grew past the limit after the approval, or a lowered limit, refuses the call; the campaign stays a
  draft and the approval is not used up.
- The approval preview of a resume shows `paused_recipients` and `recipient_limit`.
- Nothing is cut to fit, so no send ever reaches a part of an audience that no Admin saw. A larger audience is sent
  from I2G Admin, whose send asks for the campaign's name; a person may also split it into several campaigns, each
  approved on its own. The AI is told not to split one itself unless the user asks.

The limit is the `MCP_MAX_CAMPAIGN_RECIPIENTS` setting (a whole number above 0; anything else is ignored, so a typo
cannot lift the limit) and 500 when it is not set. 500 is the figure the delivery-rate seeds already use for Microsoft
Graph's recipients per message and external recipients per hour. It is a ceiling for one call, not a rate: the
[delivery limits](../integrations/limits/delivery-rates.md) still pace and budget what is queued, per channel and per
day. The ceiling is the same for email and SMS (`services/limits/recipients.py`).

## Google Sheet syncs and background jobs

These tools reuse the services I2G Admin's own buttons run: the member sheet job (`authn`), `sync_schedule`
(`event`) and `sync_past_projects` (`projects`), plus the durable background job queue (`core`). No tool takes a
spreadsheet id, URL, worksheet, job kind or payload: the sheet is the one saved in I2G Admin, and the generic
`update_record` cannot re-point the schedule's `sheet_id`, `tracks_gid` or `projects_gid`.

**Setup.** On the consent page choose full access and enable *Google Sheet syncs and safe background job retries*
(`McpConnection.allow_sheet_sync`, off by default; existing connections keep it off until the owner reconnects).
Without it the four writes are hidden and refused. A registration sheet job retry also needs the campaign sends and
registration sheet sync opt-in. Sheet writes run on the background worker, so `BACKGROUND_JOBS_ENABLED` must be on
for the member sync and retries.

**Flow: read, preview, one approved write.**

1. Call the read tool (`get_member_sheet_status`, `preview_schedule_sync`, `preview_past_projects_sync` or
   `get_background_job_status`) and show the user what would change. It writes nothing. The two previews read the
   sheet; a repeat within 20 seconds reuses that read, because previews are open to read grants and every read spends
   the shared Google quota. The schedule preview lists each project it would update with its `current_title` and the
   sheet's `new_title`.
2. Call the write with the returned `sync_arguments` / `retry_arguments`. The arguments carry an opaque **revision**:
   an HMAC bound to the connection over the sheet's rows and every column of the rows the sync would change (the
   member sync: only the destination, since members signing up while an Admin approves change what is written, not
   where; a job retry: the job's state and where it writes). The write is a full-access tool, so the first call
   changes nothing and files an [approval request](#approvals) whose preview the server builds again from a fresh read
   of the sheet, after checking the Admin's change permission and the revision. There is no confirmation code.
3. After an Admin approves, repeat exactly the same call. The server reads the sheet again, takes a row lock on the
   config, re-plans and checks the revision under the lock, then runs the service in the call's transaction. A
   revision that no longer matches is refused with "changed since … ran": preview again. A replayed call is refused
   the same way, or as already queued.

**Example.**

```text
preview_schedule_sync {}
  -> {"changes": {"projects": {"created": 1, "updated": 1, "deleted": 1, "unchanged": 4}, ...},
      "sync_arguments": {"schedule_id": "…", "revision": "…"}}
sync_project_schedule {"schedule_id": "…", "revision": "…"}
  -> {"status": "approval_required", "preview": {...}, "approval_url": "…"}
(an Admin approves in I2G Admin)
sync_project_schedule {"schedule_id": "…", "revision": "…"}
  -> {"status": "synced", "summary": "…", "rollback": "…"}
```

**What each write keeps.**

- `sync_member_sheet` queues the existing member sheet job (one at a time: a queued, retrying or running member job
  blocks it, including a debounced auto-sync). The worker clears the worksheet and writes every member's row with the
  sync's own formula-safe values. Logged as not reversible; the call is linked to the job (`McpJobLink`).
- `sync_project_schedule` runs `sync_schedule` (validation, one transaction, the sync log, the current-projects cache
  cleared after commit). A plan with duplicate tracks or slot orders, or no tracks or slots, is refused before
  anything changes. It **cannot be rolled back**: current projects, sections, tracks and slots belong to the sync and
  cannot be added or deleted in I2G Admin, so a snapshot could never be applied. The call says so; to undo it, restore
  the sheet from its version history and sync again.
- `sync_past_projects` runs `sync_past_projects` (manual and CSV projects untouched). It needs config change and
  Project add, change and delete plus Semester add and change. The projects and semesters it creates, updates or
  deletes are snapshotted, so the call can be rolled back (partly: the sync log and the config's last-sync time stay).
  A sync touching more rows than a snapshot keeps (500) still runs and is marked not reversible.
- A failed sync changes nothing; its failure is written to the sync log and the config after the call's transaction
  rolls back, as I2G Admin's own pull would, including a sheet that cannot be read at sync time.

**Background jobs.** `get_background_job_status` and `retry_background_job` reach only member sheet sync and event
registration sheet sync jobs, and only for an owner who may view background jobs and the job's target (the member
sheet settings, the event). Other kinds (email, SMS, notifications, redirects, inbox polling) are "not available";
a retry of one says why: a failed or uncertain delivery may already have reached people. The status never shows the
payload, dedupe key, claim token or stack trace; the error is masked (links, addresses, ids, long numbers) and cut.
A retry uses the queue's own `retry_job` on a failed or uncertain job only. It is refused for jobs that succeeded,
are queued, running or cancelled, while another job for the same sheet is queued or running (checked under the lock
the queueing tools take), while the event's sync is blocked or running, and for a revision whose job or destination
changed. Attempts are not reset, so a rerun that fails again usually stops at once. The generic tools never reach
`core.BackgroundJob`, and `run_admin_action` never offers its *retry selected jobs* action.

**Limitations.** The Google read happens before the row lock, but the sheet itself can change between the approval
and the sync (refused by the revision). Rows edited in I2G Admin between the revision check and the save, a window
of one transaction, are overwritten as with an Admin's own pull. Client approval prompts (`readOnlyHint`,
`destructiveHint`, `openWorldHint`, `idempotentHint`) are the client's own UI; the server never relies on them.

## Dedicated content and delivery tools

These tools do what an admin page's own form or button does where the generic record tools cannot reach: a form that
is not a model form, a file upload, a button that reads outside the database, or a send. Each checks the Admin
permission the page checks (`services/tools/content/`, `services/tools/delivery/`).

**Winners display.** `get_winners_display` reads the schedule page's winners section as its admin form shows it (the
active schedule unless `schedule_id` names another): Show winners, the heading, the event name, the grand awards and
their style, track winners, each award's label, the text sizes, the custom HTML blocks and the placeholders they may
use, with the choices and limits of each setting. `update_winners_display` takes the `schedule_id` and only the
settings to change (`heading`, `show_event_name`, `grand` `show`/`style`, `tracks` `show`, `award_labels` by award
code, `sizes` by target, and `custom_html` as the whole list of blocks in order, a block keeping its saved values by
its `id`). The changes are laid over the saved values and bound to the admin's own form, so its validation (lengths,
choices, at most 10 custom HTML blocks of 20,000 characters each, unknown keys) refuses a bad value with nothing
saved; the result and the admin history list the changes. Text and styles save at *Read and edit*. Turning **Show
winners** on or off needs full access and an Admin's approval every time, as I2G Admin asks for the typed phrase.
Custom HTML longer than a result holds is read as its length; `get_record event.CurrentProjectSchedule` with `field`
`winners_display` reads it in chunks.

**Ticket emails.** `get_ticket_email_status` takes up to 100 `registration_ids` and says where each ticket email
stands: `sent`, `queued`, `sending`, `failed`, `uncertain`, `cancelled`, `not_sent`, or `skipped` (no email address:
a phone-only registrant). The latest `event.ticket_email` job decides while it is newer than the last successful
send; otherwise the registration's own record does. **Uncertain** means the provider may have taken the email, so it
may have reached the person: it is never counted as failed, and a send refuses it (review it in I2G Admin first) as
it refuses queued, sending and skipped registrations. The status gives `send_arguments` for the rest (and `left_out`,
each held registration with its reason), or `blocked` when nothing may be sent: background jobs off, no active email
channel, or more registrations than one request may send at the email channel's current rate (`inline_batch_limit`,
the bound of I2G Admin's resend). `send_ticket_emails` (full access with delivery, an Admin's approval) queues one
`event.ticket_email` job per registration on the worker, never retried after a lost claim, writes "Queued the ticket
email over MCP." to each registration's history and links the jobs to the call; follow them with the status. No
address appears in a result or a preview. *Send All Tickets* stays in I2G Admin.

**Test email.** `send_test_email` takes no input: it queues one notification email to the calling Admin's own
primary address (shown masked, as `a…@example.com`) through the email sending method in use, as Notification
Delivery's *Send Test Email* does. It needs full access with delivery and an approval, and a sending method I2G Admin
reports a problem with is refused with that problem.

**Email Monitoring summary.** `get_email_monitoring_summary` returns the Overview's figures for a `range` (`24h`,
`7d` by default, `30d`, or `custom` with `start` and `end` dates) and optionally one `provider`: messages, attempts,
bounce reports, the latest error's time, category, kind, code and HTTP status, the email channel's delivery rate now,
and whether telemetry and bounce processing run. Addresses, mailboxes, subjects, provider messages and request ids
stay out. The account, credential, provider, rate and inbox pages stay in I2G Admin.

**CMS buttons.** `cms_duplicate_page` is the page list's *Duplicate*: a draft copy with every block at a free
`<slug>-copy` route, in the admin history; a rollback removes it. `cms_sync_news_feeds` is the news feeds' *Sync
now*, for every active feed or one `source_id`: it reads the public feeds, creates or updates articles and writes the
sync log, as the button does; a rollback cannot undo it, and the call log says so. `cms_scan_project_sponsors` is the
Sponsors list's *Scan projects*: it reads the database only and only adds sponsors, their spellings and years (it
never deletes, renames, un-hides or changes a logo). A rollback cannot remove what it added either, as I2G Admin never
deletes a sponsor (a project that still names it would bring it back): hide one with `update_record`.

**Asset upload.** `cms_upload_asset` takes a `filename` with its extension and the file as `content_base64` (a
`data:` URL prefix and line breaks are fine) and saves a CMS asset through the model's own validation: the allowed
extensions, content that matches the extension, and an SVG free of scripts and external references, as in I2G Admin.
Nothing is fetched from a URL. The cap is **5 MB**, below I2G Admin's 20 MB; the `MCP_ASSET_UPLOAD_MAX_BYTES` setting
changes it (never above 20 MB). Only this call may send a request body over the endpoint's 1 MB limit: up to the cap
as base64 plus 64 KB. A proxy or firewall in front of the backend with a lower body limit refuses a larger upload
before it arrives. A rollback deletes the asset record; the uploaded file stays in media storage.

**Long values in chunks.** A result holds at most 60,000 characters; a longer one is cut and loses its structured
content. `get_record` with `field` (and `offset`, 0 first) returns that field's value in chunks of at most 50,000
characters, as text or, for any other value, as its JSON; `cms_get_page` with `block_id` returns one block's data the
same way. Each chunk names its `next_offset` (null after the last) and counts as one record against `view-mcp-rows`;
both reads still run once the hourly budget is spent.

## Security model

**OAuth 2.1 with PKCE, no registration.** Authorization requires PKCE `S256` (`plain` is refused) and an exact
redirect URI. Clients identify themselves with a **Client ID Metadata Document** (CIMD): the `client_id` is an https
URL on an allowed vendor host (`claude.ai`, `chatgpt.com`; `MCP_OAUTH_CLIENT_HOSTS` overrides the list), and the JSON
served there names the client and its redirect URIs. The document is fetched through the SSRF guard (public
addresses only, no redirects, 5 seconds, 64 KB) and cached for ten minutes. There is **no dynamic client
registration**, so the host allowlist decides which clients may ask an Admin for a grant at all. A `client_id` with a
query, fragment, credentials, encoded path, empty path segment or dot segment is refused. The server chooses
the host from its allowlist and requests only the validated path over HTTPS on port 443. It rejects a redirect
before contacting its target. Each callback must use HTTPS on that same host or HTTP on a loopback address
for native clients such as Claude Code.

**Consent.** The Admin signs in to I2G Admin (the normal admin login, with its own protections) and sees the client's
name and redirect host. They choose:

- **Access level**: *Read only* (the default); *Read and edit* (ordinary changes); or *Read, edit and destructive*
  (each destructive call approved in I2G Admin, see [Approvals](#approvals)). Tools above the level are hidden from
  the client's tool list and refused if called anyway, and a destructive change made with an editing tool is refused
  below the widest level.
- **Campaign sends and registration sheet sync** are optional and require full access; each such call
  still waits for an Admin's approval.
- **Google Sheet syncs and safe background job retries** are optional and require full access; each such call
  still waits for an Admin's approval.
- **Duration**: 1 hour, 8 hours, 24 hours (default), 7 days or 30 days.

**Tokens.** Authorization codes (60 seconds, single use), access tokens and refresh tokens are random 384-bit secrets;
only their SHA-256 hashes are stored. Access tokens last **one hour** and never outlive the
connection. Refresh tokens **rotate** on every use; presenting a used one again revokes the whole connection (as does
replaying an authorization code). The one exception is a retry within 30 seconds by the same client before the new
refresh token has been used (a lost response, two workers refreshing at once): that is refused with `invalid_grant`
and the connection stays. Tokens are bound to the resource
(`https://api.i2g.ucmerced.edu/mcp`); a token for another resource is refused.

**Every request is re-checked.** `/mcp` needs a valid access token on an unrevoked, unexpired connection whose owner
is **still an active Admin**: demoting or deactivating the owner cuts the client off on its next request. A missing or
bad token gets a 401 whose `WWW-Authenticate` header points at the protected-resource metadata, which is how clients
start OAuth. A browser-sent `Origin` other than the site or a known AI client is refused with 403 (DNS-rebinding
defence; `MCP_EXTRA_ALLOWED_ORIGINS` adds more).

**Permissions.** A connection acts with exactly its owner's admin permissions, never more; the access level can only
narrow them. Tools drive the registered ModelAdmins (`has_view/add/change/delete_permission`, `get_form`,
`save_model`, admin actions), so a model or field the admin hides or makes read-only stays so. The shared `safe_orm`
denylist applies on top: credentials, secrets, sign-in records, the request-limit and delivery-rate tables, the
helpdesk, Dynamic Forms (forms, responses, uploads and exports), staged member imports, the assistant's settings,
provider keys and usage budgets, and every `mcp_server` table are out of reach, as are `is_staff` / `is_superuser`.
The site assistant's conversation and message logs (visitors' and members' own chats) are kept from MCP clients too,
even a superuser's: Admins read them in I2G Admin only (`services/tools/admin/bridge/exposure.py`).
Four settings the denylist's "config" name rule would hide hold no secret, so the generic tools **read** them but never
change them, at any access level: the SMS settings (quiet hours, link rules), the Project Resources sheet configs, the
member sheet sync settings and the send-verification limits (`READ_ONLY_CONFIG_LABELS`). Their secret-looking fields
(the verification keys) stay hidden; their sheet ids and last sync errors show as an event's do.
CMS pages and blocks are edited only through the `cms_*` tools. Searches use only the admin's `search_fields` the
denylist allows. A write submits the whole admin form (current values plus the AI's changes), so form-level `clean()`
never resets fields the AI did not name; admin-form fields that are not model fields are refused unless they are known
to be harmless (design tokens, campaign recipients), so a form field can never trigger, say, a ticket email.

**Inline rows.** `create_record` / `update_record` take an `inlines` argument: an inline's model label (as
`describe_model` lists it) → row operations (`{"values"}` adds a row, `{"pk", "values"}` changes one, `{"pk",
"delete": true}` deletes one). Each named inline is submitted as its table would be (every row it shows, the AI's
changes over them) and the admin's own inline formset validates and saves it with the record (`save_related`), so the
inline's fields, `clean()` and permissions decide as on the page; inlines the call does not name stay untouched. Only
children the generic tools could write on their own are written this way: sign-in contacts (a member's emails and
phones) and other denied rows stay read-only. Deleting a row, or a change a gate lists (hiding a sponsor's year), needs
an approval together with the record's own changes (`services/tools/admin/inlines/`).

**Outbound syncs a write starts.** Admin actions can send mail or write elsewhere. A plain save can too, through the
apps' own signals: saving an event, a registration, a ticket type or a question marks the event's registration Sheet
for a sync; saving a member, an email or a phone queues the member Sheet sync when its auto-sync is on; saving a
redirect that is or was live (or one the hosting manages) pushes the redirect rules to Amplify. Deleting one of those
rows with `delete_record` (cascades included) starts the same Sheet syncs. These stay at *Read and edit* (gating them
would break ordinary edits), and each write that starts one says so: a message in its result and a side-effect note on
its call log, which marks the call partly reversible (`services/tools/sheets/write_syncs.py`).

**Reads are capped.** Search pages hold at most 50 rows and paging stops at offset 1,000 (narrow with filters
instead), member lookups return at most 50, and `view-mcp-rows` caps the records one Admin's connections read per
hour, together (see [Rate limits](#rate-limits)). Bulk exports belong in I2G Admin's own export, where they are
audited, not in an AI conversation.

**Sends are capped.** One call queues at most 500 recipients, whether it is a campaign send or *resume paused
recipients*; a larger audience is refused before any approval is requested, and again when the approved call
queues (see [Recipient limit](#recipient-limit)). Mass sends belong in I2G Admin, which asks for the campaign's
name.

**Arguments are checked, long answers are cut safely.** Every tool's input schema is published closed
(`additionalProperties: false`) and the runner holds each call to it: an argument the tool does not declare is refused
with the list of those it takes, before anything runs, never ignored (a misspelled `filters` would otherwise list
every row, an invented `dry_run` would still write). The check comes before the rate limit, so a misspelling is named
even once the rate is spent; the refused call still counts toward the rate, as every call does (see
[Rate limits](#rate-limits)). `tests/protocol/foundation/test_handler_keys.py` checks that every key a handler reads is declared and every declared
one is read. An answer over 60,000 characters stays valid JSON: its long texts are cut first, then its long lists;
each cut value ends with `[cut by MCP: … more characters]` and is named in `truncated_fields`, and
`truncation_hint` says what to do instead (narrower filters, fewer fields, the page in I2G Admin). A write whose
arguments hold that mark is refused, so a cut copy is never stored over the whole value.

**Revoking.** Revoke a connection in Site Settings → MCP Connections (or the client revokes it); every token it holds
stops working at once. Deleting a member deletes their connections and tokens; their call log rows stay, with the
connection and actor set to empty.

**The owner's account ends its grants.** Deactivating the owner (on their page or with the Members bulk action),
removing their Admin access, or changing or resetting their password revokes every connection they approved, with
each access and refresh token it holds (`services/owners/revocation.py`); the client must be approved again. Reactivating
the account or making it an Admin again also revokes whatever is left, so access a bulk action removed never comes
back with the account. Django re-hashing the same password at sign-in does not count. A request through a grant whose
owner is no longer an active Admin, by whatever path, is refused and revokes the owner's grants too. The connections
list shows each owner's account now (*Owner now*: Active Admin, Not an Admin, Deactivated).

**Admin accounts are deactivated in I2G Admin only.** No MCP call deactivates or deletes an active Admin's account,
at any access level and even after an approval: an `update_record` that sets `is_active` to false, the Members
*Deactivate* action on a selection that includes an Admin, and a `delete_record` of an Admin are refused and name the
Admins ("Deactivate Admins in I2G Admin"), with nothing changed (`services/tools/members/admin_accounts.py`).
Deactivating a member who is not an Admin still works at full access with an approval.

**Reconnecting replaces the old grant.** Approving a connection revokes the Admin's other live connections from the
same client and redirect URI, with every token they hold, so reconnecting to change the access level or the duration
never leaves the earlier grant alive. The consent page names each one before approving ("Replaces your current
Claude connection (… Read and edit, expires …). Approving ends it at once."), and the approval's admin history entry
lists them. Denying keeps them; a connection from another client (Claude Code next to Claude) or another Admin is
never touched.

## Audit and rollback

Every `tools/call` writes an **`McpCallLog`** row (Site Settings → MCP Connections → *Call log*): connection, acting
Admin, tool, arguments (secret-looking keys masked, large values cut), status (success, error, denied, awaiting
approval, rate limited), a result summary or error, client name, IP and duration. A read keeps only the **shape** of
its result (counts, ids, model names), never the values it returned, so what the AI read is not copied into the log;
a write keeps its result. Writes also leave the usual Django admin history (`LogEntry`) entries, as if the Admin had
made them by hand. The call log, its changes and the approval requests are kept for 90 days (see
[Cleanup](#cleanup)) and none of the MCP pages offers a data export.

The tool and its records run in **one transaction**: a call that fails changes nothing. Each changed object gets an
**`McpChange`** row with before/after snapshots of the object and the rows that change with it (inline children,
cascade-deleted rows, CMS blocks). Snapshots never hold what a rollback must never write back
(`services/audit/policies.py`): rows the safe_orm denylist keeps from the tools (dynamic forms, step-up grants,
staged member imports, the helpdesk, mail and delivery state), sign-in rows (contacts, challenges, invitations, keys,
tokens, MCP grants), and on every other row the password, account status (`is_active`, `registration_pending`,
`last_login`), verified flags and staff, superuser, group and permission fields. A call is marked:

| Reversibility | Meaning |
|---|---|
| No changes | A read, or nothing was written |
| Reversible | Every change is snapshotted; *Roll back* restores it exactly |
| Partly reversible | An admin action may have done more than the snapshots hold, or the call also had an effect outside the database |
| Not reversible | Outbound jobs and external effects such as campaign delivery and sheet writes, and the project schedule sync |

*Roll back* on a call restores the `before` snapshots and deletes what the call created, under the rolling-back
Admin's own permissions. If a record changed again since the call, or removing a created record would also delete or
unlink rows added later, the rollback lists the conflicts and asks before overwriting them. Rows a call snapshotted but
left as they were (a block write snapshots the whole page, yet changes one block) are neither checked nor written
back, so a later edit to them stays (unless it linked one to a record the call created: removing that record would
take it along, so that is a conflict too); a rollback that wrote rows also moves the main object's `updated_at` (a
page's), so a read taken before it no longer passes `expected_updated_at`. A redirect the call created
by moving a CMS page is deactivated, not deleted. A rollback never writes those rows or fields back, forced or not:
an existing row keeps its current password, status, flags and permissions, and a row it recreates gets them closed
(no usable password, inactive, unverified, no permissions), so a recreated account is reactivated in the Members
admin. A call that changed any of them (a delete that cascades into such rows, a deactivation, a password change) is
marked partly reversible with a note naming the rows and fields, and so is a call that touched event registrations,
because the registration Sheet is not re-synced by a rollback.

## Approvals

Every tool that changes or removes data carries the MCP `destructiveHint` annotation (only the create-only tools do
not), so clients can ask the user first. A **destructive** call goes further: it runs only after a person approves it
in I2G Admin, out of the AI's reach. Destructive means:

- the full-access tools: `delete_record`, `cms_delete_page`, `cms_delete_block`, and the
  outbound `send_email_campaign`, `send_sms_campaign`, `sync_registration_sheet`, `send_ticket_emails` and
  `send_test_email`, and the sheet writes `sync_member_sheet`, `sync_project_schedule`, `sync_past_projects` and
  `retry_background_job`;
- an `update_winners_display` that turns a schedule's Show winners on or off;
- every `run_admin_action` except *duplicate campaigns* and *publish selected* semesters, which run at *Read and edit*
  without an approval (deleting stays destructive even for a never-published draft: archiving covers that case);
- deleting an inline row through `update_record`'s `inlines`;
- a `cms_replace_blocks` that removes blocks: a list with fewer blocks than the page has (an empty list blanks the
  page), or one that stores a block an embed widget shows under a new id. Blocks are matched the way the save keeps
  them: by `id` (upper or lower case), or, in a list without any ids, by unchanged type and data. So a list of the same
  length that edits blocks is a plain write, and so is any block list on a draft page that was never published. Below
  full access the refusal names the blocks and says what works instead (resending the ids, or `cms_update_block`);
- a `cms_update_page` that takes a published page off the site or changes its route;
- an `update_record` / `create_record` that deactivates or reactivates a member, puts the site into or out of
  maintenance mode, unpublishes a semester, hides a sponsor or one of its years on the sponsor wall, takes a menu,
  footer, header link or the project schedule
  off the site (or empties a menu or the footer, or hides the schedule's winners), switches a redirect on or off or
  changes a live redirect's destination, changes the homepage or the site-wide CSS, edits the embed allowlist or the
  news feed sources, closes an event's registration, stops a check-in point, stops an event verifying phones or
  secondary emails, or makes ticket or campaign sign-in links reusable or longer-lived
  (`services/tools/admin/writes/gates.py`, `services/tools/cms/gates.py`). Only that direction counts: publishing,
  switching on or narrowing runs at *Read and edit*, except for account status, maintenance mode, redirects and the
  allowlists, which count both ways.

Below *Read, edit and destructive* such a call is refused. At that level its first call changes nothing: it stores an
**approval request** (Site Settings → MCP Connections → *Approvals*) with a preview of what the call would do, and
answers with the preview and the request's `approval_url`, never with anything the client could approve the call
with. An Admin opens the request, checks the preview and the exact arguments, and approves (typing *approve*, in any
letter case, whenever I2G Admin asks for typed confirmations, as in production) or denies it; the decision is written
to the admin history.
The client then repeats exactly the same call (same connection, tool and arguments, matched by a SHA-256 of the
arguments), which claims the approval inside its own transaction and runs once. Each step lasts **ten minutes**: a
request nobody decides lapses, an approval nobody uses lapses, and a denial refuses the same call for ten minutes.
Nothing runs by default. A call that fails after its approval leaves the approval unused. A request on a revoked or
expired connection can no longer be approved. Each approval keeps the trail: the call that asked, who decided and
when, and the call that ran.

An approval counts only while the Admin who gave it is still an active Admin: deactivating or demoting them (on their
page or with a Members bulk action) ends every approval they gave that no call has used yet. The client's next call
then files a new request whose `next_step` says why, as it does for an approval that lapsed unused. A member's preview
names each account by name and email. A call that would deactivate an Admin never asks for an approval: it is refused
first (see *Admin accounts are deactivated in I2G Admin only* above). The decision page still has a note only the
deciding Admin sees (it is never sent to the client), as a second line of defence: should such a request ever reach
it, the note says that deactivating an Admin also removes its Admin access, ends its MCP connections and ends the
approvals it gave that no call has used yet.

## Rate limits

Live connections are never keyed on the IP (the campus, and each AI vendor's servers, share addresses). In Site
Settings → Request Limits:

- **`mcp`** covers requests that carry a live MCP access token (and MCP pages a signed-in Admin opens) at P1. It
  allows 300 requests a minute per token or signed-in user and 3,000 a minute in total.
- **`mcp-public`** covers every other MCP request at P1: discovery, sign-in and consent, the token and revoke
  endpoints, and calls with a missing, expired, revoked or made-up token. It allows 120 a minute per IP and 1,200 a
  minute in total, so anonymous traffic can never use up the `mcp` total that live connections need.
- **`view-mcp-read`**: 120 read tool calls a minute per connection.
- **`view-mcp-write`**: 30 write or destructive tool calls a minute per connection.
- **`view-mcp-rows`**: 1,050 records an hour per Admin, over all of their connections together, counted over
  everything the read tools return (search rows, member rows, a record and its inline rows). That is the search paging
  cap (offset 1,000) plus one 50-row page, so a client paging through one search reaches the "paging stops" note
  before the budget. Once spent, a read that returns records is refused until enough of the last hour's reads age out
  (reads of CMS pages and model descriptions still run, and so do `get_record`, `get_member` and `get_winners_display`,
  which read one record at a time, so a task can finish); the read that crosses the cap still returns. Bulk exports belong in I2G Admin's
  own export, not in an AI conversation.

These three are counted from the call log, not from a cache: every `McpCallLog` row records its connection, acting
Admin, access level and (for a successful read) the records it returned, so the counts are exact across every worker
and server, and each limit is a sliding window over the last minute or hour. Every tool call counts toward its
connection's read or write limit (a failed or refused call too), except a call refused by the rate itself, so a
client that retries too early does not push its own wait further out. Smart limits scale these seeds like any other
view scope; with Smart limits off, the values set in Request Limits apply as they are.

A refused tool call is a tool result telling the AI how long to wait, logged with status *Rate limited*. See
[Request limits](../integrations/limits/request-limits.md).

## Cleanup

The background worker ("MCP cleanup" in its maintenance list) runs hourly, or on demand:

```bash
cd src && python manage.py mcp_server_cleanup
```

It deletes expired authorization requests, authorization codes and access and refresh tokens. A used refresh token is
kept until it expires, because a replay of it is how reuse is detected; tokens of a revoked or expired connection go at
once. It also deletes the **call log**, its **changes** and the **approval requests** once they are older than the
retention period, **90 days** by default (`AUDIT_RETENTION_DAYS` in `services/maintenance/purge.py`; the
`MCP_AUDIT_RETENTION_DAYS` setting overrides it). Arguments, write results and change snapshots can hold personal
data, so they are not kept for ever; a call can no longer be rolled back once its changes are gone. Connections are
kept: they name only the Admin and the client.

## Code map

| Concern | Where |
|---|---|
| Endpoint and protocol | `views/endpoint.py`, `services/protocol/` (versions, JSON-RPC framing, dispatch, server instructions) |
| OAuth | `views/{authorize,consent,token,metadata}.py`, `services/oauth/` (CIMD, grants, tokens, bearer check, Origin check) |
| Tools | `services/tools/core/` (Tool, registry, runner, argument checks, approvals, results and their safe cut, admin request bridge), `services/tools/{admin,cms,content,delivery,members,sheets,jobs}/`; campaign lookup, revision and progress in `services/tools/delivery/campaign_read.py`; the news feed note in `services/tools/admin/writes/feed_note.py` |
| Dedicated tools | `services/tools/content/` (winners display, page copy, asset upload, news sync, sponsor scan), `services/tools/delivery/` (ticket emails, test email, Email Monitoring summary, campaigns), `services/tools/admin/records/chunks.py` (chunked reads) |
| Generic record writes | `services/tools/admin/writes/` (forms, gates, snapshots, actions), `services/tools/admin/inlines/` (inline rows through the admin's formsets) |
| Sheet syncs and jobs | `services/tools/sheets/` (members, schedule, past projects, revisions, snapshots, the sync notes of plain writes in `write_syncs.py`), `services/tools/jobs/` (kind allowlist, access, retry), `models/jobs.py` (`McpJobLink`); dry-run plans in `apps/event/services/schedule_sync_plan/` and `apps/projects/services/sheet_sync/plan.py` |
| Approvals | `models/approval.py`, `services/tools/core/approvals.py`, the gates in `services/tools/admin/writes/gates.py` and `services/tools/cms/gates.py`, member previews and the approver-only note in `services/tools/admin/bridge/members.py`, `admin/approvals.py`, `admin/approval_view.py`; approvals end with their Admin's access in `services/owners/revocation.py` |
| Audit and rollback | `models/audit.py`, `services/audit/` (conflicts, `restorer.py` writing one rollback), `admin/` |
| Limits | `services/limits/`, scopes in `config/settings/base/integrations/request_limits/defaults/`; the per-call recipient limit in `services/limits/recipients.py` |
| Cleanup | `services/maintenance/`, `management/commands/mcp_server_cleanup.py` |
