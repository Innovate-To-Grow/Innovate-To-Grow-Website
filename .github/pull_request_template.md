## Summary

<!--
Describe the problem, the behavior this PR changes, and who is affected.
Point reviewers to any key decision or part of the diff that needs close review.
-->

## Related issues

<!-- Use Fixes #123 to close an issue on merge, or link it with #123 for context. -->

## Affected areas

- [ ] Public website, projects catalog, or event and registration flows
- [ ] CMS editing, publishing, or Django admin and staff workflows
- [ ] Django API, models, or background jobs (`src/`)
- [ ] Authentication, permissions, or external integrations such as Google Sheets, email, or SMS
- [ ] `i2g-admin` CLI (`cli/`)
- [ ] Flask archive site (`archive/page/`)
- [ ] GitHub Actions, AWS infrastructure, or deployment
- [ ] Documentation

## Verification

<!--
Record the commands or manual steps you ran and their results. For a bug fix,
describe the regression covered. Note any relevant checks you skipped and why.

Use the checks that apply to your change:
- Django (src/): python manage.py test --settings=config.settings.environments.local
- Python style (src/): ruff check . and ruff format --check .
- React (pages/): npm run lint, npm run check:structure, npm run test:coverage, npm run build
- Browser flows (pages/): npm run e2e -- --project=chromium, or name the Playwright spec and browser tested
- i2g-admin (cli/): uv sync --frozen --extra test, then uv run pytest
- Flask archive (archive/page/): python -m pytest tests
- Link to the GitHub Actions run if it provides relevant evidence. The required check is CI Result.
-->

## Screenshots or recording

<!--
For public site, CMS, or Django admin UI changes, show before and after and name
the affected page or workflow. Include a mobile view if responsive behavior changed.
Remove this section if it does not apply.
-->

## Compatibility and rollout

<!--
Keep the items that apply. Remove this section if there is no rollout impact.
- API: identify changes to request or response shapes, permissions, or status codes.
  Note which React types, Playwright mocks, or CLI consumers were updated.
- Database: list new migrations or backfills and how they were tested on PostgreSQL.
  Explain compatibility with the running ECS release while the migration task runs.
- Operations: list changes to configuration keys, feature flags, IAM, or provider setup.
  Describe any manual steps for ECS or Amplify, the post-deploy check, and how to roll back.
  Call out data changes that need their own recovery steps.
-->
