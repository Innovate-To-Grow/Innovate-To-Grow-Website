# Architecture

Technical architecture of the Innovate To Grow platform — a Django REST Framework backend with a React/TypeScript frontend, deployed on AWS ECS (backend) and AWS Amplify (frontend).

## In this section

- [System overview](system-overview.md) — What the system is and how its parts fit together, for staff and newcomers (public-safe)
- [Backend](backend.md) — Django apps, base models, settings, middleware, and auth system
- [Frontend](frontend.md) — React roots, router, features, shared modules, and styling
- [Request Flow](request-flow.md) — How requests move from browser through Vite/CDN to Django and back
- [Integrations](integrations.md) — External services: Google Sheets, AWS SES/End User Messaging/Bedrock, Microsoft Graph email, Gmail API email, S3; every send paced by the [delivery-rate limiter](../integrations/limits/delivery-rates.md)
- [Request limits](../integrations/limits/request-limits.md) — Inbound limits by scope and priority tier, Smart limit, counters and the operator runbook
- [Email monitoring](../integrations/messaging/email-monitoring.md) — Telemetry of every outgoing email and attempt, Microsoft Graph bounce processing, and the dashboard
- [Dynamic Forms](dynamic-forms.md) — Form builder, versions and answer snapshots, per-form grants, account-linked fields and the verified profile update, private file storage, exports, retention, worker requirements and the roadmap
- [Member import review](member-import-review.md) — Members → Import: staged batches, the analysis (conflicts C1–C9, risky ticks R1–R9), fingerprints and the all-or-nothing apply
- [Post-quantum migration](../operations/post-quantum-migration.md) — Hybrid ML-KEM password transport, at-rest AES-256-GCM keys, the API load-balancer TLS change, the weekly PQ TLS probe, rollback and the remaining RSA/ECC
- [Helpdesk](../integrations/messaging/helpdesk.md) — Every message to the i2g@ mailbox becomes a ticket, worked ServiceNow style (impact × urgency priority, SLA, resolution codes) as shared tickets with no owner; replies and acknowledgements only once shadow mode is switched off

## Standards ([`docs/standards/`](../standards/))

- [Repository Structure](../standards/repository-structure.md) — Top-level layout, directory conventions, and configuration files
- [Code Quality Rules](../standards/code-quality.md) — Size, complexity and nesting limits, dependency directions, check commands, exceptions

## Who this is for

Engineers who need to understand how the system is organized before making changes. Start here if you are new to the codebase.

## Key architectural decisions

| Decision | Rationale |
|----------|-----------|
| Three independent React roots | Menu and footer update without full-page navigation; auth syncs via custom events |
| UUID primary keys on all domain models | `ProjectControlModel` base class provides a UUID `id` plus `created_at` / `updated_at` only (no soft delete; deletes are hard) |
| Block-based CMS | `CMSPage` + ordered `CMSBlock` records with JSON schemas replace the older GrapesJS system |
| Service layer pattern | Business logic lives in `services/` modules, not in views or serializers |
| Enforced dependency directions | `core` imports no business app; apps plug into shared machinery (jobs, CSP) through registration hooks — see [Code Quality Rules](../standards/code-quality.md) |
| Modular Django settings | `base/` assembles shared configuration, `production/` holds production overrides, and `environments/` provides the local, test, and production entrypoints |
| Priority-aware request limits | One middleware limits every request by scope and priority tier, so overload sheds bulk and background work first and never a verification code a person asked for; finer DRF throttles stay per view, never `DEFAULT_THROTTLE_CLASSES` (it would break the test suite) — see [Request limits](../integrations/limits/request-limits.md) |
| Client-side hybrid post-quantum password encryption | Passwords are encrypted in the browser with HPKE (ML-KEM-768 + X25519), RSA-OAEP as fallback; active keys rotate daily and retired key IDs remain decryptable for a bounded two-day window — see [Post-quantum migration](../operations/post-quantum-migration.md) |
| Server-authoritative auth bootstrap | Persisted tokens identify a local session generation, while `/authn/session/` supplies the current member/profile state |
| Durable one-time challenges | Email, SMS, verification-token, and impersonation credentials use locked or conditional state transitions so concurrent reuse fails |

## Related sections

- [API Reference](../api/index.md) — Endpoint details and serializer behavior
- [Deployment Guide](../deployment/index.md) — How the architecture maps to infrastructure
- [CMS & Admin Guide](../cms-admin/index.md) — Content management workflows
