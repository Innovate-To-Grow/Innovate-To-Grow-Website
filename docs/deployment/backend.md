# Backend Deployment

The backend runs as one AWS ECS Fargate task with a Web container and a durable
background-worker sidecar. Only the Web container is registered with the
Application Load Balancer.

## Docker image

**Dockerfile:** `src/Dockerfile`

- Base image: `python:3.14-slim-trixie` (separate builder and production stages)
- System dependencies: `libpq-dev` (PostgreSQL client library)
- Python dependencies: installed from `src/requirements.txt`
- Exposed port: 8000
- Entry command: Uvicorn

```
uvicorn config.deploy.asgi:application --host 0.0.0.0 --port 8000 --workers 2 --limit-concurrency 80
```

### Build

```bash
cd src
docker build -t itg-backend .
```

The CI pipeline builds and validates the Docker image on every push.

## ECS task definition

**Template:** `aws/ecs/backend-task-definition.json`

| Setting | Value |
|---------|-------|
| Task family | `itg-backend` |
| Network mode | `awsvpc` (Fargate) |
| CPU | 1024 (1 vCPU) |
| Memory | 2048 MB |
| Web | `itg-backend`: 768 CPU units, 1024 MB reservation, port 8000 |
| Worker | `itg-background-worker`: 256 CPU units, 512 MB reservation, no port |
| Log driver | `awslogs` → CloudWatch `/ecs/itg-backend` (`ecs` and `worker` stream prefixes) |

Both containers use the same digest-pinned image, environment, Secrets Manager or
SSM references, task role, database, and cache configuration. Without
`REDIS_URL` (production today) each container has its own file cache; see
[Environments: production cache](environments.md#production-cache-today). The
worker explicitly replaces the image entrypoint with:

```text
python manage.py run_background_worker --settings=config.settings.environments.production
```

It therefore does not run startup migrations, create the default administrator,
collect static files, or start Uvicorn. Its ECS `HEALTHY` dependency on
`itg-backend` delays the worker until the liveness check passes. Migrations
run as a standalone deployment task before the service is updated. The worker is essential: an
unexpected worker exit replaces the whole task instead of leaving a healthy
Web process with an unconsumed queue. SIGTERM receives the Fargate maximum
120-second stop window. Besides jobs, the worker runs the hourly database
maintenance (retired RSA keys, public-assistant budgets, send-verification rows,
expired sessions, login failure windows, expired JWT refresh tokens, finished
background jobs) listed in
[Send verification: scheduled cleanup](../operations/send-verification.md#scheduled-cleanup).

The task was increased from 0.5 vCPU/1 GiB to 1 vCPU/2 GiB so the second Django
runtime cannot starve Web requests or trigger avoidable out-of-memory restarts.
The tradeoff is the higher Fargate task price. ECS service scaling creates one
worker per Web task; row-level queue claiming makes that concurrency safe, but
operators should include worker/database load when raising the Web maximum.

## ECS service scaling

The production ECS service is `itg-backend-service` in cluster `itg-backend-cluster`.

| Setting | Value |
|---------|-------|
| Desired count | 1 |
| Auto Scaling minimum | 1 |
| Auto Scaling maximum | 10 |

This scaling target is currently managed in AWS Application Auto Scaling rather than a repo-tracked IaC template.

### Container health check

```
python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/livez/')"
```

- Interval: 30 seconds
- Timeout: 5 seconds
- Retries: 3
- Start period: 60 seconds
- Uses `/livez/` so database connection saturation does not trigger ECS task churn.

### Environment injection

The deploy workflow (`deploy-backend.yml`) loads settings and secret ARN references from `itg/backend/deploy-config` in AWS Secrets Manager, then renders the task definition with a Python script. All environment variables listed in [Environments](environments.md) are injected at deploy time. It stamps both Web and worker with `AMPLIFY_CONFIG_REVISION=<github.run_id>.<github.run_attempt>`, giving every deployment attempt a shared, monotonically comparable Amplify configuration generation.

## Deployment flow

Triggered by the `deploy-backend.yml` GitHub Actions workflow:

1. **Build**: CI builds, tests, and scans the image from `src/Dockerfile` (`Backend Docker Build and Scan`)
2. **Publish**: CI pushes it to AWS ECR as `itg-backend:<sha>` (`Backend Image Publish`); the deploy workflow pulls that tag by digest and never rebuilds
3. **Task definition**: Template rendered with environment variables and secret ARNs; the same values are copied to the worker
4. **Validation**: Deployment fails if the worker can run the Web entrypoint, exposes a port, loses shared configuration, or exceeds the task resource envelope
5. **Deploy**: ECS task definition updated via `aws-actions/amazon-ecs-deploy-task-definition@v2`
6. **Smoke tests**: Automated checks after deploy:
   - Readiness endpoint responds at `/readyz/`
   - CORS headers present
   - JSON response validates

### Trigger conditions

- Called by `Deploy Production` after successful CI completion on `main`, or by its manual run on `main`
- [CI/CD: Pausing and resuming deployments](ci-cd.md#pausing-and-resuming-deployments) describes
  the two switches that must agree

## Uvicorn configuration

| Setting | Value | Rationale |
|---------|-------|-----------|
| Workers | 2 by default (`WEB_CONCURRENCY`) | Keep PostgreSQL connection pressure below the `db.t4g.micro` ceiling |
| Request slots | 20 by default (`UVICORN_LIMIT_CONCURRENCY`) | Requests one process serves at once: the request limiter's admission control shares them between priority tiers (P0 keeps reserved slots) and answers a lower tier over its share with a 429, before the app exhausts DB connections |
| Connection cap | 4 × the request slots by default (`UVICORN_CONNECTION_LIMIT`, uvicorn `--limit-concurrency`) | Uvicorn counts idle keep-alive connections toward its cap and answers 503 to every tier alike, so it sits well above the request slots and only bounds connections |
| Graceful shutdown | 120s | Accommodate long-running operations (sheet sync, email campaigns) |
| Bind | `0.0.0.0:8000` | Listen on all interfaces (required for Fargate networking) |

## Client IP and proxy trust

Sign-in, verification-code and challenge flows are deliberately **not** limited per client IP (see
[Environments: what still keys on the client IP](environments.md#what-still-keys-on-the-client-ip)). The limiters that
remain (`PhoneAuthCodeRequestThrottle`, the SMS-request fallback; `SesEventThrottle`; the CSP-report limiter) and the
app's own `client_ip()` helper still need the *real* client address, and a wrong one silently gives every caller a
fresh bucket. Production traffic is
`browser → ALB → ECS task (uvicorn)`. Uvicorn is started without `--forwarded-allow-ips`, so it trusts only
`127.0.0.1` and never rewrites the peer address: Django sees `REMOTE_ADDR` = the ALB's private VPC address and the
raw `X-Forwarded-For` header. The ALB **appends** the address it received the connection from, so every entry to
the left of the last one is client-supplied and forgeable.

`NUM_PROXIES` says how many trailing `X-Forwarded-For` entries belong to our own proxies; the Nth entry from the
right is the client.

| | |
|---|---|
| Env var | `NUM_PROXIES` (integer ≥ 1, default `1`; startup fails on anything else). Not a secret. |
| Where it is applied | `settings.NUM_PROXIES` (used by `apps.core.utils.client_ip`) **and** `REST_FRAMEWORK["NUM_PROXIES"]` (used by DRF's throttle `get_ident()`, which ignores the top-level setting). Both are set once in `config/settings/environments/production.py`. |
| Deployment | `aws/ecs/backend-task-definition.json` carries `__NUM_PROXIES__`; `deploy-backend.yml` renders it from the `NUM_PROXIES` AWS deployment setting (default `1`) and `scripts/deploy/validate_backend_task_definition.py` rejects a rendered value that is not a positive integer. |
| Local / CI | Unset (no proxy): DRF falls back to the full header / `REMOTE_ADDR`. |

ALB requirements (both are the AWS defaults; do not change them): `routing.http.xff_header_processing.mode = append`
(with `preserve` the last entry would be client-controlled) and `routing.http.xff_client_port.enabled = false`
(otherwise entries become `ip:port` and each connection would get a fresh throttle bucket).

**Extra hops.** Setting the value too low is safe but coarse (throttles key
on the outermost trusted proxy's address); too high trusts a client-controlled
entry and re-opens the bypass. Production's frontend calls
`https://api.i2g.ucmerced.edu` directly, which is one hop. If routing API traffic
through Amplify/CloudFront, only raise `NUM_PROXIES` to `2` after confirming from
a real request that CloudFront appended the viewer address to
`X-Forwarded-For`. The archive service is a Flask app without DRF throttling and
is not affected.

## Health endpoints

`HealthCheckMiddleware` intercepts these paths before URL routing:

| Path | Purpose | Database check |
|------|---------|----------------|
| `/livez/` | Docker/ECS/ALB liveness probe | No |
| `/readyz/` | Deploy smoke test and monitoring readiness probe | Yes |
| `/health/` | Frontend-compatible health and maintenance payload | Yes |

`/readyz/` and `/health/` return HTTP 503 when database connectivity fails. `/health/` keeps the existing JSON fields used by the frontend:

```json
{"status": "ok", "database": "ok", "maintenance": false, "maintenance_message": ""}
```

## Production settings

`config.settings.environments.production` applies security hardening:

- `DEBUG = False`
- `SECURE_HSTS_SECONDS` enabled
- `SECURE_SSL_REDIRECT = True` (via proxy header)
- `SESSION_COOKIE_SECURE = True`
- `CSRF_COOKIE_SECURE = True`
- `SECURE_SERVER_HEADER = None` (strip server identification)
- Plain-text console logging (`LEVEL time module pid tid message`) to CloudWatch Logs

## Database

PostgreSQL with SSL required. Connection parameters are injected via environment variables. Persistent Django connections default to off in production (`DB_CONN_MAX_AGE=0`) to keep the `db.t4g.micro` connection count below its ceiling.

The background worker (`run_background_worker`) has no request cycle, so it applies these settings itself: at the start of every cycle, and after a step fails, it closes a connection that is broken or older than `DB_CONN_MAX_AGE` (as Django does around each web request), and the next query reconnects. A database failover, reboot or maintenance upgrade therefore costs the worker at most one failed cycle; it no longer stops delivering jobs until the task is restarted.

## Static and media files

Served from S3 via `django-storages`:

| Path | Source |
|------|--------|
| `/static/` | Collected static files (admin CSS, CKEditor assets) |
| `/media/` | User uploads (CMS assets, profile images) |

### Removed admin chat: export files

The admin chat and its exports were removed. Migration `system_intelligence.0012_remove_admin_chat` deletes every
file under `system_intelligence_exports/` in the private export storage and the default (media) storage, deletes the
queued `system_intelligence.delete_export` jobs, and then drops the chat, action-request and export tables. A
storage error is logged and skipped. Keep `AWS_PRIVATE_EXPORT_BUCKET_NAME` and the `aws/ecs/private-exports.yaml`
stack until that migration has run in production; after it, check the bucket is empty, then retire both.

### Dynamic forms rollout

1. Update the `aws/ecs/private-exports.yaml` stack (same parameters). Its task-role policy now also grants
   `${ExportBucket.Arn}/dynamic_forms/*`, where the `dynamic_form_files` storage alias keeps uploads and exports.
   The application deploy does not apply it; until the stack is updated, form uploads and exports fail.
2. Apply the migrations (`dynamic_forms 0001`, `authn 0028`, `cms 0037`) as usual.
3. Keep the background worker running: exports are the `dynamic_forms.export_responses` job and the retention
   cleanup is a worker maintenance task. One large export occupies the single worker and its local temporary disk
   while it runs.
4. Details, limits and the residual authority of Admins and operators: [Dynamic Forms architecture](../architecture/dynamic-forms.md).

### System Intelligence AI providers

**Upgrade impact** — A blank AI Provider stops model calls, even if the site has active AWS credentials and a saved model ID. Migration `0013_explicit_bedrock_provider` leaves existing selections unchanged. Wait for the backend rollout to finish before adding a Bedrock provider.

Public chat, project AI search and inbox scam review share the active **System Intelligence → Assistant Settings → AI Model** selection. Choose a provider approved to receive visitor questions, project data and mail content. Without a usable provider, chat and AI search report unavailable and scam detection continues with rules alone.

#### Amazon Bedrock

1. Confirm that Site Settings has an active AWS credential configuration with Bedrock access.
2. In **System Intelligence → AI Providers**, add a provider, choose **Amazon Bedrock**, enable it and save. Bedrock needs no separate API key.
3. In the active **Assistant Settings** configuration, select this provider and enter or confirm the Bedrock model or inference profile ID. Save the configuration. The public chatbot also requires **Public Assistant Enabled**.
4. To verify access, **Test Bedrock API** on the AWS credential page sends one billable request.

#### API-key providers

1. Deploy `aws/cicd/identity-stack.json` so `itg/backend/system-intelligence/llm-api-key` (`SystemIntelligenceLlmApiKeySecret`), its `ecsTaskRole` grant and its resource policy exist. Until then, installing a key fails with a credential-store error and nothing is stored.
2. Confirm the ECS tasks have outbound HTTPS to the provider hosts (for example `api.deepseek.com`, `api.moonshot.ai`, `api.openai.com`, `api.anthropic.com`); working Bedrock calls do not prove it.
3. In **System Intelligence → AI Providers**, add the provider, run **Install API key**, run **Test connection**, then enable it. In the active **Assistant Settings** configuration, select it and enter its model name.

`src/Dockerfile` collects the static files into the image at build time (`/app/static`), and `deploy-backend.yml` copies them out of the release image and syncs them to S3 (`--size-only`) before the rollout. `src/docker/runtime/entrypoint.sh` also runs `collectstatic` at every Web container start, because its fallback checks `staticfiles/`, which the image never contains; under the production settings that pass writes to the bucket's `static/` prefix, and if it fails it logs `collectstatic failed (non-fatal)` and the container still starts.

## Related pages

- [Frontend Deployment](frontend.md) — Amplify deployment
- [CI/CD](ci-cd.md) — Build and deploy pipelines
- [Environments](environments.md) — Environment variable reference
- [Architecture: Backend](../architecture/backend.md) — App and middleware structure
