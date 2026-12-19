# Content Management

How content is created, organized, and published through the CMS.

## CMS pages

### Model: `CMSPage`

Each page represents a frontend-routable URL. Key fields:

| Field | Purpose |
|-------|---------|
| `slug` | URL-friendly identifier |
| `route` | Full URL path (unique, used for frontend routing) |
| `title` | Page title |
| `meta_description` | SEO meta description |
| `status` | `draft`, `published`, or `archived` |
| `page_css_class` | Optional CSS classes on the page container; the rules for them live in the repository (`pages/src`) |
| `published_at` | Automatically set when status changes to `published` |

**Route validation**: Route segments must contain only alphanumeric characters, hyphens, and underscores. Multi-segment routes (e.g., `about/team`) are supported.

### Content blocks

Each page contains ordered `CMSBlock` records. Each block has:

| Field | Purpose |
|-------|---------|
| `block_type` | Type identifier (e.g., `hero`, `text`, `image`, `cta`, `cards`) |
| `data` | JSON object conforming to the block type's schema |
| `order` | Display position within the page |

Block data is validated by `validate_block_data()` against type-specific JSON schemas.

### Embed widget blocks and schedule selection

An **Embed CMS Widget** block (`embed_widget`) renders a `CMSEmbedWidget` inside an iframe. Its `data` keys:

| Key | Purpose |
|-----|---------|
| `slug` | Widget to embed (CMS → CMS Embed Widgets) — required |
| `heading` | Optional heading rendered above the iframe |
| `aspect_ratio` / `height` | Sizing (`16:9`, or a fixed pixel height); auto-resize when both are blank |
| `hidden_sections` | Safe section presets to hide (filtered by the widget's app route) |
| `schedule_id` | **Which event schedule (year) to show** — only for widgets that embed the `/schedule` app route |

The **Schedule** dropdown appears in the block editor as soon as the selected widget embeds `/schedule`. It
lists every row from Events → Current Project and Schedule (active first), so one `schedule-widget` can be
reused on many pages while each block shows a different year. Resolution order at render time:

1. the block's `schedule_id` (this dropdown), else
2. the widget's own **Schedule** field (CMS Embed Widget admin), else
3. the **Active** `CurrentProjectSchedule`.

The winners section follows the schedule it shows: whether winners show at all, the heading, the grand-award style
and the award labels are set per event on that schedule's **Winners display** page
([Django admin](django-admin.md#winners-display)), so every page showing that year looks the same. A block can
still hide the whole section on its page with the **Winners** preset in `hidden_sections`.

The block value is validated on save: it must reference an existing schedule and the widget must embed
`/schedule` (the editor clears it automatically when you switch the block to another widget). A block that fails
validation refuses the whole save, its error listed at the top of the form, and the editor keeps the blocks you
submitted. That includes a stored block that has become invalid since it was saved (its widget or schedule deleted,
its embed host retired from the allowlist): fix or remove the block, or restore what it points to. Schedule ids are
environment-specific: importing a page bundle exported from another environment rejects the **whole page** whose
block references an unknown schedule — remove `schedule_id` from that block in the JSON, import, then re-select the
year in the editor. Each schedule pulls from **its own** Google Sheet — see
[Google Sheets operations](../integrations/google-sheets/operations.md#5-configure-the-current-project-schedule-sheets).

### Blocks widgets keep their blocks across page edits

A **CMS Page Blocks** widget (CMS → CMS Embed Widgets) stores the ids of the blocks it shows
(`CMSEmbedWidget.block_ids`); the widget admin still lets you tick blocks by position. Every block writer keeps a
block's id when you save the page: the page editor, the JSON import (an exported bundle carries each block's `id`)
and System Intelligence page changes (`get_cms_page_detail` returns the ids). Inserting, moving or editing blocks
therefore never changes what a widget shows. A posted id that belongs to another page, or that appears twice in one
save, gets a fresh id. When a save removes a block a widget shows, the admin message, the import result and the
System Intelligence action card (already on the pending proposal) name the widget; edit the widget to choose its
blocks again. A save whose blocks carry no ids at all (an older export, an editor tab or AI proposal opened before
ids existed) keeps the id of each block whose type and content are unchanged.

`block_sort_orders` mirrors the current positions of the widget's blocks; every page save updates it. A CLI or AI
database write that changes only `block_sort_orders` (or the page) re-selects the blocks at those positions. A widget
none of whose ids exist any more (its page saved by pre-id code during a rolling deploy) is served by
`block_sort_orders`, and the next page save pins it to the blocks at those positions.

### Dynamic Form blocks

A **Dynamic Form** block (`dynamic_form`) shows one form from **CMS → Dynamic Forms** on the page. The form's
questions, versions, access rules, responses and files live in the form's own records. The page stores only a
reference to the form and how to present it, so responses, uploads, account data and form settings never reach the
page JSON, its exports or the public page cache.

**Placing a form**

1. Open the page under **CMS → Page Content**, choose **Dynamic Form** in the add-block list and click **+ Add Block**.
2. Pick the form in **Form**. The list shows every dynamic form with its status (Draft, Scheduled, Open, Closed,
   Archived).
3. The links under the dropdown open in a **new tab**, so this page keeps its unsaved changes:
   - **Create new form** starts a form.
   - **Edit selected form** opens the selected form's builder.
   - **View responses** is shown only when you may see that form's responses.
   After creating or renaming a form in the other tab, click **Refresh list**. It reloads the dropdown without
   reloading the editor, so your other unsaved block edits are kept.
4. Set the presentation options and save the page.

| Key | Purpose |
|-----|---------|
| `form_slug` | The form's slug: its portable reference (required, stored lower-case; starts with a letter or digit) |
| `show_title` | Show the form's title above it (default `true`) |
| `show_description` | Show the form's description (default `true`) |
| `width` | `narrow`, `standard` (default) or `wide` |
| `show_progress` | Show progress through the sections of a multi-page form (forms with page breaks; default `true`) |

**What is stored**

Saving normalizes the block before it is stored:

- the slug is trimmed and lower-cased;
- a missing or malformed option gets its default;
- every other key is dropped, including `preview_definition`, which only the per-block preview sends.

The same normalization runs on every block writer: the page editor, the JSON import, the CLI (`full_clean`) and
System Intelligence page changes.

**Validation and unresolved references**

- The slug must name an existing dynamic form. Every lifecycle state counts, so closing, scheduling or archiving a
  form never makes the pages that show it unsaveable. Instead, the site tells visitors that the form is closed (with
  its closed message), not open yet, or unavailable.
- A block without a form, or one whose form does not exist, refuses the whole page save. The error is listed at the
  top of the form, and the editor keeps the blocks you submitted. The message names the missing form, for example:
  "No dynamic form found with slug 'x'. Create it under CMS > Dynamic Forms first, or import it before importing this
  page."
- If the dynamic forms app is not installed, the block cannot be saved: "Dynamic forms are not available on this
  site."
- A form that has collected data can only be archived, not deleted. If a referenced form disappears anyway (another
  environment, a deleted test form), the live page shows an accessible "form unavailable" state in place of the block.
  The page cannot be saved again until you pick another form or remove the block.
- **Import/export:** page bundles carry only the slug. Import the form first (its portable export from CMS → Dynamic
  Forms), then the pages. A bundle whose block names a form missing in this environment rejects that **whole page**
  with the message above. The other pages in the bundle still import.
- **Duplicating a page** copies the block as it is, so the copy shows the same form. Removing a block or a page never
  touches the form or its responses.

**Several forms on one page**

A page may hold several forms, and the same form more than once. Each instance keeps its own answers, errors,
uploads and verification state. Responses are collected per form, whichever page they come from. Each response
records the page route, title and block position it was submitted from, and the server checks that placement against
the published page.

**Preview**

- The **per-block preview** (eye icon on the block) renders the form's **current draft**. The editor fetches it from
  the form's preview link (`/admin/dynamic_forms/dynamicform/preview-definition/?slug=<slug>`) with your admin
  session and posts it to the preview frame only, as `preview_definition`. The picker script registers this loader
  with the block preview (`window.ITGCmsBlockPreviewData.dynamic_form`); the generic preview code knows nothing about
  forms. If that request fails, the preview shows the block as stored.
- Live page previews and preview links render the form in preview mode.
- No preview can submit a response, send a verification code, upload a file or change an account.

**Site routes, embeds and caching**

- `/forms/<slug>` is reserved for each form's standalone page, so no CMS page or redirect can use it. `/forms`
  itself stays free for a CMS page.
- A page shown through a **CMS Page Blocks** embed widget on another site renders the form's title and description
  with an **Open form** link to the first-party site. It never shows the live form inside a third-party frame.
- The page payload holds only static block data, so it is cached like any other page (`cms:page:<route>`). The site
  fetches the form's definition and status separately from the dynamic forms API. Publishing, closing or editing a
  form therefore never needs a page cache flush.

### Publishing workflow

1. Create a page in Django admin with status `draft`
2. Add content blocks in the desired order
3. Use **live preview** to see the page as it will appear on the frontend
4. Change status to `published` — this sets `published_at` and makes the page accessible via the API
5. To take a page offline, change status to `archived`

### Live preview

The admin provides an iframe-based live preview:
- `GET /cms/live-preview/{page_id}/` — anonymously returns the short-lived
  editor payload only when it is already in cache; an Admin
  may fall back to the current database page when the cache is empty. Anonymous
  cache misses return 404 and never expose draft database content.
- `POST /cms/live-preview/{page_id}/` — Admins only; replaces the
  short-lived cached editor payload.
- Preview tokens can be generated for sharing draft previews with non-staff users

### Frontend rendering

The React frontend's catch-all route (`*`) loads `CMSPageComponent`:
1. Extracts the current URL path
2. Calls `GET /cms/pages/{path}/`
3. Renders each block by type using component mapping

All CMS page styles ship with the SPA. The styles CMS blocks and pasted content HTML rely on are in `pages/src/styles/contract/`, loaded on every page; see [CSS contract](css-contract.md) for the classes content may use. The backend serves only the Site Settings design tokens and custom CSS, from `/layout/theme.css` (see [Theme: design tokens and custom CSS](theme-and-custom-css.md)).

## Route redirects

Route redirects are managed in Django admin under **Content Management System → Route Redirects**. They are intended for exact, permanent moves from an old public path to an existing internal destination.

- New redirects start inactive and must be reviewed before activation.
- Sources are case-sensitive, immutable after creation, and can be disabled but not deleted.
- Destinations must be a published CMS page or a registered public application route; external URLs, redirect chains, and cycles are rejected.
- A CMS page referenced by an active redirect cannot be unpublished, archived, or deleted until the mapping is disabled or retargeted.
- An existing inactive redirect may keep pointing at a CMS page that is unpublished, and follows that page when its route is renamed; activating it again requires the page to be published.
- Active mappings are returned by the CMS page API so the SPA can recover immediately even when edge synchronization is unavailable.
- When `AMPLIFY_APP_ID` and the background worker are configured, active mappings are also reconciled into Amplify as HTTP 301 rules. The admin shows pending or failed synchronization without disabling the SPA fallback.

Changing the route of a previously published CMS page offers to keep the old path as a permanent redirect. Existing redirects that targeted the old path are repointed directly to the new route so the change does not create a redirect chain.

Permanent redirects may be cached by browsers and search engines. Verify both paths before activation, and disable a record instead of trying to delete its history.

## News articles

### Sync from RSS feeds

News articles are imported from external RSS feeds, not created manually in admin.

**Models:**
- `NewsFeedSource` — RSS feed URL and sync configuration
- `NewsArticle` — Imported article with title, content, source, and published date
- `NewsSyncLog` — Tracks each sync attempt with success/failure status

**Sync command:**
```bash
cd src && python manage.py sync_news --settings=config.settings.environments.local
```

**Admin workflow:**
1. Configure feed sources in Django admin → CMS → News Feed Sources
2. Run `sync_news` command (manually or via cron)
3. Review imported articles in Django admin → CMS → News Articles
4. Articles appear automatically on the `/news` frontend route

## Site settings

`SiteSettings` is a singleton model managing global configuration:

| Field | Purpose |
|-------|---------|
| `homepage_route` | Which CMS page route to use as the homepage |
| Site title, logo | Branding elements |
| Other global config | As needed |

The frontend's `HomepageResolver` reads `homepage_route` from the layout API to determine which page to load at `/`.

## Menus, header links and footer

### Menu

The `Menu` model defines navigation structure. Menus are organized by type (header, footer) with ordered links.

### HeaderLink

The university links at the right of the header's blue bar, repeated at the bottom of the phone menu (Directory, Apply and Give when first seeded by migration `cms/0034`). Edit them in **Admin → Content Management (Page Content) → Header Links** — the tab between *Menus* and *Footer* (`/admin/cms/headerlink/`). Each link has a label, a URL (`https://`, `http://`, `mailto:` or a site path starting with `/`), an order (lowest first; editable from the list), *Open in new tab* and *Active*. Only active links are served; deleting every link leaves the area empty. Until the layout loads, or if it cannot load, the site shows the three seeded links.

### FooterContent

Customizable HTML content for the site footer. Loaded as part of the layout API response.

### Layout API

`GET /layout/` returns menus, header links, and footer in a single response. The frontend's `LayoutProvider` caches this in `sessionStorage` and revalidates periodically.

## Media assets

`CMSAsset` stores uploaded files (images, PDFs) for use in CMS blocks. In production, files are stored on S3; locally, they use the filesystem.

SVG uploads are parsed and rejected (never cleaned) when they hold anything that could run script once the file is opened on the media origin: `<script>`, `<foreignObject>` and similar elements in any namespace spelling, XHTML or other non-SVG elements (Inkscape, Illustrator, RDF/CC/DC editor metadata is allowed), `on*` event handlers, `javascript:`/`vbscript:` URLs, `data:` URLs other than embedded PNG/JPEG/GIF/WebP images, animated `href`s, `xml-stylesheet` instructions and DTD entity or attribute declarations. Re-export such a file as plain SVG, or upload a PNG.

Editors upload and pick assets from the block editor (**Select Asset** / **Insert Asset**, served by the page admin's `assets/` and `assets/upload/` views) or from the **Assets** tab beside **Pages**. Files are stored as `cms/assets/<uuid>/asset.<ext>`, so the asset name is the only human-readable label, and blocks store plain URLs: nothing records where an asset is used. The `ckeditor5/` upload URL is still mounted, but no CMS form uses a CKEditor widget. Staff-facing guide: [Website content](../staff/07-website-content.md).

## Related pages

- [Django Admin](django-admin.md) — Admin interface customization
- [API: CMS & News](../api/cms-and-news.md) — CMS and news endpoints
- [Architecture: Frontend](../architecture/frontend.md) — Frontend CMS rendering
- [Operations](operations.md) — Content maintenance tasks
