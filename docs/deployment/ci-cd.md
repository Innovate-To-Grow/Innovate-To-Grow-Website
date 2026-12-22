# CI/CD

GitHub Actions pipelines for linting, testing, building, and deploying.

Every job runs on a GitHub-hosted runner: `ubuntu-24.04`, or `ubuntu-latest` for jobs that do
not depend on the Ubuntu release. The repository has no self-hosted runners
(`scripts/ci/tests/workflow/test_ci_workflow_invariants.py` fails if a workflow asks for one).

## Workflow files

| File | Purpose | Trigger |
|------|---------|---------|
| `.github/workflows/ci.yml` | Full lint, test, build, and security pipeline; reports the required `CI Result` check | Every pull request, merge-queue groups, and pushes to `main` that touch a CI path |
| `.github/workflows/lint.yml` | Python style, Bandit, and code-structure checks | Reusable workflow, called by `ci.yml` |
| `.github/workflows/codeql.yml` | CodeQL for Python and JavaScript/TypeScript | Pull requests to `main`, push to `main`, weekly |
| `.github/workflows/dependency-audit.yml` | `npm audit` and `pip-audit` against the live advisory databases | Weekly, manual |
| `.github/workflows/deploy-production.yml` | Unified production approval and deployment orchestration | CI success on `main`, or manual on `main`; see [Pausing and resuming deployments](#pausing-and-resuming-deployments) |
| `.github/workflows/deploy-backend.yml` | Backend deployment to ECS | Reusable workflow call |
| `.github/workflows/deploy-frontend.yml` | Frontend deployment to Amplify | Reusable workflow call |
| `.github/workflows/deploy-archive.yml` | Archive deployment to ECS | Reusable workflow call |

## CI pipeline (`ci.yml`)

### Triggers and scoping

- **`pull_request`** has no path filter, so every pull request reports `CI Result`.
  The `changes` job (`scripts/ci/workflow/plan_changed_areas.py`) runs the full suite when
  the diff touches any path in `on.push.paths` or anything else under `.github/`
  (the planner errs toward running). Otherwise it skips every gated job and only
  the ungated checks run: Preflight, `Secrets Scan`, `Frontend npm Audit`, and
  `Python Dependency Audit and SBOM`, so a docs-only pull request finishes in a
  few minutes.
  The two audits compare the lockfiles with live advisory databases, so a newly
  published advisory can still turn such a run red.
- **`merge_group`** is the merge queue's group commit, the tree that lands on
  `main`. It is planned from the group's diff exactly like a pull request.
- **`push`** to `main` runs only when a CI path changed, and then always
  runs the full suite.

### What runs

| Area | Checks |
|------|--------|
| Preflight | actionlint, YAML/TOML/JSON validity, tool-version pins (`scripts/ci/tool_versions/`), CI script unit tests (`scripts/ci/tests/`), legacy viewer infrastructure, Dependabot labels |
| Python style (`lint.yml`) | Ruff lint and format of `src/`, `archive/page/` and `scripts/` (pinned in `src/requirements/local.txt`), code structure (`scripts/ci/python_quality/`), app import boundaries (`scripts/ci/python_dependencies/`), Bandit with `.bandit-baseline.json` |
| Backend | Migration drift and apply checks on PostgreSQL 16; production settings import and `manage.py check --deploy`; Django tests per app on PostgreSQL with `config.settings.environments.unit` and the per-app line **and** branch floors in `scripts/ci/coverage/backend_coverage_floors.json` (each set about one point under the measured value, so a drop fails; raise them when coverage rises); the shared `safe_orm` package at 100% line and branch coverage, gated in the core matrix job ("Django Test and Coverage (core)") over every test tagged `safe_orm`; Docker build with hadolint, a runtime smoke test, and Trivy (fixable CRITICAL/HIGH) |
| Frontend | ESLint and `check:structure`, TypeScript (app and Vite config via `npm run build`; the Playwright specs, their API mocks and `playwright.config.ts` via `tsconfig.e2e.json`), Vitest with the coverage thresholds in `pages/vitest.config.ts`, production build, bundle size, built CSS/HTML checks, the required Chromium smoke test, SBOM and license allowlist |
| End-to-end | All 10 Playwright projects, see below |
| Security | gitleaks on the commit range, Semgrep, `npm audit`, `pip-audit` |
| Archive | `archive/page` pytest; Docker build with hadolint, a runtime smoke test (`/healthz` and an event page), and Trivy with the archive deploy's settings (fixable CRITICAL/HIGH) |

Backend jobs run Python 3.14, the minor of the production image
(`BACKEND_PYTHON_VERSION`); lint and audit jobs run Python 3.11
(`PYTHON_VERSION`). Every job that sets up Node uses 22.22.2 (`NODE_VERSION`).

The frontend audit runs through `scripts/ci/dependencies/audit_npm.py`. A
temporary exception there must name one advisory, cover only transitive
dev-only packages, pin the reviewed lockfile version and newest published
stable release, and expire. Any other moderate-or-higher finding still fails
immediately; a new package release or changed dependency path also fails so
the exception cannot silently outlive its justification.

CI and the scheduled Python audit both run `scripts/ci/dependencies/audit_python.py`.
They report every finding and fail on an incomplete scan. Through 2027-01-15,
only [GHSA-rr9w-vmjp-9cg9](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9)
on Pillow 13.0.0 can pass with a warning, provided the scanner lists no fix and
the backend still has no ImageMath references. The SBOM remains unfiltered.
Once Pillow 13.1.0 is available, raise the minimum in `src/requirements/base.txt`
and remove the exception. Update Ruff in `src/requirements/local.txt`,
`lint.yml` and `.pre-commit-config.yaml` together. TypeScript major upgrades
also need a compatible `typescript-eslint` release.

Semgrep fails the job on error-severity findings and on a Semgrep failure.
Warnings and notes do not block; push runs upload every finding to the
repository's Security tab, as does the backend image's Trivy scan (the archive
image's scan reports in its job log only). Suppress a reviewed
false positive in place with `# nosemgrep: <rule id>` on the line where the
finding starts.

### End-to-end (Playwright)

- Runs all 10 projects declared in `pages/playwright.config.ts` (3 desktop
  engines + 7 mobile/tablet devices), each as its own matrix leg
- Gates `CI Result` through the `E2E Required Result` aggregator, so a failing
  device leg blocks the merge
- Retries a failed test up to twice within its leg (`retries` in
  `pages/playwright.config.ts`, CI only). A pass on retry is reported as flaky
  in the merged report and does not fail the leg; a test that fails all three
  attempts does. `E2E Report` lists every test that passed only on retry as a
  warning annotation and in a "Flaky" summary column, so retries cannot hide a
  flaky test. The required Chromium smoke runs with `--retries=0` on purpose.
- `forbidOnly` is on in CI: a committed `test.only` fails the leg instead of
  silently running one spec (Vitest already refuses `.only` when `CI` is set)
- Specs build their API mocks from typed factories in `pages/e2e/helpers/`
  (for example `scheduleSection`/`scheduleTrack`/`scheduleSlot`), and the spec
  type-check fails when a mock drifts from the API types in `pages/src`
- The device job warns if its blob report or server logs fail to upload.
  This can leave the optional merged `E2E Report` incomplete. Each device's
  Playwright step still gates the merge, even when its report is missing.
- The backend runs the test settings with `REQUEST_RATE_LIMITS_ENABLED: "false"`
  stated in the job: one browser on one IP drives every spec, so the request
  limiter stays off (as in the backend container smoke, which sets
  `-e REQUEST_RATE_LIMITS_ENABLED=false`). `scripts/ci/tests/workflow/test_ci_workflow_invariants.py`
  fails if either loses it or any workflow switches the limiter on; the limiter's
  own tests turn it on in-process ([Request limits](../integrations/limits/request-limits.md))
- The Playwright container image, the npm package (pinned exactly in
  `pages/package.json`), and the e2e venv cache label move together;
  `validate_tool_versions.py` fails preflight if they drift

### Concurrency

Superseded pull request runs are cancelled. Pushes to `main` are never
cancelled once running, but GitHub keeps at most one *pending* run per group:
when a third push arrives while one run is in progress and one is waiting, the
waiting run is cancelled. Only the newest `main` commit is then guaranteed a
complete push run; with the merge queue, every merged tree has already passed
its `merge_group` run.

## PR / main parity

**A pull request runs the same job set as the push to main that follows it.**
`scripts/ci/workflow/plan_changed_areas.py` returns the full suite for any pull request
or merge group touching a path listed in `on.push.paths`, and the Django and
E2E matrices are static: all nine app suites and all 10 Playwright projects on
every event. `MatrixParityTests` in `scripts/ci/tests/workflow/test_ci_workflow_invariants.py`
keeps those lists equal to `src/apps/*`, `scripts/ci/coverage/backend_coverage_floors.json`,
and `pages/playwright.config.ts`. A green pull request check therefore implies a
green main run for the same tree.

Only these jobs are push-only, because they publish from `main` and need write
credentials:

| Job | Pre-merge proxy |
|-----|-----------------|
| `Backend Image Publish` (pushes `itg-backend:<sha>` to ECR; runs only while deployments are switched on, see below) | `Backend Docker Build and Scan` builds the same `context: src` on every pull request |
| `Upload Semgrep SARIF` (sends findings to the Security tab) | `Semgrep SAST` scans the same tree on every pull request and fails on error-severity findings |

CI used to scope pull request jobs by diff. PR #433 was backend-only, so the
whole E2E matrix was skipped on the PR and ran for the first time after the
merge, where the `iphone14` and `ipad` legs failed (run 32107167026). That run
still reported `CI Result` green and triggered `Deploy Production`, because
`e2e` was `continue-on-error: true` and the old `e2e-informational-result` was
not in `ci-result`'s needs.

Closing that hole took both halves: pull requests now run the same matrix,
**and** a failing leg fails `CI Result` through `E2E Required Result`.
Reverting either half reopens it. Don't reintroduce diff-scoping:
`test_pull_request_and_push_agree_whenever_ci_runs` in
`scripts/ci/tests/workflow/test_plan_changed_areas.py` guards the parity half.

## Pausing and resuming deployments

Two switches belong together: the `Deploy Production` workflow and the
repository variable `DEPLOY_ARTIFACTS_ENABLED`. `Backend Image Publish` and the
image export in `Backend Docker Build and Scan` run on pushes to `main` only
while the variable is `true`, and `Deploy Artifact Result` passes when they are
skipped. Deployments were paused from 2026-11-01 and are live again since
2026-11-02.

To pause deployments:

1. `gh workflow disable deploy-production.yml`
2. `gh variable delete DEPLOY_ARTIFACTS_ENABLED`, so `main` CI stops pushing
   images that nothing deploys.

To resume deployments:

1. Wait until no CI run on `main` is queued or in progress
   (`gh run list --workflow ci.yml --branch main --status in_progress`, and the
   same with `--status queued`), or cancel those runs. A run that started
   while the variable was unset publishes no image even if it finishes after
   step 3.
2. `gh variable set DEPLOY_ARTIFACTS_ENABLED --body true`
3. `gh workflow enable deploy-production.yml`
4. Merge a change that touches a CI path. Its `main` CI run publishes
   `itg-backend:<sha>` and, on success, starts `Deploy Production`, which waits
   in `Manual Deployment Approval`.

`Deploy Production` only promotes a CI run whose `Backend Image Publish` job
succeeded; for any other run it stops before the approval step. A manual
`Deploy Production` run therefore only works for a `main` commit whose CI run
started with the variable set. Do not use "Re-run failed jobs" on a `main` run
that started while the variable was unset; merge a new change or use "Re-run
all jobs" instead.

## Deploy pipelines

`Deploy Production` is the only production entry point. After a successful
`main` CI run, it requests one approval through the protected
`Manual Deployment Approval` environment and then calls all three component
workflows with the triggering commit SHA. See
[Production Deployment Approval](production.md) for environment setup and the
reviewer migration procedure.

Each component workflow loads its configuration, including secret ARN
references, from its own `itg/<component>/deploy-config` entry in AWS Secrets
Manager through `scripts/deploy/load_config.py`. The deploy workflows read no
GitHub Actions secrets or variables. The one GitHub-side switch on the release
path is CI's repository variable `DEPLOY_ARTIFACTS_ENABLED`: `main` CI publishes
the `itg-backend:<sha>` image that `deploy-backend.yml` pulls only while it is
`true`, so it must stay set whenever `Deploy Production` is enabled.

### Backend (`deploy-backend.yml`)

1. Pull the SHA-tagged Docker image published by the successful CI run
2. Extract and upload Django static assets
3. Render both the Web and no-port background-worker containers from `aws/ecs/backend-task-definition.json`
4. Validate shared image/env/secrets, worker entrypoint isolation, health dependency, and the task CPU/memory envelope
5. Run the release migrations in a standalone ECS task; stop on failure, then deploy the two-container task via `aws-actions/amazon-ecs-deploy-task-definition`
6. Run smoke tests:
   - Readiness endpoint check (`/readyz/`)
   - CORS header validation
   - JSON response validation

The backend deploy job uses the `AWS ECS - Prod` GitHub Environment and
updates `itg-backend-service` at `https://api.i2g.ucmerced.edu`.

### Frontend (`deploy-frontend.yml`)

1. Build with `npm run build`
2. Zip the `dist/` output
3. Upload to S3 via AWS pre-signed URL
4. Trigger Amplify deployment

The frontend deploy job uses the `AWS Amplify - Prod` GitHub Environment,
with `https://i2g.ucmerced.edu` as the default frontend URL and
`https://api.i2g.ucmerced.edu` as the default API base.

The frontend builds in the deploy job so `VITE_API_BASE_URL` can come from its
deploy configuration. The backend worker is the sole writer of Amplify custom
rules. The frontend workflow only publishes the build and never replaces the
rule list.

### Archive (`deploy-archive.yml`)

The archive workflow checks out the approved commit, builds its container image,
scans it with Trivy (fixable CRITICAL/HIGH findings stop the job before anything
is pushed), publishes it, deploys the ECS service, and runs HTTPS smoke checks.

The image is rebuilt from the `python:3.11-slim` tag on every deploy and runs
`apt-get upgrade` while it is built, so a Debian security fix reaches it without
waiting for the base tag to be rebuilt. CI's `Archive Docker Build and Scan` job
builds the same `archive/page/` context and scans it with the same Trivy
settings (`ArchiveImageScanTests` keeps them equal), so a finding fails CI
before a deploy is approved. Both scans install Trivy from GitHub releases, and
`scripts/ci/tool_versions/` keeps their `TRIVY_VERSION` pins equal.

All component workflows use environment-specific OIDC role ARNs.
CI publishes the already tested/scanned backend image using its own main-only role.
See [production authentication](production.md#aws-authentication-and-rollout).

## Branch strategy

- **CI** runs on every pull request, on merge-queue groups, and on pushes to
  `main` that touch a CI path
- **Deployment** triggers only after successful CI completion on `main`, and
  waits for one approval
- **Manual deployment** starts only from the unified workflow on `main`
- Component workflows are reusable calls and cannot bypass the unified approval gate

## Monitoring CI

- All workflow runs visible at the repository's Actions tab
- `CI Timing Report` adds a per-job duration table to each run's summary
- Semgrep and Trivy findings from `main` appear in the Security tab ([Code scanning](../operations/code-scanning.md) says how alerts are triaged)
- Deploy smoke tests catch basic runtime issues (readiness, CORS)
- CloudWatch logs capture runtime errors after deployment

## Adding to the pipeline

When adding new CI stages:
1. Add the step to the appropriate workflow file in `.github/workflows/`
2. For new backend checks, use `--settings=config.settings.environments.local` (SQLite) or `--settings=config.settings.environments.test` (PostgreSQL)
3. For new frontend checks, use a Node.js release allowed by `pages/package.json`
4. Keep stages independent where possible for parallel execution
5. Pin every action to a full commit SHA with a `# vX.Y.Z` comment, including the
   `actions/*` ones and those inside `.github/actions/`; `ActionPinningTests` in
   `scripts/ci/tests/workflow/test_ci_workflow_invariants.py` fails preflight otherwise, and
   Dependabot's monthly `github-actions` update keeps the pins current

## Related pages

- [Backend Deployment](backend.md) — ECS deployment details
- [Frontend Deployment](frontend.md) — Amplify deployment details
- [Environments](environments.md) — CI vs dev vs prod settings
- [Local Development](local-development.md) — Running the same checks locally
