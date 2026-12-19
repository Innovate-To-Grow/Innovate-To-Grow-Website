# MCP server

A remote [Model Context Protocol](https://modelcontextprotocol.io) server that lets an AI client (Claude.ai, ChatGPT,
the Codex app, Claude Code) operate **I2G Admin** on behalf of one Admin. The AI searches, reads and edits records
through the same admin forms, validation, permission checks and save logic a person uses in the browser. The server
logs each tool call and lets an Admin roll back captured database changes from the call log.

- **Backend app**: `src/apps/mcp_server/`, mounted at the site root (`/mcp`, `/mcp/oauth/…`, `/.well-known/…`).
- **Admin**: Site Settings → **MCP Connections** (tabs *Connections*, *Call log*, *Connect a client*).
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
| Write (9) | `create_record`, `update_record`, `cms_create_page`, `cms_update_page`, `cms_insert_block`, `cms_update_block`, `cms_move_blocks`, `cms_replace_blocks`, `cms_delete_block` |
| Full (3) | `delete_record`, `cms_delete_page`, `run_admin_action` |

Version 1.1 adds five tools. A full connection with delivery enabled can discover all 27.

| Minimum grant | Tool | How to use it |
|---|---|---|
| Read | `get_campaign_status` | Supply `channel` (`email` or `sms`) and `campaign_id`. Check eligible and skipped counts, SMS quiet hours or delivery progress. |
| Read | `get_registration_sheet_status` | Supply `event_id` to check the configured destination hint, state, generations and conflicts locally. |
| Full with delivery | `send_email_campaign` | Queue a saved email draft with the status result's `send_arguments`. |
| Full with delivery | `send_sms_campaign` | Queue a saved SMS draft the same way. Opt-outs and quiet hours still apply. |
| Full with delivery | `sync_registration_sheet` | Queue an immediate sync with the status result's `sync_arguments`. Only the event's configured managed table is in scope. |

## Client approval and delivery

Apply the MCP migrations and run the normal worker with `BACKGROUND_JOBS_ENABLED` enabled. The new writes refuse
to start an in-process sender. On the OAuth consent page, choose full access and enable campaign sends and
registration sheet sync. Existing connections keep that capability off until the owner reconnects.

Configure the client to ask before each outbound write (often called **Needs Approval**). The three tools set
`readOnlyHint=false`, `destructiveHint=true`, `openWorldHint=true` and `idempotentHint=false`.
[MCP annotations](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations) describe
effects. The client controls the prompt. An unattended client with an opted-in grant can execute these calls.
There is no separate reviewer, approval queue or confirmation code for these three operations.

1. Identify the draft with `get_record` or the event with `search_records`. Read its status and show the target
   and effect, including the eligible recipient count or the managed sheet destination, before requesting approval.
2. Submit the returned arguments in one write call. The opaque revision is specific to this connection and the
   saved state. At enqueue time the server checks the actual audience and draft, or the event, sheet settings
   and sync generation. If these change, read status again and request fresh approval.
3. A `queued` response means the worker has work to do. Read status again to check progress. A sync can coalesce
   changes and uses the live registrations and configured destination when the worker runs. Keep sheet settings
   stable until it finishes. Manage destinations, conflicts and structural sheet operations in Admin.

MCP and Admin use the same application database. Queue creation and Admin history share a transaction. Successful
outbound calls are audited as irreversible. Rolling back a database edit cannot recall messages or undo a sheet
update. The registration sync action is excluded from `run_admin_action` so it cannot bypass the dedicated tool.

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

- **Access level**: *Read only*; *Read and write*; or *Read, write and destructive* (delete, bulk admin actions).
  Tools above the level are hidden from the client's tool list and refused if called anyway.
- **Campaign sends and registration sheet sync** are optional and require full access.
- **Duration**: 1 hour, 8 hours, 24 hours (default), 7 days or 30 days.

**Tokens.** Authorization codes (60 seconds, single use), access tokens, refresh tokens and confirmation codes are
random 384-bit secrets; only their SHA-256 hashes are stored. Access tokens last **one hour** and never outlive the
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
helpdesk, the assistant's data and every `mcp_server` table are out of reach, as are `is_staff` / `is_superuser`.
CMS pages and blocks are edited only through the `cms_*` tools. Searches use only the admin's `search_fields` the
denylist allows. A write submits the whole admin form (current values plus the AI's changes), so form-level `clean()`
never resets fields the AI did not name; admin-form fields that are not model fields are refused unless they are known
to be harmless (design tokens, campaign recipients), so a write can never trigger, say, a ticket email.

**Revoking.** Revoke a connection in Site Settings → MCP Connections (or the client revokes it); every token it holds
stops working at once. Deleting a member deletes their connections and tokens; their call log rows stay, with the
connection and actor set to empty.

## Audit and rollback

Every `tools/call` writes an **`McpCallLog`** row (Site Settings → MCP Connections → *Call log*): connection, acting
Admin, tool, arguments (secret-looking keys masked, confirmation codes left out, large values cut), status (success,
error, denied, awaiting confirmation, rate limited), a result summary or error, client name, IP and duration. Writes
also leave the usual Django admin history (`LogEntry`) entries, as if the Admin had made them by hand.

The tool and its records run in **one transaction**: a call that fails changes nothing. Each snapshotted object gets an
**`McpChange`** row with full before/after snapshots of the object and the rows that change with it (inline children,
cascade-deleted rows, CMS blocks). A call is marked:

| Reversibility | Meaning |
|---|---|
| No changes | A read, or nothing was written |
| Reversible | Every change is snapshotted; *Roll back* restores it exactly |
| Partly reversible | An admin action may have done more than the snapshots hold, or the call also had an effect outside the database |
| Not reversible | Outbound jobs and external effects such as campaign delivery and sheet writes |

*Roll back* on a call restores the `before` snapshots and deletes what the call created, under the rolling-back
Admin's own permissions. If a record changed again since the call, or removing a created record would also delete or
unlink rows added later, the rollback lists the conflicts and asks before overwriting them. A redirect the call created
by moving a CMS page is deactivated, not deleted. A delete that cascades into sign-in or MCP credential rows never
writes them back (the call is marked partly reversible), and a call that touched event registrations is marked partly
reversible because the registration Sheet is not re-synced by a rollback.

## Two-step confirmation

Every tool that changes or removes data carries the MCP `destructiveHint` annotation (only the create-only tools do
not), so clients can ask the user first. Record deletion, CMS page deletion and bulk admin actions also require a second call. The first call returns a **preview** of what would happen
and a one-time **confirmation code** (valid ten minutes, stored hashed, bound to the connection, the tool and a hash of
the exact arguments). Only a second call with the same arguments plus that code runs the tool. A wrong, reused,
expired or mismatched code (other arguments, tool or connection) is refused. The server instructions tell the AI to
show the preview to the user and never confirm on their behalf.

## Rate limits

Request limits never key on the IP (the campus shares one address). In Site Settings → Request Limits:

- **`mcp`** covers `POST /mcp`, OAuth and discovery at P1. It allows 300 requests a minute per bearer token
  or signed-in user and 3,000 a minute in total. Anonymous requests count only toward the total.
- **`view-mcp-read`**: 120 read tool calls a minute per connection.
- **`view-mcp-write`**: 30 write or destructive tool calls a minute per connection.

A refused tool call is a tool result telling the AI how long to wait, logged with status *Rate limited*. See
[Request limits](../integrations/limits/request-limits.md).

## Cleanup

Expired authorization requests, authorization codes, access and refresh tokens and confirmation codes are deleted
hourly by the background worker ("MCP cleanup" in its maintenance list), or on demand:

```bash
cd src && python manage.py mcp_server_cleanup
```

Connections, the call log and changes are kept as the audit trail. A used refresh token is kept until it expires,
because a replay of it is how reuse is detected; tokens of a revoked or expired connection go at once.

## Code map

| Concern | Where |
|---|---|
| Endpoint and protocol | `views/endpoint.py`, `services/protocol/` (versions, JSON-RPC framing, dispatch, server instructions) |
| OAuth | `views/{authorize,consent,token,metadata}.py`, `services/oauth/` (CIMD, grants, tokens, bearer check, Origin check) |
| Tools | `services/tools/core/` (Tool, registry, runner, confirmation, results, admin request bridge), `services/tools/{admin,cms,delivery,members}/` |
| Audit and rollback | `models/audit.py`, `services/audit/`, `admin/` |
| Limits | `services/limits/`, scopes in `config/settings/base/integrations/request_limits/defaults/` |
| Cleanup | `services/maintenance/`, `management/commands/mcp_server_cleanup.py` |
