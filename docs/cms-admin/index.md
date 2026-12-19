# CMS & Admin Guide

Content management, Django admin operations, and member/mail tooling for the Innovate To Grow platform.

## In this section

- [Content Management](content-management.md) — CMS pages, blocks, news, and the content editing workflow
- [Django Admin](django-admin.md) — Admin theme, customizations, and navigation
- [Member & Mail Tools](member-and-mail-tools.md) — Member management, email campaigns, the email sender, delivery rates, and contact tools
- [Operations](operations.md) — Maintenance mode, data management, and operational tasks
- [CSS contract](css-contract.md) — Classes CMS content may use, and how to change them
- [Theme: design tokens and custom CSS](theme-and-custom-css.md) — Site-wide CSS changes without a deploy
- [i2g-admin CLI](../operations/cli-admin.md) — Terminal CRUD over `/admin-api/` via OAuth2 + PKCE, riding the admin login
- [Legacy event pages](legacy-event-pages-cms-html.md) — Copy-paste CMS HTML for the legacy event pages
- [Staff handbook](../staff/README.md) — Step-by-step admin tasks for non-developer staff
- [Dynamic forms (staff guide)](../staff/09-dynamic-forms.md) — Building forms, placing them on pages, responses, exports and per-form rights; design notes in [Dynamic Forms architecture](../architecture/dynamic-forms.md)

## Who this is for

Site administrators managing content, engineers customizing admin behavior, and operators handling maintenance tasks.

## Overview

The platform uses two content systems:

1. **Block-based CMS** — Dynamic pages composed of ordered content blocks (`CMSPage` + `CMSBlock`). Pages are addressable by route and rendered on the frontend by block type.
2. **News articles** — Synced from external RSS feeds via the `sync_news` management command, displayed on the `/news` frontend route.

All content management happens through the Django admin interface, which uses the Unfold theme with a custom color palette and organized sidebar navigation.

## Admin access

- **URL**: `/admin/` (custom login at `/admin/login/`)
- **Login**: Uses the custom `AdminLoginView` from the `authn` app
- **Who can sign in**: Admins only (active members with `is_staff`). There are two kinds of account, Admin and
  regular member, and every Admin has every permission; see
  [account types](member-and-mail-tools.md#account-types-admin-and-regular-member)
- **Admin creation**: `python manage.py createsuperuser` (Django's command name) creates an Admin — prompts for
  email, not username
- **Admin invitations**: any Admin can invite a new Admin through the `AdminInvitation` model

## Related sections

- [Architecture: Backend](../architecture/backend.md) — App structure and base models
- [API: CMS & News](../api/cms-and-news.md) — CMS and news API endpoints
- [Deployment: Local Development](../deployment/local-development.md) — Running the admin locally
