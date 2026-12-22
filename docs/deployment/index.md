# Deployment Guide

How to run, build, and deploy the Innovate To Grow platform across local, CI, and production environments.

## In this section

- [Local Development](local-development.md) — Setting up and running the project locally
- [Environments](environments.md) — Configuration differences across dev, CI, and production
- [Backend Deployment](backend.md) — Docker, ECS Fargate, and Uvicorn
- [Frontend Deployment](frontend.md) — Vite build and AWS Amplify
- [CI/CD](ci-cd.md) — GitHub Actions pipelines
- [Production Deployment Approval](production.md) — One protected approval gate for all production targets

## Operations ([`docs/operations/`](../operations/))

Runbooks, security controls and operator tools:

- [Code scanning](../operations/code-scanning.md) — How CodeQL, Semgrep and Trivy alerts are fixed or dismissed, and the triage of the backlog
- [Send verification](../operations/send-verification.md) — Self-hosted ALTCHA + destination quotas for email/SMS codes
- [Legacy read-only viewer](../operations/legacy-view.md) — Private CloudFront gateway to the retired Flask site, launched from Admin
- [WAF rate limits](../operations/waf-rate-limits.md) — Campus-aware AWS WAF rules for the unauthenticated auth endpoints
- [Operations runbook (skeleton)](../operations/ops-runbook.md) — Owners, expiry calendar, deploy and rollback, incident playbooks; values live in the private ops doc
- [MCP server](../operations/mcp-server.md) — Claude, ChatGPT and Codex operate I2G Admin at `/mcp` as the approving Admin (OAuth 2.1, audited, rollback)

## Related integrations

- [Assistant and AI search limits](../integrations/limits/assistant-limits.md) — Per-visitor/member and global token budgets, sizing and alarm
- [Email monitoring](../integrations/messaging/email-monitoring.md) — Email telemetry, Graph bounce processing in the background worker, the dashboard and its settings
- [AWS SMS](../integrations/messaging/aws-sms.md) — SMS opt-out sync in the background worker (IAM `sms-voice:DescribeOptedOutNumbers`), quiet hours, links in SMS (off until the number's registration allows them), ticket texts

## Who this is for

Engineers setting up a local development environment, deploying changes, or debugging environment-specific issues.

## Infrastructure overview

| Component | Local | CI | Production |
|-----------|-------|-----|------------|
| Backend | Django dev server (port 8000) | Docker build + PostgreSQL service | ECS Fargate (Uvicorn, port 8000) |
| Frontend | Vite dev server (port 5173) | npm build validation | AWS Amplify (S3 + CDN) |
| Database | SQLite | PostgreSQL 16 (GH Actions service) | PostgreSQL + SSL |
| Cache | LocMemCache | LocMemCache | Redis if `REDIS_URL` is set, else per-container file cache (production today); plus the in-process `throttle` alias everywhere |
| File storage | Local filesystem | Local filesystem | S3 via django-storages |
| Email | Console (stdout) | Console (stdout) | AWS SES / SMTP / [Microsoft Graph](../integrations/messaging/microsoft-graph-email.md) / [Gmail API](../integrations/messaging/gmail-api-email.md), paced per channel ([Delivery rates](../integrations/limits/delivery-rates.md)) |
| Load balancer | None | None | ALB with health probes |

## Quick start

```bash
# Backend
cd src
cp .env.example .env          # Edit with your values
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser  # Prompts for email
python manage.py runserver

# Frontend (separate terminal)
cd pages
npm ci
npm run dev
```

Open `http://localhost:5173` — the Vite dev server proxies API calls to Django.

## Related sections

- [Architecture](../architecture/index.md) — System design and app structure
- [Google Sheets: Operations](../integrations/google-sheets/operations.md) — Integration setup
- [CMS & Admin: Operations](../cms-admin/operations.md) — Admin operational guidance
