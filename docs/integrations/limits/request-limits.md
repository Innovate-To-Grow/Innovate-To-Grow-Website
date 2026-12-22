# Request limits (Smart limit and manual limit)

Every request the site answers goes through one limiter, `apps.core.middleware.RequestRateLimitMiddleware`: DRF and
plain Django views, the Django admin and webhooks. It limits by **scope** (a
group of endpoints), and every scope has a **priority tier**, so under load the site sheds bulk and background work
before anything a person is waiting for, and never the verification code a person just asked for. The policies are
edited on **Site Settings → Request Limits** (`/admin/core/request-limits/`). The finer per-view limits (DRF
throttles, the sign-in lockout, code cooldowns, the SMS daily budget) still apply underneath; their rates are
request-limit policies too ([API: Throttling](../../api/index.md#throttling)).

It mirrors the [delivery-rate limiter](delivery-rates.md) for outgoing messages: Smart limit is on by default for every
scope and takes priority over the manual limit, the controller is priority-ordered AIMD, and every change is in the
admin log.

## Priority tiers

| Tier | What | Under overload |
|------|------|----------------|
| **P0 critical** | User-initiated sign-in and verification: verification-code send and check, password sign-in, email-link exchange, ALTCHA challenge, token refresh, session check, event check-in scan, the SES webhook | Never tightened for load and may use every concurrency slot. Only its abuse limits apply |
| **P1 interactive** | What a person waits for on screen: public and member page data, form submits, registrations, admin pages | Cut last, by ×0.85 a step (floor 0.5); restored first |
| **P2 background** | Automatic or repeating requests: admin status polling, page-view telemetry, CSP reports, sitemap, embed host refresh, code requests without a valid proof | ×0.7 a step (floor 0.25) |
| **P3 heavy** | Full-list catalog reads, AI search and assistant, admin exports / imports / syncs / campaign sends, unmatched-path (404) scanner traffic | Cut first, ×0.5 a step (floor 0.1); restored last |

A tier is a per-scope, admin-editable field. **Priority is not an exemption from abuse protection**: a P0 code request
keeps its destination cooldown, hourly cap, SMS daily budget, challenge attempt cap and sign-in lockout, and a caller
who collects repeated 429s is blocked with a growing cooldown ([Abuse escalation](#abuse-escalation)).

**User-initiated only.** An anonymous verification-code request is P0 only when its body carries a valid
send-verification (ALTCHA) proof, checked without spending it (`apps/authn/services/send_verification/proofs/priority.py`); a
signed-in person is P0 anyway. Anything else is counted in the shared P2 scope `auth-code-unproven` and shed like
background traffic. A promoted code goes out on the transactional lane of the delivery-rate limiter, so it is never
queued behind a campaign ([Delivery rates: lanes](delivery-rates.md#budgets-the-transactional-reserve-and-lanes)).

## Scopes and routes

A request's scope is decided in `process_view`, after URL resolution (`apps/core/services/request_limits/classification/scopes.py`):

1. **Exempt**: a CORS preflight (`OPTIONS` with `Access-Control-Request-Method`; a bare `OPTIONS` runs the view and
   is limited as a read), a view with `rate_limit_exempt = "reason"`, an app's `register_exemption(...)` or
   `REQUEST_RATE_LIMITS["exempt"]`. Exempt today: `/livez/`, `/readyz/`, `/health/` (answered by `HealthCheckMiddleware` before the limiter runs), `/layout/theme.css`, `/robots.txt`, one-click
   unsubscribe (RFC 8058, a legal opt-out), the current-projects redirect and the development-only static views.
2. The **route table** `REQUEST_RATE_LIMITS["routes"]` (Django-admin and third-party routes; it wins, so a deployment
   override can move any route).
3. The view's own **`rate_limit_scope`** (a scope, or `{"GET": "scope", "*": "scope"}`).
4. An app's **`register_scope(...)`** from `AppConfig.ready()`.
5. Otherwise a **fallback**: `staff-admin` under `/admin/`, else `public-read` /
   `member-read` for GET and HEAD and `public-write` / `member-write` for the rest. Paths no route matches are
   limited after their 404 in `not-found` (P3).

So no route is ever unlimited by accident. `apps.core.tests.request_limits.test_coverage` walks the whole URLconf and
fails when a site view names no scope or exemption, or when a table key matches no route. A new view sets
`rate_limit_scope` (or `rate_limit_exempt` with its reason).

Scope seeds, tiers and identities: `src/config/settings/base/integrations/request_limits/defaults/scopes.py` (route scopes, P0 in `critical_scopes.py`)
and `view_scopes.py` (the 24 per-view limits, `view-…`, each with a `parent` route scope whose Smart factor it
follows).

**MCP server.** `POST /mcp`, OAuth and discovery name the P1 route scope `mcp`, but only requests that carry a
live MCP access token (or come from a signed-in person, such as an Admin on the consent page) stay in it: 300 a
minute per token or person, 3,000 in all. The `destination` resolver uses the SHA-256 of the live token, and
`mcp_server` registers a priority check with `unproven="mcp-public"`, so every other MCP request (discovery, the
OAuth endpoints, a missing, expired, revoked or made-up token) is counted in the P1 scope `mcp-public` instead: 120
a minute per IP, 1,200 in all. Anonymous traffic therefore can never use up the cap the live connections count in,
and a made-up token never gets a bucket of its own. `mcp` has no per-IP flood ceiling (connector clients share
egress addresses).
One POST can carry any tool, so the route scope cannot tell reads from writes: before each `tools/call` the runner
also checks the connection against `view-mcp-read` (read tools, 120 a minute) or `view-mcp-write` (write and
destructive tools, 30 a minute), both under the `mcp` parent. `view-mcp-rows` (1,050 an hour, also under `mcp`) caps
how many records the read tools hand one Admin over all of their connections: a read that returns records is refused
once the last hour's records are used up (the read that crosses the cap still returns, and `get_record` /
`get_member`, one record each, still run), so a grant cannot page the member directory out. A refused tool call is a
tool result the AI reads ("try again in N seconds") and an `McpCallLog` row with status *Rate limited*, not an HTTP
429. Unlike the other view scopes, these three are not cache counters: they are counted from the `McpCallLog` rows
(sliding windows, exact across every process and server, no per-process share). See
[MCP server](../../operations/mcp-server.md).

## Who a request counts against

Each scope's `identity` picks the bucket key (`apps/core/services/request_limits/classification/identity.py`):

| Identity | Key |
|----------|-----|
| `member` | The verified member (the JWT's signature, expiry, type, audience and issuer checked offline with SimpleJWT, no query; a forged claim is never read) or the signed-in admin user. Anonymous callers count toward the aggregate cap and the per-source flood ceiling |
| `session` | The signed-in admin user |
| `destination` | A key an app registers with `register_identity_resolver` (`mcp` uses the live MCP token's hash), else the member; anonymous callers count toward the aggregate cap and any configured source ceiling |
| `ip` | The signed-in person if any, else the client IP (`apps.core.utils.client_ip`, `NUM_PROXIES`) |
| `global` | No per-caller bucket, only the aggregate cap (required) and the per-source flood ceiling |
| `view` | A per-view limit: the view keeps its own key (member, visitor token, challenge, …) |

**Sign-in and code flows are never keyed on the client IP** (most users share one campus address). The IP is used
only for anonymous callers of scopes where a single source flooding is the risk: public reads (3,000/min per IP, a
ceiling far above any honest browser, with 12,000/min site-wide), public writes, tokenized links, the legacy viewer,
public background requests, telemetry, full-list catalog reads, AI, 404s and the SES webhook. See
[Environments](../../deployment/environments.md#what-still-keys-on-the-client-ip).

**Per-source flood ceiling.** A caller without a verified identity (anonymous) in a scope
not keyed on the IP has no key of its own, or one it picks (a destination). Where configured, `source_cap`
also counts it per client IP. One source adds at most that many requests per period to the aggregate cap, so a
single client can no longer fill a P0 cap such as sign-in's 1,200/min and refuse every user. The ceilings sit far
above a campus's honest traffic (sign-in 240/min, code send 120, code check 360, challenge 600, token refresh 1,200,
admin pages 600; about a fifth of the aggregate cap), and Smart scales them like the aggregate cap. A
signed-in person never counts against it. The check-in, polling and bulk admin scopes have one too, so an anonymous
flood of them is bounded although they have no aggregate cap.

## Smart limit or manual limit

Each policy has a **Smart limit** switch (on by default; "Adjusts the limit automatically to actual conditions (load,
error rate, abuse)", the delivery-rate wording) and a **manual limit**, kept while Smart is on and used again when it
is turned off. The precedence (`rules/limits.py`):

```
baseline B = the scope's REQUEST_RATE_LIMITS "requests", capped by the per-caller ceiling
Smart on : factor f = 1 for P0 and fixed scopes, else clamp(Smart factor, Smart floor, 1)
           per caller = max(1, ⌊B × f⌋), everyone together = max(1, ⌊global cap × f⌋)   # manual not read
           per source (no verified identity) = max(1, ⌊source cap × f⌋)
Smart off: per caller = min(manual, ceiling), everyone together = global cap, per source = source cap
Per-process counters: each limit ÷ live processes, rounded up (never 0)
```

The deployment's counts are rates per its `period_seconds`: a row whose period differs (an older seed, an admin
edit) gets the same rate per its own period.

The **per-caller ceiling** and the **aggregate cap** are deployer maximums from `REQUEST_RATE_LIMITS`: staff can lower
them on the policy, never raise them; a deployment that lowers one applies to existing rows at once. A **fixed** scope
(token refresh, session check, check-in desk and status, the SES webhook) is never tightened by Smart.

### How Smart limit reacts

Each web process measures its own signals in 15-second windows (`controller` in `runtime.py`): p95 response time,
the 5xx share (both once a window has 20 requests, over P0–P2 scopes only, without `legacy-proxy`: AI, exports and
full lists are slow by nature and the archive's errors are not this site's load), the mean share of its concurrency
slots in use, and requests refused for lack of a slot. A **503 is not counted as a server error**: the app answers it
on purpose (an endpoint that is not configured, such as the SES webhook without a topic; a code the delivery rate
holds back; a provider that is down), and uvicorn's own overload 503 never reaches Django, so it says nothing about
this site's load. Every other 5xx (an unhandled exception, a failing upstream) counts. The first request to finish
after a window ends assesses it
(`apps/core/services/request_limits/runtime/smart.py`; no background worker):

- **Overload** (any of: slots ≥ 75 % in use, a slot refusal, 5xx ≥ 5 %, p95 ≥ 1,500 ms): every sheddable scope of
  the **lowest tier that still has room** and had traffic in the window is multiplied by that tier's decrease factor.
  P3 is cut to its floor before P2 is touched, then P1. P0 and fixed scopes are never cut.
- **Healthy** (slots < 40 %, 5xx < 1 %, p95 < 800 ms): the **highest** tier still below full is restored by its
  recovery step, P1 first, then P2, then P3, but not a scope cut in the last 30 seconds.
- Otherwise **steady**: nothing changes.

Factors are stored per scope in `RequestRateLimitState` (with the decision and its signal values), written
compare-and-set so two processes never overwrite each other, and every process re-reads them at most every 10
seconds. A scope's factor changes at most once per `min_change_seconds` (15) site-wide, so more processes never cut
or restore faster. Turning Smart off for a scope resets its factor to 1, so turning it on again starts at full speed.

### Reserved slots (admission control)

A process serves at most `UVICORN_LIMIT_CONCURRENCY` (default 20) requests at once (uvicorn's own 503 gate,
`UVICORN_CONNECTION_LIMIT`, sits at 4× that, since it also counts idle keep-alive connections and would refuse P0
first otherwise). A request is admitted only while
the slots in use are below its tier's share: P1 90 %, P2 70 %, P3 50 %, and two slots are always left to P0. A lower
tier over its share gets a 429 with `Retry-After: 2` while P0 still gets through.

### Abuse escalation

A strike is a refusal of the caller's own making: going over its own limit or its source's flood ceiling at the
scope's full size (going over only a Smart cut is not its fault), or a 429 the view's own limit answered (a code
cooldown, an hourly cap, the SMS budget, the sign-in lockout) for a caller with its own key (a person or a
destination), never for a shared IP. Refusals for the aggregate cap, for want of a slot and during a block are no
strikes. Ten strikes in five minutes block the caller (or the source) for that scope for 30 seconds, doubling with
every block within an hour, up to 15 minutes; a block always ends, however much the caller keeps sending, because
its refusals during the block are not counted. "Everyone together" is never blocked.

**Proof replay.** A code request is promoted to P0 by a valid anti-abuse proof; one solved proof promotes at most
`abuse.proof_promotions` (3) requests within `abuse.proof_memory_seconds` (600), and replays after that are counted
as unproven (P2) traffic. The proof check remembers each payload's verdict for 30 s per process, so a replayed body
does not cost a settings query and a key derivation each time.

## Counters

| Mode | When | How |
|------|------|-----|
| **Shared** | The default cache is Redis (`REDIS_URL` set) | One atomic counter per bucket and window for every process: each limit holds site-wide |
| **Per process** | No shared cache (production today) | Each process counts in its own in-process `throttle` cache and allows `limit ÷ live processes`. Each process keeps a `RequestLimitProcess` heartbeat row, refreshed at most every 30 s on the request path (one UPDATE and one COUNT per interval, never per request); a row not refreshed for 90 s stops counting and is deleted after a day. A database error keeps the last count |

`store.mode` (`auto`, `shared`, `local`) can force one. Windows are fixed (two cache calls a request, no lock); a
caller can send up to twice a limit across a window boundary, which is accepted for a flood guard. Every counter call
fails open: a cache error lets the request through and is logged. Keys are hashed, so no IP or token appears in a
cache key. Recent 429s are counted per scope and minute in the same store (kept 15 minutes).

## The 429 answer

`{"detail": "Too many requests. Please try again in N seconds.", "code": "rate_limited", "retry_after": N}` with
`Retry-After: N` and `Cache-Control: no-store`, exposed to the cross-origin SPA (`CORS_EXPOSE_HEADERS`). The SPA and the
admin pollers wait it out ([API: Throttling](../../api/index.md#throttling)).

## Settings

`REQUEST_RATE_LIMITS` (`src/config/settings/base/integrations/request_limits/`) has `scopes`, `routes`, `exempt`,
`tiers`, `controller`, `admission`, `abuse`, `store` and `fallback`; each value is commented where it is defined. A
deployment changes any of them with the `REQUEST_RATE_LIMITS_OVERRIDES` JSON, deep-merged strictly (an unknown key is
an error; `routes` and `exempt` may gain entries, and `null` removes one):

```
REQUEST_RATE_LIMITS_OVERRIDES='{"scopes": {"public-read": {"global_cap": 20000}}}'
```

The result is validated at import, so a bad override raises `ImproperlyConfigured` before the site serves a request.
What an override changes on a running site: a scope's `requests` (the Smart baseline), its ceilings (`identity_ceiling`,
`global_cap`), routes, exemptions and every runtime section apply at once. The other scope keys (tier, manual limit,
Smart switch, floor, fixed, enabled) only **seed** a policy row that does not exist yet; an existing row is changed
in the admin. `REQUEST_RATE_LIMITS_ENABLED` turns the whole limiter off. See
[Environments](../../deployment/environments.md#request-limits).

## Runbook

### Reading Site Settings → Request Limits

Every Admin views and edits it; anyone else is sent to the admin sign-in. The page refreshes
its status every 15 seconds.

- **Now** (summary): one line per tier (*protected*, *full baseline*, *Smart is shedding it* with how many scopes are
  below baseline and the lowest factor, or *recovering*); this process's last assessment (`overload: 92% of request
  slots in use → shed P3`); its request slots, the share each tier may fill and the P0-only ones in use; and the
  counter mode with the live process count. The assessment and slots are those of the process that answered the page.
- **Each scope card**: `Now: 3,000 / minute per caller · everyone together 12,000 / minute · Smart ×1.00`; with
  per-process counters the per-process share; why the factor is what it is (`Smart ×0.50 of the baseline: cut at
  14:02 because of p95 response time 1900 ms`, or *Fixed*, or *Smart limit is off*); and the 429s of the last
  15 minutes, split into *by this limiter* and *by the view's own limits*. Per-view limits sit under their tier in
  **Finer per-view limits**.
- Every saved change is an admin log entry (`auth-code-send: priority P0->P1; manual 10->20`), linked from the page.

### Legitimate users get 429

1. Find the scope with recent 429s. *By the view's own limits* means a finer limit (a code cooldown, the sign-in
   lockout, a per-member throttle) refused them: that is usually intended; check the per-view card.
2. *By this limiter* with a factor below 1 and an *overload* reason: Smart is shedding because the site is
   overloaded. It restores the tier by itself once the signals are healthy; fix the load (scale out, find the slow
   endpoint) rather than the limit.
3. A full factor (×1.00) and still refused: the baseline is too low for real traffic. Short term, turn **Smart limit**
   off on that card and set a higher **manual limit** (applies within 10 seconds on every process). It cannot exceed
   the per-caller ceiling; raising that, or the baseline Smart scales, takes a `REQUEST_RATE_LIMITS_OVERRIDES` deploy.
   Turn Smart back on afterwards.

### A flood or abuse

- Lower the scope's manual limit with Smart off, or lower its **aggregate cap** under *Advanced* (allowed: caps are
  lowered, never raised). Moving a scope to P3 makes Smart shed it first and limits its slots to half.
- A repeat offender is already blocked by abuse escalation (up to 15 minutes per scope). Per-IP floods from
  off campus belong at the edge ([WAF rate limits](../../operations/waf-rate-limits.md)).

### Switching a scope off

- **One scope**: clear **Enabled** under *Advanced* on its card. A route scope is then not limited at all (its finer
  per-view limits still apply); a per-view limit is removed.
- **One route, by deploy**: `REQUEST_RATE_LIMITS_OVERRIDES='{"exempt": {"<namespace:route-name>": "reason"}}'`.
- **Everything**: `REQUEST_RATE_LIMITS_ENABLED=false` in the backend environment and redeploy. The middleware then
  lets every request through and the per-view throttles use their seeds, as before this feature; the sign-in lockout,
  send-verification quotas and the SMS daily budget are unaffected.

The limiter never takes the site down with it: an error inside it is logged (`request_limits.admit_failed`,
`request_limits.finish_failed`, `request_limits.store_unavailable`, `request_limits.policy_unavailable`,
`request_limits.heartbeat_failed`) and the request goes through. Smart decisions are logged as
`request_limits.smart <action> <tier> {scope: factor}`.

## Code map

| Concern | Where |
|---------|-------|
| Settings | `src/config/settings/base/integrations/request_limits/` (`scopes.py`, `view_scopes.py`, `routes.py`, `runtime.py`, `validation.py`) |
| Models | `RequestRateLimitPolicy` (`apps/core/models/base/site_controls/request_limits.py`), `RequestRateLimitState`, `RequestLimitProcess` (`apps/core/models/records/request_limit_state.py`); migrations `core.0039`, `core.0040` |
| Middleware | `apps/core/middleware/request_limits.py` (after CORS, health checks and sessions, before CSRF so CSRF failures are counted too; the `core` system checks refuse another order) |
| Pure rules | `apps/core/services/request_limits/rules/` (`limits.py` precedence and slot shares, `controller.py`) |
| Runtime | `apps/core/services/request_limits/` (`limiter.py`, `scopes.py`, `identity.py`, `priority.py`, `view_limits.py`), `runtime/` (`store.py`, `heartbeat.py`, `registry.py`, `signals.py`, `smart.py`, `abuse.py`, `refusals.py`) |
| App hooks | `register_scope`, `register_exemption`, `register_identity_resolver`, `register_priority_check` (optionally `unproven=` a scope of its own) from `AppConfig.ready()` (authn registers the code-send proof check, mcp_server the live-token check) |
| Admin | `apps/core/admin/request_limits/` (`views.py`, `forms.py`, `cards.py`); templates `admin/core/request_limits/request_limits.html`, `request_limit_card.html`; `admin/js/poll-backoff.js` |
| Clients | `pages/src/lib/api/rateLimit.ts` (SPA) |

The policy, state and heartbeat rows are on the safe-ORM denylist, so the AI assistant cannot read or change them.
