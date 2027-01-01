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
| `/mcp/oauth/consent/<uuid>` | The consent page (access level, delivery and Sheet opt-ins, and duration) |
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

Each approval creates a connection in **Site Settings → MCP Connections** for the chosen duration. The consent
page lists the grants it will replace. Approving revokes the same Admin's live connections with the same client
ID and redirect URI, including their tokens. Denying leaves those grants intact. Other clients and other
administrators keep their connections.

## Verify the connection

Use a normal client session with OAuth. Keep sign-in links, tokens, passwords and verification codes out of chat, shell history and issue reports. An anonymous metadata response confirms discovery only. It cannot identify an administrator or their grant.

1. Check the [protected resource](https://api.i2g.ucmerced.edu/.well-known/oauth-protected-resource/mcp) and [issuer](https://api.i2g.ucmerced.edu/.well-known/oauth-authorization-server). Confirm the exact resource URL, issuer and PKCE S256. I2G uses one resource scope, `mcp`. A refresh token or a request for offline access does not confer write permission.
2. In a client that supports authenticated MCP diagnostics, check the `serverInfo.version` in the initialization response and request `tools/list` using the same session. On 1.3.0 or newer, call `whoami` with `{}`. Compare the administrator ID, resource, connection name, expiration, access level, delivery and Sheet choices, and returned tool names with the client's list. A client using the 2026-07-28 protocol may privately cache discovery for five minutes.
3. Compare the connection in **I2G Admin → MCP Connections** with the [server discovery table](mcp-admin-capabilities.md#server-discovery-by-grant). The default grant is read only. A connection with read access omits writing tools entirely. A write grant adds ordinary edits. A full grant adds approved operations. Sending and Sheet tools require their own opt-ins. An administrator can reconnect and deliberately choose different access. Neither a prompt nor a tool argument can increase a grant.
4. For a specific operation, check `list_admin_capabilities` with the model and optional record ID. Use `describe_admin_capability` to check consent, object grants, inputs and approval. For model tools, compare `permissions` (Django hooks and generic model policy) with `effective_permissions` (generic tools after the grant). The final check runs when the form or action is submitted.
5. If the authenticated server offers a tool and ChatGPT omits it, check workspace access, developer mode, the published tool snapshot and **Tool control**. Have a workspace admin review and publish any required refresh, then start a regular chat. Deep research supports read/fetch operations only. Workspace settings and mode can restrict writes independently of I2G. See [OpenAI's custom MCP guide](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) and [tool annotations](https://developers.openai.com/plugins/plugin-guidelines). Preserve truthful annotations on write tools.

**Deployment evidence collected December 22, 2026.** The [last verified successful production workflow](https://github.com/Innovate-To-Grow/Innovate-To-Grow-Website/actions/runs/50617253740) referenced [the 1.1.0 source](https://github.com/Innovate-To-Grow/Innovate-To-Grow-Website/blob/ef537c293c73fcf8eac1ef3ab336833ed97da386/src/apps/mcp_server/services/protocol/instructions.py), which already registered writes and filtered tools by grant. A [newer deployment](https://github.com/Innovate-To-Grow/Innovate-To-Grow-Website/actions/runs/50935290863) was waiting for manual approval at inspection. A deployment record is indirect evidence. Check the authenticated version before diagnosing an individual connection. No live administrator session was available to confirm the specific ChatGPT grant, tool snapshot or workspace restrictions.

**Reproducing the grant check locally.** The [ChatGPT discovery test](../../src/apps/mcp_server/tests/oauth/flows/test_chatgpt_discovery.py) uses the repository's saved client metadata and a test account. It follows PKCE authorization, browser consent, initialization, authenticated discovery, a CSRF-protected approval, refresh and revocation. The same resource scope returns different tool sets depending on the access level and the two opt-ins. These results cover the I2G server. They do not establish which grant or snapshot a specific ChatGPT workspace uses.

## What changed from the 1.2.0 checkout

The [initial 1.2.0 checkout](https://github.com/Innovate-To-Grow/Innovate-To-Grow-Website/blob/c3ace351299168f298e4d534479b3e5ee0a085a2/src/apps/mcp_server/services/protocol/instructions.py)
and the [subsequent Admin flow changes](https://github.com/Innovate-To-Grow/Innovate-To-Grow-Website/pull/1046)
share a version number. This implementation includes the latter's recipient and job monitoring, file uploads,
inline format, long reads, call limits, protected accounts and consent replacement. It adds the following paths
relative to the initial checkout. The [matrix](mcp-admin-capabilities.md) covers each route and interactive step.

| Area | Previous limitation | Current entry point |
| --- | --- | --- |
| Discovery | The generic list excluded protected models. The client could not inspect the effective connection. | `whoami`, `list_admin_capabilities`, `describe_admin_capability` |
| Edit forms | Record edits omitted inline formsets, files, list editing and form-specific controls. | `describe_model`, `create_record`, `update_record`, `<model>.list_edit` and model-specific forms |
| Actions | Several actions required an intermediate page, download or selection review. | `list_admin_actions`, `describe_admin_action`, `preview_admin_action` and the indicated executor |
| History and protected data | Private models and individual change histories were missing from record tools. | `get_record_history`, `<model>.records` and the [protected field table](mcp-admin-capabilities.md#protected-record-details) |
| Custom pages | Previews, imports, exports, scanners, dashboards and configuration workflows were outside generic record operations. | Discover a registered workflow, preview it and use the execution tool for approved changes. |
| Publishing and delivery | Campaign queueing and specific Sheet syncs existed. Public edits needed stronger review and other delivery and retry paths were missing. | Review publication changes, resolve audiences and use the delivery, Sheet and worker tools below. |
| Challenges and credentials | Sign-in, challenges, private files and credential provisioning require a person. | Follow the [signed-in continuation](mcp-admin-capabilities.md#human-continuations) and resume with a record ID. |

## Tool catalog

The [generated capability matrix](mcp-admin-capabilities.md) maps registered models, forms, inlines, filters, actions, worker kinds and custom routes. With the 1.3.0 registry an authenticated read connection discovers 27 tools. Edit access exposes 39. Full access exposes 45, increasing to 50 with delivery alone, 49 with Sheets alone or 54 with both. The workflow catalog is separate. The [grant table](mcp-admin-capabilities.md#server-discovery-by-grant) is generated from the registry and checked against authenticated discovery in tests.

| Purpose | Tools | How to use them |
| --- | --- | --- |
| Identity | `whoami` | Compare the effective server-side tool list with the client. |
| Catalog | `list_admin_capabilities`, `describe_admin_capability` | List registered models and workflows. Filter by `model`, add `pk` for object checks, follow `next_offset` and use the exact operation name. |
| Actions | `list_admin_actions`, `describe_admin_action`, `preview_admin_action` | Check the selected model. Use the indicated tool. Only actions routed to `run_admin_action` take the generic action preview. |
| Named workflows | `preview_admin_operation`, `execute_admin_operation` | Supply `operation` and `parameters`. Preview reads or validates a write. Execution requests review. Follow `next_step` to distinguish a repeated MCP call from an owner submission in Admin. |

### Ordinary forms, inlines and files

Use `describe_model` without a primary key for the add form and with one for the change form. Choose from the listed fields, related models and choices. Use `admin_filters` with a declared sidebar parameter and one of its current choices. Read the row before changing it and pass previously read fields in `expected` to catch concurrent edits. `get_record.form_values` provides the editor's initial values for design controls, ticket selectors and email format. For an HTML draft, edit the unprefixed `form_values.body` with `body_format` set to `html`. Do not copy its storage marker into the editor.

The catalog reports `requires_approval` on full-access tools. A direct write with `conditional_approval` can also require review based on the actual fields, visibility and Admin confirmation settings. The server makes that decision after validating the submitted form.

Use `get_record_history` with `model` and `pk` to inspect the Admin history of an accessible object. It lists the action, time, actor ID and recognized field names from structured changes. Follow `admin_url` while signed in to read the original notes. This keeps free text, prior values and private labels out of the tool response. Use `admin.LogEntry.records` to locate older activity for deleted objects.

For example, an existing semester's project can be changed through its actual inline. Replace the placeholders with IDs from `get_record`. The parent form and every editable inline formset validate together.

```json
{
  "model": "projects.Semester",
  "pk": "<semester ID>",
  "values": {},
  "inlines": {
    "projects.Project": [
      {"pk": "<project ID>", "values": {"team_name": "Solar Team"}}
    ]
  }
}
```

Check `describe_model.inlines[].create_fields` for each new row and `get_record.inlines[].rows[].editable_fields` for existing rows. Use `member.add_with_contacts` for a new member or `member.contacts` for an existing member, including the same `inlines` object. The signed-in connection owner types the confirmation in Admin, then the client repeats the MCP call. Administrators may clear a phone's verification. To verify it again, open the phone in Admin and finish the SMS challenge.

Add a row with `{"values": {...}}`, edit it with `{"pk": "...", "values": {...}}` or remove it with `{"pk": "...", "delete": true}`. Supply `values` on the parent for creation. An update may change only inlines. Deleting a row and changing public rows both require review. The parent owns the relationship. Do not submit management fields. A request accepts up to 100 inline edits. For a standalone related record, pass its parent ID through the registered field on its own add form. The `<model>.list_edit` workflows use the real changelist formset. A deletion involving more than 500 rows, including related rows, exceeds the rollback limit. Review the cascade in the signed-in Admin and either use smaller batches or complete the deletion there. When an edit affects too many rows to roll back, MCP still checks the reviewed dependencies before writing and records the rollback limit in its call log.

Use `cms_upload_asset` with `filename` and `content_base64` to create an asset. A data URL is accepted. The
server checks the extension, contents and SVG safety without retrieving a URL. Every upload requires a signed-in
approval at Write or above. The preview shows the proposed filename, name, size and SHA-256 digest. A successful
upload has a public URL. Even a rollback leaves the file in media storage. Its default limit is 5 MiB,
configurable with `MCP_ASSET_UPLOAD_MAX_BYTES` up to the Admin limit of 20 MiB. Only this tool accepts the
larger base64 request body. Other calls retain the 1 MiB limit. Use `create_record` or `update_record` with a
`values.file` object for a reviewed file edit. The Member form accepts `profile_image` in the same format.
The generic upload and workbook limit is 700 KiB. Larger files and password-bearing workbooks go through Admin.
File approval shows metadata and a digest. Complete approved downloads at the returned `admin_url` within ten
minutes, signed in as the connection owner. A change to the reviewed data invalidates the export. Private response
exports require the requester's per-form grants.

### Named workflows

For a read, call `preview_admin_operation` with the parameters from discovery. For example, the following previews an existing email draft without sending it.

```json
{"operation": "campaign.email_preview", "parameters": {"pk": "<campaign ID>", "offset": 0}}
```

For a write, preview first, then pass the same object to `execute_admin_operation`. A response with
`status=approval_required` has made no requested changes. The connection owner reviews the exact proposal at
`approval_url` in I2G Admin. Follow the server's `next_step`.

* For ordinary approvals, repeat the unchanged execution call once after approval.
* If `finish_in_admin` is true, the owner uses **Apply in I2G Admin**. This is the final submission. It validates
  the grant, current permissions and reviewed state, then uses the same application service. It creates no
  approval that the client can redeem. Do not repeat the execution call. Look up the outcome with
  `preview_admin_operation` and `{"operation":"approval.status","parameters":{"approval_id":"<ID>"}}`.
  Check both `status` and `execution`. A consumed decision alone cannot prove delivery. The receipt contains
  only selected identifiers, status and counts.
* A stale review needs fresh data and a new decision. Check the call log or job status before retrying after a
  transport failure.

* For protected models, use the listed `.records` workflow to inspect metadata. Access to form answers, grants, moderation and private exports still depends on per-form rights. For account roles use `member.access`. Only the signed-in connection owner can review named workflow requests and their detailed call logs. Only the browser may handle passwords, verification challenges, impersonation and credential material.
* Use `cms.preview` for an authenticated preview link. Changing public content requires approval. Page, project and form imports call their existing validators. A staged member import uses the same row choices and conflict checks as the browser. Use `members.stage`, `members.review` and `members.choices` to prepare the batch. Preview `members.apply` to select its completion path. A batch without a supplied default password uses the owner's typed `import` approval and exact MCP replay. A batch with a supplied default password requires **Apply in I2G Admin**. The private review lists affected Admin accounts. Check `approval.status` for `receipt.status=applied` and the outcome counts. If the service returns a stale or failed result, return to the batch review.
* Use `campaign.sms_preview` or `campaign.email_preview` before delivery. Inbox lists show subjects and snippets visible in Admin. A page may contain fewer messages than requested to fit the response. Follow `cursor` until it is null, and use the Admin link for a message marked `details_omitted`. Inbox detail returns the message body as text, with `next_offset` for longer messages and a signed-in link to the rendered message. Review the quoted original in Admin before approving a reply. Use the existing delivery monitors to review failed addresses, retry drafts and paused recipients.
* See the matrix for ticket and check-in flows, schedules and awards, helpdesk, provider readiness, rate limits, site settings, maintenance and worker controls. Actions that require interactive verification explicitly identify their Admin step. Return to discovery after completing the step.

#### Downloading a filtered list

For `<model>.export`, choose columns from `describe_admin_capability` and set `format` to `xlsx` or `json`. Select rows with `pks` (up to 100), `all: true`, or the same search and filters as the list. These choices are mutually exclusive. A filtered export includes every match across pages. For example, use the following to preview a sorted list.

```json
{
  "operation": "projects.Semester.export",
  "parameters": {
    "filters": {"is_published": true},
    "ordering": ["-year"],
    "columns": ["year", "season"],
    "format": "xlsx"
  }
}
```

Member Excel and vCard downloads also accept the member list's filters. Both CMS page exports accept `query` and `status` from `cms_list_pages`. After approved execution, pass the returned `execution_call_id` to `files.read_export` on the requesting connection. Small files are returned as Base64. For larger files, fetch `download_url` with the bearer for the same MCP connection on the configured server origin. The signed-in owner may also use `admin_url`. Each route rechecks access, the selected rows and computed column values.

#### Form grants and private exports

Read `forms.grants` before changing access. To transfer responsibility in one review, pass the form `pk`, the new manager's `member_id` and their full `capabilities` to `forms.access`. Use `other_grants` for existing members whose permissions change at the same time. Each entry takes `member_id` and the complete replacement `capabilities` list. An empty list revokes that grant. Admin validates the combined result, including the last-manager rule.

For example, to export unreviewed submissions, preview the following operation with a real form ID.

```json
{
  "operation": "forms.export",
  "parameters": {
    "form": "<form ID>",
    "format": "csv",
    "admin_filters": {"status": "submitted"},
    "filters": {"reviewed": false}
  }
}
```

Use `query`, `filters` and `admin_filters` as on the form's response list, or supply `pks` alone to select up to 100 responses. Omitting both selections includes every submitted response for the form. Check the count before approving. A changed selection requires fresh review. Pass the returned `export_id` to `forms.export_status` as `pk`. Once ready, request and replay `forms.download_export` for the same ID, then use the returned file locator. The export summary records whether a search was applied and omits the search text.

### Record and CMS tools

| Minimum grant | Tools |
|---|---|
| Read (11) | `list_models`, `describe_model`, `search_records`, `get_record`, `get_record_history`, `find_members`, `get_member`, `cms_list_pages`, `cms_get_page`, `cms_check_route`, `cms_block_types` |
| Write (11) | `create_record`, `update_record`, `run_admin_action`, `cms_create_page`, `cms_update_page`, `cms_insert_block`, `cms_update_block`, `cms_move_blocks`, `cms_replace_blocks`, `cms_duplicate_page`, `cms_upload_asset` |
| Full (5) | `delete_record`, `cms_delete_page`, `cms_delete_block`, `cms_sync_news_feeds`, `cms_scan_project_sponsors` |

Use `cms_duplicate_page` for a single draft copy. The page-list action also supports a selection. For a public
news sync, supply an optional `source_id`. The preview lists the active sources and contacts no feed. The
sponsor scan previews the organizations and years before adding to the public wall. Both publication tools
require approval. Use `get_winners_display` at read access, `schedule.winners_preview` with change permission for
unsaved edits, and `update_winners_display` at edit access. Turning the display on or off and editing visible
winners require full access. Type the reveal phrase shown by Admin when required.

Use `get_record` with `field` or `cms_get_page` with `block_id` to read a long value. Start at `offset=0` and
follow `next_offset` until it is null. Each chunk holds at most 50,000 characters, fewer when escaping would
exceed the result budget. Concatenate the chunks before decoding JSON. Each field still needs read permission.

**Replacing page blocks.** Check `block_count` and `truncated_fields` before using a `cms_get_page` result. A page
can have 245 blocks even when the response shows only 50. A single block can also hold a long list of FAQ items
or sponsor IDs. If the server needs to shorten a list inside a block, it returns a `[cut by MCP: …]` marker in
its place. Writes containing that marker are refused. Discard partial lists from earlier reads too.

For a targeted edit use `cms_update_block` with only the changed top-level keys in `data_patch`. To edit an item
in a list, first read the complete block with `cms_get_page` and `block_id`. A large write receipt lists
`page.blocks` in `truncated_fields` whenever it omits the blocks, even if metadata or warnings were cut as well.
For a whole-page edit follow these steps.

1. If the page was cut, call `cms_get_page` with the page reference, `blocks_as_json=true` and `offset=0`. Follow
   `next_offset` until null. Check that all chunks have the same `updated_at` and `length`. Join their `chunk`
   strings and check the character count against `length` before decoding the JSON array. If either value changes
   or the server reports a change during a read, discard all chunks and start again at offset 0. Check the number
   of blocks against `block_count`.
2. Keep the ID of each block you retain. For a page too large for one normal read, `cms_replace_blocks` requires
   `remove_block_ids` to list exactly the existing IDs the replacement would discard, even on a new draft. Omit it
   when keeping all IDs. This check runs before any required approval.
3. Supply `expected_updated_at` from the version you edited. A sponsor merge that changes a custom wall and
   a schedule deletion that removes a block's schedule pin both advance the affected pages' timestamps. If a write
   is stale, read again and reapply the intended change to the latest blocks. Other block tools and `cms_update_page`
   also accept `expected_updated_at`.

**Other calls.** A page looked up by a slug holding "/" is answered with a hint that a
path such as /about goes in `route`. `update_record` on a news article a news feed sync rewrites says so: the feed's
next sync (*Sync this feed* or *Sync all active feeds*) puts back its title, link, summary, image, author and date, and
the article page's text and hero image, so the edit belongs at the source.

### Campaigns and registration sync

| Minimum grant | Tool | How to use it |
|---|---|---|
| Read | `get_campaign_status` | Supply `channel` (`email` or `sms`) and `campaign_id`. Check eligible and skipped counts, SMS quiet hours or delivery progress (`uncertain` deliveries counted apart from `failed` ones). Draft status reports the full audience (`audience_total`), eligible recipients (`total`) and skipped recipients (`skipped`). |
| Read | `get_registration_sheet_status` | Supply `event_id` to check the configured destination hint, state, generations, conflicts and the latest sync job (`latest_job`) locally. |
| Full with delivery | `send_email_campaign` | Queue the full reviewed eligible audience for a saved draft with the status result's `send_arguments`. |
| Full with delivery | `send_sms_campaign` | Queue the full reviewed eligible audience for a saved SMS draft. Opt-outs and quiet hours still apply. |
| Full with delivery | `sync_registration_sheet` | Queue an immediate sync with the status result's `sync_arguments`; the answer's `job_id` follows it. Only the event's configured managed table is in scope. |
| Read | `get_email_monitoring_summary` | Review aggregate outcomes and provider health for 24h, 7d, 30d or a custom range. |
| Read | `get_ticket_email_status` | Give `registration_ids`. Review counts, held rows and the proposed revision. |
| Full with delivery | `send_ticket_emails` | Use unchanged `send_arguments` from ticket status. Each accepted registration gets a separate job. |
| Full with delivery | `send_test_email` | Queue one notification to the calling administrator's current primary address. |

After a worksheet conflict, use `registration.sheet_preview` to review the current sheet. Once the conflict is
resolved, use fresh `sync_arguments` to request approval for a manual sync. The worker checks the sheet again.
You can also request a fresh approval to retry an existing failed manual sync job once its conflict is resolved.
With delivery consent and event change permission, set `details` to `canvas`, `layout` or `migration` for the values and tables shown in Admin. Follow the returned offsets and confirm the fingerprint still matches between pages.

A queued ticket's delivery revision binds the event, ticket, recipient addresses and which addresses may receive
a sign-in link. A later change stops the worker before issuing links or contacting a provider. Queued, sending
or uncertain tickets are held from new sends. Phone-only registrations without a destination are skipped.
Check uncertain delivery in Admin before deciding on a resend.
To retry the original failed or uncertain background job, use `jobs.retry` with delivery access and type
`retry with duplicate risk` in Admin. Both the approval and the worker check the reviewed recipients and
ticket details, including for initial registration emails. A retry cannot replace a stale delivery revision.
Use the ticket status and send tools to review a new send.

The exact Admin selection or **Send All Tickets** action, `tickets.send`, and the registration form's
`tickets.create_and_send` and `tickets.save_and_send` controls require the owner's typed review in Admin.
Repeat the same MCP request to send after commit. Sending all requires the event name. These forms check
pending or uncertain delivery before sending.

### Sheets and worker tools

| Minimum grant | Tool | Inputs | What it does |
|---|---|---|---|
| Read | `get_member_sheet_status` | none | Member sheet sync settings (sheet hint only), last run, rows written, latest job, redacted error, impact and `sync_arguments` |
| Read | `preview_schedule_sync` | optional `schedule_id` | Reads the active or explicitly selected schedule's sheet; projects created/updated/deleted, sections, tracks, slots, skipped, duplicate and conflicting rows; `sync_arguments` |
| Read | `preview_past_projects_sync` | none | Reads the Project Resources sheet; projects created/updated/deleted, new or republished semesters, skipped and duplicate rows, large-deletion warning; `sync_arguments` |
| Read | `get_background_job_status` | `job_id` | Status, timing and attempts of a visible job, with a reviewed retry path when available. |
| Full with sheet sync | `sync_member_sheet` | `revision` | Queues a full rewrite of the configured member sheet on the worker |
| Full with sheet sync | `sync_project_schedule` | `schedule_id`, `revision`, optional `selected_schedule` from the preview | Rebuilds the previewed schedule from its sheet (not rollbackable) |
| Full with sheet sync | `sync_past_projects` | `config_id`, `revision` | Creates, updates and deletes sheet-synced past projects (rollbackable) |
| Full with sheet sync | `retry_background_job` | `job_id`, `revision` | Requeues one failed or uncertain sheet sync job |

For other workers, follow the returned `review_operation`. Use `jobs.retry` with `pks` for a reviewed selection. Only eligible failed or uncertain jobs are queued. The review identifies skipped jobs and the risk of duplicate deliveries. A change to the selection's status invalidates the review. Delivery and Sheet retries enforce their respective opt-ins. For a private response export use `forms.export_status` and `forms.retry_export` with the export ID as its requester.

The `unavailable_actions` and legacy `admin_only` fields in `describe_model` explain the limits of generic execution.
Use `list_admin_actions` and `list_admin_capabilities` to resolve dedicated workflows. The `notes` field warns
about data overwritten by syncs and members created without contacts. `run_admin_action` returns created IDs when available.
`get_record` and `search_records` show a CMS asset's `public_url`, `extension` and `is_image` (`get_record` also its
`size`) and the Site Settings `design_tokens`. A search offers no `next_offset` past offset 1,000. The CMS block tools
take block ids in any case, and a block write warns about sponsors a `sponsor_custom_wall` block picks that the
sponsor wall will not show (hidden, or with no visible sponsor year). When a page adds a sponsor during an
approved `sponsor.merge`, the server can stop the merge and request a fresh preview and approval. If the merge
has already locked that sponsor, reload the page after the merge and check the sponsor IDs before saving again.
In the Admin editor a conflict cancels the entire save, including publication and route changes. A duplicate
or rollback that would reintroduce a missing sponsor ID is refused. Undoing a label, order or content change
keeps an already-stored missing selection. Check the current wall and select a live sponsor before copying or
making a corrective edit. Forcing a rollback cannot reintroduce a deleted sponsor selection.

## Admin approval and delivery

Apply migrations and run the normal worker with `BACKGROUND_JOBS_ENABLED` enabled. On the OAuth consent page,
choose full access and enable delivery and registration sheet sync. Both delivery and Sheets opt-ins default to off.
If the worker is disabled, campaign and registration sync status tools report the blocker. Queueing tools refuse to
start an in-process sender.

The queueing tools are full-access tools, so each call waits for an **Admin's approval in I2G Admin** like the other
destructive calls (see [Approvals](#approvals)). They also set `readOnlyHint=false`, `destructiveHint=true`,
`openWorldHint=true` and `idempotentHint=false`, so a client can show its own prompt too. The first call queues
nothing: it stores an approval request whose preview shows the campaign name, channel, audience, recipient and
skipped counts, SMS quiet-hours hold, the start of the message, when the draft last changed and a link to it in
I2G Admin (or the event, sheet suffix, worksheet and mode), and answers with that preview
and the request's `approval_url`. Only the same call repeated after an Admin approves it queues the work.

The campaign excerpt in MCP is limited to 400 characters. New requests also keep a copy of the full draft in
the approval record for signed-in Admin review. For HTML drafts the review shows text and link destinations.
Open **View HTML source** for the markup. The preview does not fetch images or expand each recipient's personal
fields. For older requests with only an excerpt, check the full draft in Admin before approving.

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
   destination when the worker runs. Keep sheet settings stable until it finishes. See `registration.sheet_settings`,
   `registration.sheet_preview` and `registration.sheet_layout` for settings, conflicts and structural changes.

MCP and Admin use the same application database. Queue creation and Admin history share a transaction. Successful
outbound calls are audited as irreversible. Rolling back a database edit cannot recall messages or undo a sheet
update. The registration sync action is excluded from `run_admin_action` so it cannot bypass the dedicated tool, and
the campaigns' *resume paused recipients* actions (which deliver messages) are offered through `run_admin_action`
only to a full connection with delivery enabled while background jobs are on. Use `tickets.send` for ticket mail,
`sync_member_sheet` for the member sheet, `cms.RouteRedirect.retry_edge_sync` for the hosting provider, and the
model's reviewed export workflow for file retrieval. The changelist handler refuses unreviewed actions before it
requests approval. The matrix and `tests/admin_tools/bridge/test_action_review.py` enforce explicit review.

### Sign-in tokens

Outstanding and blacklisted refresh tokens are read-only in Admin and MCP. The protected records tools accept search by user ID or JTI. Returned records and call summaries omit both the JTI and the signed token.

### Broadcast audience

An approved email or SMS send queues the entire eligible audience in the same per-recipient outbox used by Admin.
The review shows the full audience total, the eligible recipient count and the skipped count, including suppressed
addresses or opted-out numbers. The signed-in Admin types the campaign name. Recipient previews stay paginated,
and delivery status reports aggregate progress. If the draft or any part of the audience changes, get a fresh
status and approval before retrying.

The *resume paused recipients* action reports the count of paused recipients it would resume. After approval, it
queues those recipients through the same outbox. A change in the reviewed paused recipients requires a new approval.
Ticket email sends keep their own batch limit. The
[delivery rates](../integrations/limits/delivery-rates.md) pace queued deliveries per channel and per day.

## Roll back an MCP call

Use `rollback.calls` through `preview_admin_operation` to find reversible calls visible in your Admin call log.
Pass a `call_id` to see the affected rows and any conflicts. A full connection can propose `rollback.apply` with
that ID through `execute_admin_operation`. After approval, repeat the exact request and read the affected record
again. A partly reversible call restores only the recorded database changes.

Use `rollback.selected` with up to 100 visible call IDs to review and roll them back together, newest first.
The result reports the calls skipped due to conflicts or lack of reversible effects.

If newer edits conflict, inspect them first. A separate proposal with `overwrite_later_changes: true` requires
the owner to type **overwrite later changes**. Any further change to the reviewed state requires fresh approval.

## Google Sheet syncs and background jobs

The synchronization tools reuse the member sheet job, schedule sync, past projects sync and durable worker queue.
They use the saved destination. Generic `update_record` cannot change a schedule's `sheet_id`, `tracks_gid` or
`projects_gid`. Use the approved `schedule.source`, `schedule.add` or model configuration operation to edit the
source. Job retries never accept a raw worker name, payload or handler.

Use `authn.MemberSheetSyncConfig.add` and `.change` to choose the member export destination, and
`projects.PastProjectsSheetConfig.add`, `.change` and `past_projects.auto_sync` to configure the past-project
import source and cadence. `authn.MemberSheetSyncConfig.delete_selected` removes selected configurations.
Approve these operations by typing the confirmation in Admin, then replay on the original connection. An existing
request labeled **Apply in I2G Admin** still finishes in the browser.

Choose full access and the Google Sheets opt-in (`McpConnection.allow_sheet_sync`) for sheet sync and retry tools.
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

`get_background_job_status` checks the Background Job queryset and object permissions. Sheet jobs also check the
owner's access to the associated settings or event. The status omits payload, deduplication key, claim token and
stack trace. `retry_background_job` checks the revision, destination, competing work and conflict state for a failed
or uncertain member or registration sync. An approved `jobs.retry` call can retry a reviewed worker kind through
the same queue under row locks. Delivery jobs require the delivery opt-in and explicit acknowledgement of possible
duplicates. For a private form export, use `forms.retry_export` with the export ID as its requester. Attempts are
preserved. A successful retry response means the worker can pick up the job. Check status again for completion.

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

**Consent** is per connection. Sign in through the normal Admin flow and verify the client and redirect host.
Read is the default. Write adds ordinary form changes and preserves Admin confirmation prompts. Full adds high-impact operations with a separate approval for each execution. The server
omits higher-level tools from discovery and denies direct calls without the required grant. Dynamic gates also
protect specific inputs to editing tools.

* Delivery covers campaign and ticket sends, email and SMS actions, replies, delivery settings and registration sync.
* Google Sheets covers member, schedule and past-project configuration, syncs and retries. Some registration
  workflows also require delivery. Use the operation's `opt_ins` and any job-specific blockers.
* Durations are one hour, eight hours, 24 hours (default), seven days and 30 days.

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

**Permissions** follow the owner at the time of each call. Generic record tools enforce the shared `safe_orm`
policy and the registered Admin's queryset, permission, field and form hooks. Permission-specific adapters handle
protected apps such as Helpdesk and Dynamic Forms. They use explicit output columns and application grants.
Individual member reads (`get_member` and `get_record` with `authn.Member`) include the effective
`admin_role` of that member. After the owner approves `member.access` in Admin and the client repeats the call,
`approval.status`
returns a receipt with the member ID and resulting role on the requesting connection.

Find a named grant with `mcp_server.McpConnection.records`. It uses the Admin connection list and includes
the displayed owner and client hostname. Propose `connection.revoke` with its `connection_id` or
`connection.revoke_selected` with a list of `connection_ids`. Review in I2G Admin, type the requested
confirmation and repeat the same request once. Revoking a connection ends both access and refresh for
that grant. If you revoke the grant carrying the request, reconnect before making another MCP call.

Use `member.access` for role changes and the `account_type` sidebar filter on `search_records` for Admin and regular accounts. The signed-in owner types the role-change confirmation. Changing sign-in contacts invalidates the review. Deactivating or deleting another active Admin requires full access, typed approval, and the existing self-lockout and last-Admin checks. Standalone contact writes, the primary-address switch
and phone normalization use typed approval by the signed-in connection owner. The client then repeats the
original MCP call on the requesting connection. Verifying a phone still requires the SMS challenge in Admin.

Provider and site settings retain their reviewed field projections. SMS settings and member and past-project
sheet settings use typed review and original-grant replay. The live send-verification controls also require typed approval, which is recorded before replay. Credential entry uses a signed-in Admin handoff. Private assistant conversations and messages have protected read, history and reviewed export operations scoped to their Admin permissions. Selections and confirmations are checked again at execution.

A partial form patch carries the current values for all omitted fields through validation. The approved ticket
mail workflows explicitly enable the extra send control. Ordinary registration and event edits retain any
automatic synchronization configured in the application. The reply and audit notes identify applicable
registration Sheet, member Sheet and Amplify redirect syncs. Restoring a row cannot undo an external update.

**Read limits** apply across calls. Generic searches return at most 50 rows per page, through offset 1,000.
Member lookups return at most 50. Other workflows indicate their own page boundaries with `next_offset`.
Use an approved export for bulk data. Retrieve the file on the same OAuth connection or in signed-in Admin.

For one Dynamic Form attachment, call `forms.download_upload` with the `upload_id` returned by `forms.answers`.
This full-access operation needs the form's `view_responses` and `download_files` grants and the usual approval.
It returns an `execution_call_id` and a `download_url` for that single file, without creating an archive.
`files.read_export` returns only metadata for these streaming attachments (`download_url`, `content_type` and
`disposition`), not their bytes. Retrieve the content with an authenticated GET on `download_url` from the same OAuth
connection, or open `admin_url` as the signed-in owner. Only current attachments of submitted responses are served;
temporary, replaced and quarantined uploads are refused. Every actual file read is re-authorized and audited.

**Resuming paused campaign recipients** queues the reviewed paused selection. The server rechecks the audience before replay.

**Arguments and response limits.** Tool schemas reject undeclared keys before a call can change anything.
An unknown argument still counts toward the rate limit. A misspelled `filters` or invented `dry_run` fails
instead of silently changing the requested operation.
`tests/protocol/foundation/test_handler_keys.py` checks that every key a handler reads is declared and every declared
one is read. An answer over 60,000 characters stays valid JSON. The server shortens long texts first and then long
lists. Check `truncated_fields` and `truncation_hint` before using the result. Shortened text ends with
`[cut by MCP: … more characters]` and a write containing that mark is refused. The outer `blocks` array can
contain a prefix of valid entries even when every visible block is complete. Recover the entire list before
using it in a replacement.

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
a write keeps a bounded result summary. Form hooks write Django history and service-specific audit records.
The server retains call logs, changes and approval requests for 90 days by default (see [Cleanup](#cleanup)).

Database changes in a tool call share a transaction with its snapshots. Named workflows consume the approval before attempting the operation. External effects and
storage writes can survive a rollback. Named workflows identify irreversible effects in the call log. Generic
changes that support rollback use **`McpChange`** before/after snapshots of the object and affected rows such as
inline children, cascades or CMS blocks. Snapshots exclude protected data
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
page's), so a read taken before it no longer passes `expected_updated_at`. CMS rollbacks lock the affected pages
before their blocks, in the same order as sponsor merges and schedule cleanup. Undoing page creation or a redirect
may ask you to reload and retry if another edit holds an affected page. A redirect the call created
by moving a CMS page is deactivated, not deleted. A rollback never writes those rows or fields back, forced or not:
an existing row keeps its current password, status, flags and permissions, and a row it recreates gets them closed
(no usable password, inactive, unverified, no permissions), so a recreated account is reactivated in the Members
admin. A call that changed any of them (a delete that cascades into such rows, a deactivation, a password change) is
marked partly reversible with a note naming the rows and fields, and so is a call that touched event registrations,
because the registration Sheet is not re-synced by a rollback.

## Approvals

Client prompts are additional safeguards. The server determines the grant, validation, preview and required
approval independently of the client's annotations. When `ADMIN_REQUIRE_CONFIRMATION` is enabled, the same
form diff and skip rules determine whether an ordinary save needs review. A Write connection can request
and complete that review. An unchanged form or a form exempted by its Admin may finish in one call.
Full-access tools always require approval. Ordinary editing tools also require a full grant and approval
when a change crosses a protected boundary, including the following.

* Publishing pages, editing live blocks, taking content offline, removing blocks from published pages, changing
  redirects, public schedules, active menus, site CSS, sponsor visibility or live projects.
* Changing account status, sign-in protections, maintenance mode, feed sources, embed hosts and other gated fields.
* Deleting records or inline rows, uploading through a generic form, running named writes and executing
  changelist actions, except the action that makes draft campaign copies. Even `publish_selected` needs full
  access and approval because it makes projects public. Delivery and Sheet operations can require separate
  consent flags. `cms_upload_asset` uses the same file checks as the Admin uploader and always requires review.

See `services/tools/admin/writes/gates.py`, `admin/related/publication.py` and `cms/gates.py` for the complete
conditions. The first execution request returns `approval_url` and a preview. Open that URL or choose **Review**
in **Site Settings → MCP Connections → Approvals**. Check the client, account, target, changes and warnings.
Where both values are available, **When requested** shows the value at review time and **Proposed** shows the
requested change. The decision and history pages show labelled fields, including nested values, without a raw
request or preview dump. The separate MCP call log retains its existing audit records.

An ordinary page or record save marked by the server needs one click on **Approve draft** or **Approve save**.
High-impact requests such as publication, deletion, access changes and campaign sends keep their confirmation
checks. Type the phrase on the page and complete any required acknowledgements. For a campaign, type its name.
**Deny** needs no phrase. Opening the link or leaving the page makes no decision. The server accepts decisions
only from a signed-in Admin through a CSRF-protected POST and records the decision in Admin history.

After a standard approval the client repeats exactly the same call with the same connection and arguments.
If the response says `finish_in_admin`, the owner applies the form in the browser instead. Each decision
authorizes one submission. Each step lasts **ten minutes**. Undecided requests and unused approvals lapse.
A denial refuses the same call for ten minutes. Named workflows consume the decision even on failure because
a provider can accept a request and lose its reply. Transactional record tools claim their decision in the
write transaction. If a bound revision changes, the stale approval expires
and the next request needs a fresh review. A revoked or expired connection cannot be used to approve a request.
Each approval links the requesting call, decision and execution.

When resuming paused deliveries or revoking links, the action preview includes affected counts. The decision
also covers the exact rows, so replacing one recipient with another requires fresh review even if the count
stays the same. Restoring a CSS revision checks the current live CSS. A batch with mixed results from enabling
redirects, duplicating pages or resending invitations returns `partial_success` and the Admin messages.
Review the failures before selecting any rows again.

An approval counts only while the deciding Admin remains active. Demotion, deactivation or a password
change ends that Admin's unused approvals. The client's next request explains why a fresh decision is
needed. Deactivating members with the changelist action refuses the entire selection if it includes
an active Admin.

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
- **`view-mcp-rows`** allows 1,050 records an hour per Admin across all their connections. The page crossing
  the limit is returned. Once the budget is spent, the server refuses further reads that return records until
  capacity is available. Single-record tools such as `get_record`, `get_member` and `cms_get_page` can still
  finish one lookup. Each chunk counts as one record. Use approved exports for bulk work.

The three tool limits use sliding windows over the database call log on all workers. Failed and refused calls
count against the per-connection limit except calls refused by the rate limit itself. Successful reads record
`rows_read`. Migration `mcp_server/0005` adds this column and the lookup indexes. It updates the seeded policy
only when staff have left its original value unchanged.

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

## Adding Admin functionality

From the repository's `src` directory, run the following with the development or unit settings and a migrated test database.

```console
python manage.py mcp_admin_coverage
python manage.py mcp_admin_coverage --write
python manage.py mcp_admin_coverage --check
python manage.py test apps.mcp_server --testrunner=apps.mcp_server.tests.helpers.parity.AdminParityRunner
```

The first command reports missing declarations. Review changes to the generated matrix before including them in
the same change as the Admin feature. CI verifies the committed file after applying migrations. The parity
runner also checks successful OAuth call log updates during the complete, single-process MCP suite. It covers
every tool and named adapter, model and action discovery for every registered model, each generic model's
description, search, detail and history, and every generic write and action. A preview never satisfies a write
case. Run a focused test with the default runner while developing it.

A standard ModelAdmin uses runtime discovery. For a new custom action, explicitly review its permission, request inputs,
effects and response. Only simple, reviewed changelist actions belong in `admin/bridge/exposure.py`.
For additional form controls, routes or compound workflows, declare an adapter or a documented browser continuation.

Use `register_operation` in `services/operations` and import the module from its package at startup. For any
workflow requiring the owner's final submission, declare that policy in `Operation.finish_in_admin`, return a
redaction-safe proposal and test the actual CSRF-protected decision page. This
illustrative adapter reads one visible object. Replace the example route with a registered Admin URL name.

```python
from ..framework.registry import PK, Plan, register_operation


@register_operation(
    "semester.status",
    "Read the semester's publication state.",
    "projects.Semester",
    permission="view",
    fields={"pk": PK},
    read=True,
    routes=("projects_semester_status",),
)
def status(inv):
    inv.ctx.count_rows(1)
    return Plan({"published": inv.obj.is_published})
```

* The registry validates a closed JSON Schema. It resolves the ModelAdmin, request and object using the caller's
  identity. The optional `authorize(ma, request, obj)` callback enforces additional object grants during discovery
  and execution. Declare `actions=(... ,)` for action names and `opt_ins=(... ,)` for additional consent.
* A write omits `read=True`. Prepare its validated form or application service plan without effects. Bind related
  rows or external revisions with `inv.ctx.bind_rows(rows)` or `inv.ctx.bind_state(state)`. Return
  `Plan(preview, commit)`, where the closure calls the same service as Admin. Only the closure may save, enqueue,
  send, issue a token or write a file. Keep untrusted content out of commands and credentials out of previews.
* A preview runs inside a rolled-back transaction. It cannot undo network calls. Never call a sending service,
  arbitrary view, HTTP destination or function supplied by the client in the preparation phase. Wrap changes
  and scheduled work in the same transaction and use the existing deduplication and on-commit behavior.
* Exercise the actual JSON-RPC endpoint, compare the UI's validation and outcome, test unprivileged and stale
  requests, and mock external effects. A feature is ready when its declaration, tests and matrix agree.

## Code map

| Concern | Where |
|---|---|
| Discovery and coverage | `services/operations/{framework,interface,inventory}/`, `management/commands/mcp_admin_coverage.py` |
| Named workflows | `services/operations/{adapters,files,mail,protected,site}/` |
| Endpoint and protocol | `views/endpoint.py`, `services/protocol/` (versions, JSON-RPC framing, dispatch, server instructions) |
| OAuth | `views/{authorize,consent,token,metadata}.py`, `services/oauth/` (CIMD, grants, tokens, bearer check, Origin check) |
| Tools | `services/tools/core/` (Tool, registry, runner, argument checks, approvals, results and their safe cut, admin request bridge), `services/tools/{admin,cms,content,delivery,members,sheets,jobs}/`; campaign lookup, revision and progress in `services/tools/delivery/campaign_read.py`; the news feed note in `services/tools/admin/writes/feed_note.py` |
| Sheet syncs and jobs | `services/tools/sheets/` (members, schedule, past projects, revisions, snapshots and `write_syncs.py`), `services/tools/jobs/` (kind allowlist, access, retry), `models/jobs.py` (`McpJobLink`); dry-run plans in `apps/event/services/schedule_sync_plan/` and `apps/projects/services/sheet_sync/plan.py` |
| Approvals | `models/approval.py`, `services/tools/core/approvals.py`, the gates in `services/tools/admin/writes/gates.py` and `services/tools/cms/gates.py`, member previews and the approver-only note in `services/tools/admin/bridge/members.py`, `admin/approvals.py`, `admin/approval_view.py`, `services/operations/framework/browser.py`, approvals end with their Admin's access in `services/owners/revocation.py` |
| Audit and rollback | `models/audit.py`, `services/audit/` (conflicts, `restorer.py` writing one rollback), `admin/` |
| Limits | `services/limits/`, scopes in `config/settings/base/integrations/request_limits/defaults/`; the per-call recipient limit in `services/limits/recipients.py` |
| Cleanup | `services/maintenance/`, `management/commands/mcp_server_cleanup.py` |
