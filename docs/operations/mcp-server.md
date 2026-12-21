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
| Write (8) | `create_record`, `update_record`, `cms_create_page`, `cms_update_page`, `cms_insert_block`, `cms_update_block`, `cms_move_blocks`, `cms_replace_blocks` |
| Full (4) | `delete_record`, `cms_delete_page`, `cms_delete_block`, `run_admin_action` |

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
| Read | `get_campaign_status` | Supply `channel` (`email` or `sms`) and `campaign_id`. Check eligible and skipped counts, SMS quiet hours or delivery progress (`uncertain` deliveries counted apart from `failed` ones). |
| Read | `get_registration_sheet_status` | Supply `event_id` to check the configured destination hint, state, generations, conflicts and the latest sync job (`latest_job`) locally. |
| Full with delivery | `send_email_campaign` | Queue a saved email draft with the status result's `send_arguments`. |
| Full with delivery | `send_sms_campaign` | Queue a saved SMS draft the same way. Opt-outs and quiet hours still apply. |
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
to start an in-process sender. On the OAuth consent page, choose full access and enable campaign sends and
registration sheet sync. Existing connections keep that capability off until the owner reconnects, and so do the ones
the previous release creates during a rolling deploy: the column defaults to off in the database itself. With
background jobs off, the status tools say so under `blocked` and the send and sync tools refuse with the same words:
the work can then only be done in I2G Admin.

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
email* action and the members' *sync all members to sheet* action run inside the request, so they are never offered;
neither is the redirects' *retry Amplify edge sync*, which pushes to the hosting provider. Actions that always open
their own page or only download a file are never offered either (`export_data`, the sponsors' *merge*, the members'
Excel and vCard exports, the pages' export): over MCP they could only fail, and only after an Admin approved them.
Every other admin action of a model the tools can change has been reviewed as changing only this site's data, and
`tests/admin_tools/bridge/test_action_review.py` fails on a new action until someone reviews it. `describe_model`
lists the actions a connection cannot run under `unavailable_actions`, each with its reason (the delivery opt-in,
background jobs being off, its own page or file, a read-only model), and `run_admin_action` refuses one with that
reason before any approval is requested. The Connections list marks grants with delivery enabled "+ campaign sends and
sheet sync".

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
The assistant's conversation and message logs, the public site assistant's included, can be read (as in I2G Admin,
where they are read-only). CMS pages and blocks are edited only through the `cms_*` tools. Searches use only the
admin's `search_fields` the denylist allows. A write submits the whole admin form (current values plus the AI's
changes), so form-level `clean()` never resets fields the AI did not name; admin-form fields that are not model fields
are refused unless they are known to be harmless (design tokens, campaign recipients), so a form field can never
trigger, say, a ticket email. (Admin actions can, and saving an event or registration can start the event's automatic
Sheet sync.)

**Reads are capped.** Search pages hold at most 50 rows and paging stops at offset 1,000 (narrow with filters
instead), member lookups return at most 50, and `view-mcp-rows` caps the records one connection reads per hour (see
[Rate limits](#rate-limits)). Bulk exports belong in I2G Admin's own export, where they are audited, not in an AI
conversation.

**Arguments are checked, long answers are cut safely.** Every tool's input schema is published closed
(`additionalProperties: false`) and the runner holds each call to it: an argument the tool does not declare is refused
with the list of those it takes, before anything runs or counts against the rate limits, never ignored (a misspelled
`filters` would otherwise list every row, an invented `dry_run` would still write).
`tests/protocol/foundation/test_handler_keys.py` checks that every key a handler reads is declared and every declared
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

- the full-access tools: `delete_record`, `run_admin_action`, `cms_delete_page`, `cms_delete_block`, and the
  outbound `send_email_campaign`, `send_sms_campaign` and `sync_registration_sheet`, and the sheet writes
  `sync_member_sheet`, `sync_project_schedule`, `sync_past_projects` and `retry_background_job`;
- a `cms_replace_blocks` that removes blocks: a list with fewer blocks than the page has (an empty list blanks the
  page), or one that stores a block an embed widget shows under a new id. Blocks are matched the way the save keeps
  them: by `id` (upper or lower case), or, in a list without any ids, by unchanged type and data. So a list of the same
  length that edits blocks is a plain write, and so is any block list on a draft page that was never published. Below
  full access the refusal names the blocks and says what works instead (resending the ids, or `cms_update_block`);
- a `cms_update_page` that takes a published page off the site or changes its route;
- an `update_record` / `create_record` that deactivates or reactivates a member, puts the site into or out of
  maintenance mode, unpublishes a semester, hides a sponsor, takes a menu, footer, header link or the project schedule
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
names each account by name and email; when the call deactivates an Admin, the decision page also shows a note only the
deciding Admin sees (it is never sent to the client): deactivating an Admin also removes its Admin access, ends its
MCP connections and ends the approvals it gave that no call has used yet.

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
- **`view-mcp-rows`**: 1,000 records an hour per connection, counted over everything the read tools return (search
  rows, member rows, a record and its inline rows). Once spent, a read that returns records is refused until the hour
  ends (reads of CMS pages and model descriptions still run); the read that crosses the cap still returns. Bulk
  exports belong in I2G Admin's own export, not in an AI conversation.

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
| Tools | `services/tools/core/` (Tool, registry, runner, argument checks, approvals, results and their safe cut, admin request bridge), `services/tools/{admin,cms,delivery,members,sheets,jobs}/`; campaign lookup, revision and progress in `services/tools/delivery/campaign_read.py`; the news feed note in `services/tools/admin/writes/feed_note.py` |
| Sheet syncs and jobs | `services/tools/sheets/` (members, schedule, past projects, revisions, snapshots), `services/tools/jobs/` (kind allowlist, access, retry), `models/jobs.py` (`McpJobLink`); dry-run plans in `apps/event/services/schedule_sync_plan/` and `apps/projects/services/sheet_sync/plan.py` |
| Approvals | `models/approval.py`, `services/tools/core/approvals.py`, the gates in `services/tools/admin/writes/gates.py` and `services/tools/cms/gates.py`, member previews and the approver-only note in `services/tools/admin/bridge/members.py`, `admin/approvals.py`, `admin/approval_view.py`; approvals end with their Admin's access in `services/owners/revocation.py` |
| Audit and rollback | `models/audit.py`, `services/audit/` (conflicts, `restorer.py` writing one rollback), `admin/` |
| Limits | `services/limits/`, scopes in `config/settings/base/integrations/request_limits/defaults/` |
| Cleanup | `services/maintenance/`, `management/commands/mcp_server_cleanup.py` |
