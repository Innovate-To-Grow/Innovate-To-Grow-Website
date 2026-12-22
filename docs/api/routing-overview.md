# Routing Overview

URL organization for the Django backend, defined in `src/config/routing/urls.py` with delegation to app-level routers.

## Root URL patterns

| Path | Handler | Description |
|------|---------|-------------|
| `/` | `root_index` | Static landing response |
| `/robots.txt` | `robots_txt` | Search engine directives: the public reads the SPA renders pages from are allowed, everything else is disallowed |
| `/admin/login/` | `AdminLoginView` | Custom admin login (overrides default) |
| `/admin/` | Django admin | Unfold-themed admin interface |
| `/livez/` | `HealthCheckMiddleware` | Liveness probe without DB access (intercepted before URL routing) |
| `/readyz/` | `HealthCheckMiddleware` | Readiness probe with DB access (intercepted before URL routing) |
| `/health/` | `HealthCheckMiddleware` | Frontend-compatible health and maintenance status |
| `/maintenance/bypass/` | `MaintenanceBypassView` | Maintenance mode bypass with password |
| `/layout/` | `LayoutAPIView` | Combined menu + footer data for frontend |
| `/authn/` | `apps.authn.urls` | Authentication and member endpoints |
| `/cms/` | `apps.cms.cms_urls` | CMS page endpoints |
| `/news/` | `apps.cms.news_urls` | News article endpoints |
| `/analytics/` | `apps.cms.analytics_urls` | Page view tracking |
| `/event/` | `apps.event.urls` | Event registration and management |
| `/projects/` | `apps.projects.urls` | Past project archives and the all-projects list |
| `/assistant/` | `apps.system_intelligence.urls` | Public assistant (tool-free, read-only chat) |
| `/mail/` | `apps.mail.urls` | Login links, subscription links, and SES delivery events |
| `/mcp`, `/mcp/oauth/*`, `/.well-known/oauth-*` | `apps.mcp_server.urls` | Remote MCP server for AI clients and its OAuth 2.1 authorization server (no trailing slashes) |
| `/ckeditor5/` | CKEditor 5 | Rich text editor file uploads |

## Route groups by domain

### Authentication (`/authn/`)

30+ endpoints. See [Auth & Mail](auth-and-mail.md) for details.

Key groups:
- Registration and login (`/authn/register/`, `/authn/login/`)
- Email auth challenges (`/authn/email-auth/request-code/`, `/authn/email-auth/verify-code/`)
- Passwordless phone auth (`/authn/phone-auth/request-code/`, `/authn/phone-auth/verify-code/`)
- Password management (`/authn/password-reset/`, `/authn/change-password/`)
- Authoritative session bootstrap (`/authn/session/`)
- Profile (`/authn/profile/`)
- Contact emails and phones (`/authn/contact-emails/`, `/authn/contact-phones/`)
- Token refresh (`/authn/refresh/`)
- Admin impersonation login (`/authn/impersonate-login/`)
- Admin invitation form (`/authn/invite/{token}/`)

### Content (`/cms/`, `/news/`, `/analytics/`, `/layout/`)

See [CMS & News](cms-and-news.md) for details.

- `/cms/pages/{route}/` — Dynamic page content by route path
- `/cms/live-preview/{page_id}/` — Admin live preview
- `/news/` — Article list (paginated)
- `/news/{id}/` — Article detail
- `/analytics/pageview/` — Track page views
- `/layout/` — Menu and footer data

### Events (`/event/`)

11 endpoints. See [Events](events.md) for details.

- Registration options and creation
- Ticket management and auto-login
- Schedule data
- Check-in scanning
- Phone verification

### Projects (`/projects/`)

9 endpoints, plus the `/projects/current/` redirect. See [Projects](projects.md) for details.

- Past project listing (paginated and full)
- Every project (`/projects/all/`): the active schedule's current-semester projects, then the archive
- Project detail (an archive project, or a current-semester `CurrentProject` by its id)
- Sharing
- AI search (`/projects/past-ai-search/`, members only)

### Public assistant (`/assistant/`)

- `/assistant/config/` — Display configuration, plus a signed `visitor_token` while the assistant is enabled
- `/assistant/chat/` — Chat; limits are keyed on the visitor token or member, never on the client IP

See [Assistant and AI search limits](../integrations/limits/assistant-limits.md).

### Mail (`/mail/`)

- `/mail/login-link/` — Token-based auto-login from campaign and ticket emails (legacy alias: `/mail/magic-login/`)
- `/mail/unsubscribe/{token}/` — Newsletter unsubscribe page and RFC 8058 one-click target: `GET` only asks for confirmation, `POST` unsubscribes every address of the member (link valid 365 days, idempotent)
- `/mail/resubscribe/{token}/` — `POST`-only undo of that unsubscribe (1 hour); see [Auth & Mail](auth-and-mail.md#one-click-unsubscribe-and-resubscribe)
- `/mail/ses/events/` — Signed SES delivery-event webhook

### MCP server (`/mcp`, `/mcp/oauth/`, `/.well-known/`)

The remote MCP endpoint AI clients (Claude.ai, ChatGPT, Codex, Claude Code) connect to, and the OAuth 2.1 authorization server that grants them access as one Admin. Mounted at the site root without trailing slashes: clients compare these URLs as exact strings, and RFC 8414 / RFC 9728 fix the `.well-known` paths. Use the backend host (`https://api.i2g.ucmerced.edu/mcp`): on the frontend host `/.well-known/` reaches the SPA. See [MCP server](../operations/mcp-server.md).

- `POST /mcp` — Streamable HTTP, stateless, one JSON-RPC message per POST, JSON responses; `GET`/`DELETE` answer 405. Bearer access token required; without one the 401 `WWW-Authenticate` names the protected-resource metadata. Request-limit scope `mcp` (per live token; requests without one are counted per IP in `mcp-public`), plus `view-mcp-read` / `view-mcp-write` per connection for each tool call and `view-mcp-rows` per Admin for the records the read tools return (all three counted from the call log)
- `/.well-known/oauth-protected-resource/mcp` (and `/.well-known/oauth-protected-resource`) — RFC 9728 protected-resource metadata
- `/.well-known/oauth-authorization-server` — RFC 8414 authorization-server metadata
- `/mcp/oauth/authorize` — validates the client (Client ID Metadata Document on an allowed host), then sends the Admin to sign in and to `/mcp/oauth/consent/{uuid}`, where they pick the access level and how long the grant lasts
- `/mcp/oauth/token` — authorization-code (PKCE S256) and refresh-token grants; `/mcp/oauth/revoke` — RFC 7009 revocation

## Frontend route mapping

The frontend router (`pages/src/app/router/router.tsx`) maps browser URLs to React components. Most frontend routes call one or more API endpoints:

| Frontend route | Primary API call |
|---------------|-----------------|
| `/` | `/layout/` + CMS page fetch (homepage route from SiteSettings) |
| `/login` | `/authn/login/`, `/authn/public-key/` |
| `/register` | `/authn/register/`, `/authn/public-key/` |
| `/news` | `/news/` |
| `/news/:id` | `/news/{id}/` |
| `/past-projects` | `/projects/archive/`, `/projects/{id}/` |
| `/past-projects/:shareId` | `/projects/past-shares/{id}/`, except right after All Projects' save, which hands the new curation over in the navigation state; for its owner's Add More Projects, `/projects/all/` |
| `/all-projects` | `/projects/all/`, `/projects/{id}/` |
| `/projects/:id` | `/projects/{id}/` |
| `/event-registration` | `/event/registration-events/`, `/event/registration-options/`, `/event/registrations/` |
| `/schedule` | `/event/schedule/` |
| `/account` | `/authn/profile/`, `/authn/contact-emails/`, `/authn/contact-phones/`, `/event/registration-events/`, `/event/my-tickets/` |
| `*` (catch-all) | `/cms/pages/{path}/` |

When a persisted auth session exists, frontend startup also calls `/authn/session/` before treating cached profile fields as current.

## Extension points

When adding a new API endpoint:

1. Create views and serializers in the appropriate app
2. Add URL patterns in the app's `urls.py`
3. If it's a new top-level path, register it in `src/config/routing/urls.py`
4. Apply appropriate permission classes and throttles per-view
5. Update the frontend feature API module if the frontend will consume it

## Related pages

- [Architecture: Backend](../architecture/backend.md) — App structure
- [Architecture: Request Flow](../architecture/request-flow.md) — Request lifecycle
- [Auth & Mail](auth-and-mail.md) — Auth endpoint details
