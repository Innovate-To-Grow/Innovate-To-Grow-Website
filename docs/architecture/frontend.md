# Frontend Architecture

The frontend is a React 19 application written in TypeScript, built with Vite, and located under `pages/`. It runs as a single-page application with four independently mounted React roots.

## React roots

The HTML shell (`pages/index.html`) defines four mount points:

| Root | Mount point | Content | Has router? |
|------|-------------|---------|-------------|
| Main app | `#root` | Full SPA with page routing | Yes (`createBrowserRouter`) |
| Menu | `#menu-root` | `MainMenu` component only | No |
| Footer | `#footer-root` | `Footer` component only | No |
| Assistant | `#chatbot-root` | Public floating assistant widget | No |

**Why separate roots?** The menu, footer, and assistant render independently of page navigation. This avoids re-rendering the page shell on every route change and allows the menu to update its auth state without a full page reload.

### Bootstrap sequence (`pages/src/main.tsx`)

Each root is created with `createRoot()` and wrapped in the appropriate providers:

```
#root:        HealthCheckProvider → AuthProvider → LayoutProvider → RouterProvider
#menu-root:   AuthProvider → LayoutProvider → MainMenu
#footer-root: LayoutProvider → Footer
#chatbot-root: LayoutProvider → AssistantWidget
```

### Cross-root auth sync

The main and menu roots share authentication state through two mechanisms:

1. **Custom event** `i2g-auth-state-change` — dispatched after a local auth-session change so separate roots in the same window resynchronize.
2. **Storage event** — changes to the `i2g_auth_session` localStorage record trigger the browser's native `storage` event in other tabs.

Any change to auth flow must ensure both mechanisms fire correctly.

### Persisted session and startup bootstrap

Authentication is stored as one versioned localStorage record named `i2g_auth_session`. Version 1 contains:

- `generation` — a unique identifier for this login/session incarnation
- `access` and `refresh` — the JWT pair
- `user` — the last serialized user snapshot
- `requires_profile_completion` — the last known routing flag

`storage.ts` validates this record before use and performs a one-time migration from the former split-key format. New code must read and write the versioned record through the storage helpers rather than introduce another token or user key.

The persisted user fields are a startup hint, not authoritative account state. Each `AuthProvider` begins in an initializing state, calls `bootstrapAuthSession()`, and does not render its children until bootstrap finishes. Bootstrap sends authenticated `GET /authn/session/`; the backend response supplies the authoritative current user and profile-completion state.

Every request, refresh, bootstrap, logout, and session update is guarded by the session `generation` (and, where needed, the exact refresh/access token). A slow response from an old login cannot overwrite or clear a newer login from the same tab or another tab. Refreshes are deduplicated per generation, retry a failed authenticated request at most once, and discard the result if the active generation changed while the refresh was in flight.

## Router

Defined in `pages/src/app/router/router.tsx`. All page components are lazy-loaded with `React.lazy()`. The app routes a CMS embed may render (`EMBED_APP_ROUTES`, `app/router/embedAppRoutes.ts`) are passed to the CMS feature as a prop, so `features/cms` never imports the router.

### Route groups

| Pattern | Component | Notes |
|---------|-----------|-------|
| `/` | `HomepageResolver` | Loads `/cms/homepage/`, which resolves the published page selected in Site Settings or the published root page |
| `/login`, `/register`, `/account`, etc. | Auth pages | Under `features/auth/components/pages/` |
| `/news`, `/news/:id` | News list and detail | |
| `/current-projects`, `/past-projects`, `/all-projects`, `/projects/:id` | Project pages | `/all-projects` is the Past Projects builder over every project (`/projects/all/`); both pages share the curation draft, My Curations and the `/past-projects/:shareId` pages |
| `/event-registration`, `/membership/events`, `/schedule` | Event pages | Both registration paths use the same App Pages entry. The schedule uses the selected event's name and description when available. |
| `/events/:eventSlug` | `EventArchivePage` | Loads the published term and its class schedule from `/cms/event-archives/:eventSlug/` and the corresponding projects from the archive catalog. |
| `/login-link` (legacy aliases `/magic-login`, `/ticket-login`) | Auto-login from email links | |
| `/unsubscribe-login` | Retired: `<Navigate to="/account" replace/>` | Old unsubscribe emails. Drops the token (query and fragment) and calls no API; newsletter unsubscribe links point at the backend page `/mail/unsubscribe/{token}/` |
| `/subscribe` | Newsletter subscription | Signs in through the email or phone code flows (`source=subscribe`), then edits the per-address `subscribe` flags; there is no subscribe endpoint |
| `*` (catch-all) | `CMSPageComponent` | Loads page content from CMS by route |

Legacy URLs (e.g., `/profile`) redirect to their current equivalents (e.g., `/account`).

**Emailed login links.** A `/login-link` that cannot be used (expired, already used, invalid, missing, or the server could not be reached) is not an error. The page shows an informational notice and an inline email-code sign-in: the email address, then the 6-digit code via `VerifyEmailPageContent` with `flow="login"`, whose code field takes focus when the step opens. It stays on `/login-link` because `/login` and `/verify-email` redirect an already signed-in browser to `/account`.

The fallback uses the existing-accounts `login` code flow (`requestLoginCode` and `verifyLoginCode`), not the unified email-auth flow. That flow issues a code only to an existing, active member and answers every other address with the same generic message, so the page always moves on to the code step and reveals nothing about the address. The unified flow would create a pending account for a mistyped address and sign the visitor in as that new member.

The code step opens with the server's own acknowledgement of the request (for the login flow, the same generic sentence for every address) as an info message (`role="status"`), and a hint under the code field: "Didn't get a code? Check the address above or go back to correct it." The page never words the acknowledgement itself, so it cannot say more than the server does; a response without a usable message shows the hint alone. Resending replaces the message with the new response, and Back returns to the email step, which starts the next request afresh. The host hands both to `VerifyEmailPageContent` through the optional `initialMessage` (which seeds the step's message) and `hint` (which is forwarded to `VerifyEmailView`) props; without them `/verify-email` renders exactly as before. The code field is described by the message and the hint (`aria-describedby`), because it holds focus when they appear and a live region inserted with its text is not reliably announced.

The code sign-in replaces the stored session. It lands on the link's own `redirect_to` when the backend supplies a safe one (otherwise `/account`). A token kept in the sessionStorage handoff for a retryable failure (5xx, network, or a 429 from an edge proxy or WAF, since no backend IP throttle answers this endpoint any more) is dropped once the code step opens and again after the code signs the visitor in, so a later bare `/login-link` in the same tab cannot replay it and swap the account. Retry and Back keep using the token held in memory.

Two cases do not get the fallback straight away. An already-used link in a browser that holds a session continues to `/account`, but only after `bootstrapAuthSession()` confirms the session is not dead; a dead one is cleared and the visitor gets the code sign-in, aimed at the link's destination. A browser that cannot store the new session shows a plain error, since a code sign-in could not store one either.

## Key providers

### HealthCheckProvider

`src/app/MaintenanceMode/HealthCheckProvider.tsx`

- Checks `/health/` on startup (5-second timeout)
- Polls every 10 seconds when the backend is unhealthy
- Renders a `MaintenanceMode` overlay when the backend is down
- Reloads the page when transitioning from unhealthy to healthy
- Supports maintenance bypass with a password

### AuthProvider

`src/features/auth/components/AuthContext/index.tsx`

- Manages user state, authentication status, and profile completion requirement
- Gates its children during the asynchronous authoritative session bootstrap
- Provides 20+ auth action methods (login, register, email flows, password management, etc.)
- Listens for `i2g-auth-state-change` and `storage` events

### LayoutProvider

`src/features/layout/components/LayoutProvider/LayoutProvider.tsx`

- The four roots share any in-flight request for [`/layout/`](../api/cms-and-news.md#get-layout). The response includes public site settings, app page copy, the selected menu, header links and footer.
- Each provider reads `itg-layout-v4` from `sessionStorage` at startup and refreshes the data when it mounts. A failed refresh preserves any cached content.
- `useAppPage` reads the [interactive page](../cms-admin/content-management.md#interactive-pages) entry for a fixed route. `RouteDocumentTitle` uses the same entry for the browser tab and search description. Individual articles and projects supply their own titles.

## Feature modules

Each feature under `pages/src/features/` is a vertical slice (`api/`, `components/`, optional `hooks/`, `types.ts`, public `index.ts` barrel) and exposes API functions for its domain:

| Feature | Module | Key exports |
|---------|--------|-------------|
| `assistant` | `api/`, `utils/` | `fetchAssistantConfig()`, `sendAssistantMessage()`, visitor-token storage |
| `auth` | `api/` | Token storage, refresh flow, login/register/email/password flows, contacts, profile, sessions |
| `cms` | `api/` | `fetchCMSPage()`, `fetchCMSHomepage()`, `fetchEventArchive()` |
| `events` | `api/` | Registration, tickets, schedules, phone verification |
| `layout` | `api/` | `fetchLayoutData()` with session caching |
| `news` | `api/` | `fetchNews()`, `fetchLatestNews()`, `fetchNewsDetail()` |
| `projects` | `api/` | Current/past projects, detail, sharing |

(`trackPageView()` is not a feature — it lives in `lib/api/analytics.ts`, with the `usePageTracking` hook in `hooks/`.)

### Visitor identities (assistant and page views)

Campus users share one public IP, so the backend tells browsers apart by two values the frontend keeps in `localStorage`. Neither is a credential, and both fall back to an in-memory copy when storage is unavailable.

| Value | Key | Source | Sent as |
|-------|-----|--------|---------|
| Assistant visitor token | `itg-assistant-visitor` | Signed by the backend: taken from `GET /assistant/config/` when none is held, and replaced by any `visitor_token` a chat response (including a `429`) hands back | `visitor_token` in the `POST /assistant/chat/` body |
| Page-view visitor id | `i2g_visitor_id` | A random UUID generated in the browser | `visitor_id` in the `POST /analytics/pageview/` body |

`sendAssistantMessage()` re-sends a message once when a `429` handed back a replacement token (the request was judged in the bucket shared by token-less callers). Any other `429` shows "The assistant has reached its usage limit for now. Please try again later.", which may be the site-wide budget, so it does not blame the visitor. Both fields are optional on the wire: an older backend ignores them and a newer backend accepts requests without them, so frontend and backend can deploy in either order. Limits are described in [Assistant and AI search limits](../integrations/limits/assistant-limits.md).

## Shared modules

Layer rules (what may import what, and how features expose a public interface) are in [Code Quality Rules](../standards/code-quality.md#frontend-layers). Page-only hooks and sections live beside their route (for example `routes/events/EventRegistrationPage/registration/` and `routes/subscription/SubscribePage/subscription/`). Pure formatting helpers shared across features live in `lib/format/` (`eventDates.ts`, `phoneInput.ts`), and form error collection lives in `lib/api/errorMessages.ts`.

Large components keep rendering in the component and move state into a hook beside it, one hook per
concern. For example:

- **Projects builder** (`features/projects/components/`). `PastProjectsBuilder` composes
  `curation/builder/draft/useCurationDraft` (the localStorage draft), `search/state/useSearchTables` (the table stack and AI
  search) and `curation/builder/selection/useSaveSelectedRows`. Each `SearchTableCard` composes `search/state/useSearchTableRows`,
  `search/state/useSearchTableSelection` and `search/state/useSearchTableSave`. `useProjectGridTable` builds on
  `grid/state/useRowKeySet` and `grid/state/useGridPagination`. The rich-text editor's DOM work is in
  `richText/dom/richTextEditorDom.ts` and `richText/dom/editorSelection.ts`. Which list the builder searches (its
  rows, server search, AI search scope and wording) comes from `ProjectCatalogContext`
  (`features/projects/catalog/`): Past Projects by default, All Projects under `ALL_PROJECTS_CATALOG`'s provider.
  Both pages render `components/views/pages/CatalogBuilderView`.
- **Event registration** (`routes/events/EventRegistrationPage/registration/`). `events/useRegistrationEvents` (which
  event and step) loads options through `useEventOptionsLoader`, boots through `useRegistrationBoot` and switches
  events through `useEventChoice`. The phone and secondary-email hooks
  share `verification/contactChallenge.ts`: a challenge's state, and `runLatestRequest`, which lets only the newest
  send or verify apply its result.
- **Shared list edits** (`routes/projects/PastProjectsPage/useSharedListMutations.ts`). Edits are queued and
  rebased onto the latest version, and a stale-snapshot conflict reloads the list. The pure parts
  (`editPatch`, `runnableBaseline`) sit above the hook, and the queue's bookkeeping is
  `useMutationQueueState`.

### API client (`lib/api/api-client.ts`)

- Plain Axios instance with `/api` base URL for public requests.
- Does not attach credentials or refresh tokens.
- Code that can carry a member session uses the auth-specific client in `features/auth/api/session/client.ts`.

The auth-specific client tags each request with the session generation and access token it used. On a 401 it performs one generation-guarded refresh through `/authn/refresh/`, retries once with the fresh access token, and clears only the rejected generation if recovery fails. Session-bearing event and project requests use this client; public fallbacks remain explicit.

**429 Too Many Requests (`lib/api/rateLimit.ts`).** Both clients answer a 429 the same way. An idempotent read
(GET/HEAD/OPTIONS) waits as long as the server asks — the `Retry-After` header (readable cross-origin because
`CORS_EXPOSE_HEADERS` lists it), else the body's `retry_after`, else 1 s — plus jitter (a fifth of the wait, 0.25–2 s),
and is sent once more. A wait over `RATE_LIMIT_MAX_WAIT_MS` (10 s) is not waited out. A 429 that is finally passed on
carries a visitor-facing `error.message` ("The site is busy right now. Please try again in N seconds."); the server's
body is untouched. Writes are never resent, `skipAuth` requests pass their 429 straight through, and a request can opt
out with `{rateLimitRetry: false}`. A 429 on `/authn/refresh/` is resent once the same way (the server refused it before
the token was used) and otherwise stays a transient refresh failure: it never clears the session or tells the other
React roots the member signed out. The CMS page fetch keeps its own one retry for 408/5xx but, for a 429, waits the full
`Retry-After` (up to the same limit) and never retries one the shared client already retried. The catalog's whole-list
load (`features/projects/api/archive.ts`) requests its pages together; a page that fails transiently (408, 429, 5xx,
no answer) is asked for once more, alone, after the others answered, instead of failing the whole list.

The admin pages that poll (check-in console and summary, campaign and SMS send status, Delivery Rates, Request Limits,
the CMS live-preview sync) share `src/apps/core/static/admin/js/poll-backoff.js`: after a 429 they skip polls until the
server's wait has passed, doubling the wait for each refusal in a row (capped), and the check-in scanner shows
"Busy — retry" for a refused scan instead of "Unable to check in".

**Opting out with `skipAuth`.** Endpoints that authenticate by a one-time credential in the request body (the emailed login link and impersonation tokens, and the emailed-code exchanges: email-auth-link, unified email-auth and login code verification) pass `{skipAuth: true}` as the axios request config. Such a request sends no `Authorization` header, is never tagged with a session, and a failure never refreshes, retries, or clears the stored session. Without it, an expired or deleted-member bearer left over from an earlier account is rejected before the backend reads the token, the emailed link is reported as invalid, and the failed refresh can destroy the stored session. Use it only for such credential exchanges, and only where the backend view ignores JWT authentication; every call that acts as the signed-in member keeps the default behaviour. The credential-less anonymous sends (the send-verification challenge and status lookups, and the code requests) are not `skipAuth`: they may carry a stale bearer, and they stay safe only because their backend views set `authentication_classes = []`.

### Auth helpers (`features/auth/api/`)

| Module | Responsibility |
|--------|---------------|
| `storage.ts` | Validate, migrate, read, update, and generation-guard the versioned `i2g_auth_session` record |
| `client.ts` | Authenticated Axios instance with deduplicated, generation-guarded refresh and one retry |
| `flows.ts` | Login, register, email auth, password reset/change, account deletion, auto-login flows |
| `contacts.ts` | Contact email and phone CRUD + verification |
| `profile.ts` | Profile read/update, image upload |
| `session.ts` | Authoritative `/authn/session/` bootstrap, guarded logout, and auto-login helpers (login responses are shape-checked before they are stored) |
| `loginLinkFailure.ts` | Pure classifier for a failed login-link exchange (used, expired, invalid, retryable, session not saved) and its safe `redirect_to` |
| `errors.ts` | `SessionNotSavedError` (storage refused the session) and `MalformedLoginResponseError` (a 2xx body that is not a login) |

### Sign-in refusals (`features/auth/components/context/shared.ts`)

`getAuthErrorMessage()` turns a failed auth request into the text a form shows: a safe `detail` string first, then the other safe strings in the body, then a generic client-error or server-error line. A body that is not JSON (plain text or an HTML page from an edge proxy or WAF) is never read as text: it gets the same status-based line. Nothing in it depends on the visitor's network. The one code it reads is `login_locked`: the password sign-in answers HTTP 429 with it once that account has too many recent failed attempts (the block follows the account, not the IP address, so it does not affect other people on the same campus network). The form shows the server's `detail`, which already suggests signing in with an email code, and falls back to the same sentence when the body carries no usable `detail`. The "Sign in with a verification code" switch stays directly under the Sign In button. A 429 with any other code (a destination cooldown or an SMS throttle) keeps the generic mapping.

### Crypto (`lib/security/crypto.ts`)

- Fetches RSA public key from `/authn/public-key/` (cached 5 minutes)
- Encrypts passwords with Web Crypto API (RSA-OAEP) before sending to backend
- Returns base64-encoded ciphertext + `key_id`

## Styling

The frontend uses plain CSS with a design token system.

### Token system (`src/styles/base/tokens.css`)

CSS custom properties define the design vocabulary:
- **Colors**: `--itg-color-primary` (#0f2d52), accent-gold, error, success, etc.
- **Typography**: 12 font sizes from hero (2.5rem) to label (0.8125rem)
- **Layout**: `--itg-page-max-width` (1200px), `--itg-section-gap` (2rem)
- **Shadows, borders, spacing**: Consistent tokens throughout

### CSS organization

- `src/components/` — Shared presentational components (SafeHtml, SheetsDataTable)
- `src/styles/` — every global stylesheet: `tokens.css` (fallback design tokens), `shared.css` (auth legal notice and phone-consent rules), `layers.css` and the `contract/` tree (both below)
- `src/index.css` — Imports shared styles, sets up body and app-layout
- `src/styles/contract/` — the content contract: the design system (`global/`), CMS block styles (`cms-blocks/`), the page classes editors store in content HTML (`cms-pages.css`, `page-home.css`, `legacy-content.css`) and `contract-classes.json`. `index.css` imports `contract/index.css` first, so these rules come before every other stylesheet; `css-contract.test.ts` keeps a rule for every listed class ([CSS contract](../cms-admin/css-contract.md))
- Component-scoped `.css` files alongside each component. The shell (`features/layout/components/{Container,MainMenu,Footer}`, `app/MaintenanceMode`, `app/ErrorBoundary`) lands in the entry bundle; route CSS (`routes/*`, `features/auth/components/styles/base/auth.css`) loads with its lazy route chunk. A file that every renderer of a class imports is the rule: a lazy route's CSS is not there when a visitor lands on another route first.
- One stylesheet owns each selector (`src/__tests__/core/css/css-ownership.test.ts`): chunk CSS loads in navigation order, so a selector defined in two files would get whichever loaded last. Files that one stylesheet `@import`s count as that stylesheet.
- Cascade layers (`src/styles/base/layers.css`, imported first by `main.tsx`): `itg.defaults` < `itg.tokens` < `itg.base` < `itg.components` < `itg.overrides` < `itg.page`. Every bundled stylesheet wraps its rules in `@layer itg.components` (fallback tokens and last-resort defaults in `itg.defaults`); `src/__tests__/core/css/layers.test.ts` fails on an unlayered rule, which would beat the Site Settings custom CSS. Styles injected at runtime go through `inComponentsLayer()` from `@/lib/css`. The block-preview rules inline in `index.html` stay unlayered on purpose.
- The backend serves the Site Settings design tokens (`itg.tokens`) and custom CSS (`itg.overrides`) from `/api/layout/theme.css`, linked before the bundle; it opens with the same layer statement, so the order holds whichever sheet loads first ([Theme](../cms-admin/theme-and-custom-css.md)).
- `features/projects/components/styles/cascade/projects.css` is an ordered list of `@import`s of the projects pages' feature-owned sheets (`grid/styles/`, `search/styles/`, `curation/merged/styles/`, `richText/editor/`, `curation/builder/dialog/`, ...). The order is the cascade order and `projectsResponsive.css` must stay last, so add rules to the file that owns them rather than reordering the list.

## Testing

- **Framework**: Vitest + @testing-library/react
- **Config**: `pages/vitest.config.ts` — jsdom environment, 30-second timeout
- **Test files**: `pages/src/__tests__/` — router smoke tests, lazy route resolution, barrel export integrity, CSS import validation

## Related pages

- [Backend](backend.md) — The API this frontend consumes
- [Request Flow](request-flow.md) — End-to-end data path
- [API: Auth & Mail](../api/auth-and-mail.md) — Auth endpoint details
- [Deployment: Frontend](../deployment/frontend.md) — Amplify build and deployment
