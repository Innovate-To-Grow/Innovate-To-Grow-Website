# Theme: design tokens and custom CSS

All of the site's CSS ships with the frontend (see [CSS contract](css-contract.md)). Two things in
**Site Settings** change it without a deploy: the design tokens and the custom CSS. Both are served at
`/api/layout/theme.css`, which every page links before the frontend's own CSS.

## How the pieces stack

The frontend's CSS sits in cascade layers. A later layer wins over an earlier one whatever the selectors'
specificity:

| Layer | Holds | Edited in |
|-------|-------|-----------|
| `itg.defaults` | fallback values for every token, first-paint defaults | the repository |
| `itg.tokens` | the design tokens (`--itg-*` custom properties) | Site Settings → Design Tokens |
| `itg.base` | reserved | — |
| `itg.components` | every stylesheet of the site | the repository |
| `itg.overrides` | the custom CSS | Site Settings → Custom CSS |
| `itg.page` | reserved | — |

So a token edit changes every rule that reads that token, and a custom CSS rule beats any rule of the site's
own CSS, even a more specific one.

## Design tokens

Site Settings shows one field per token, in a collapsed section per group (colours, typography, typography on
phones, layout, borders, effects); each field is labelled with its CSS variable and shows the default. Colours
stored as `#rrggbb` get a colour picker. A blank field means the default value, and **Reset … to the
defaults** puts back a whole group. Saving refuses a value that could break the sheet, on its field. Tokens
stored under other keys (from before this form, or added by hand) are kept as they are and shown read-only
under **Other design tokens**.

The server also leaves out any stored token that could break the sheet, with a warning in its log: keys must be
lowercase letters, digits and underscores, and values must be at most 200 characters with no `;`, braces,
`<`, `>`, backslashes or comments, and only functions from an allowlist (colour, math, gradient, easing,
transform and grid functions). A token that is missing or left out
falls back to the value in `pages/src/styles/base/tokens.css`.

## Custom CSS

Use it for small, site-wide corrections that can't wait for a deploy; move anything lasting into the
repository. The field is a code editor with CSS highlighting and line numbers. Saving checks it and refuses CSS
with:

- an unclosed `{` or a stray `}` (with its line and column);
- a rule or value the parser can't read (for example a malformed `url(`);
- `@import`, `@charset` or `@namespace`;
- `expression()`, the `behavior` or `-moz-binding` properties, or `javascript:` URLs;
- more than 64 KB.

The check can't catch a misspelled property: the browser ignores that declaration and nothing else.

Every save that changes the custom CSS keeps a revision (the last 20, with who saved it), listed under
**Content Management System → Page Content → CSS History** (the last tab of the row, after Footer). To go back, select one revision there and run **Restore the selected revision
as the live custom CSS**, then type *Custom CSS revision* when the confirmation page asks for it (it does in production);
the restore is itself kept as a new revision.

## Hooks for custom CSS

### The schedule's winners section

The winners section of `/schedule`, and of every CMS page that embeds a schedule, keeps these hooks, so custom CSS
can target it without depending on the rest of the page:

| Hook | On |
|------|----|
| `.schedule-page-section-winners`, `data-embed-section="schedule-winners"` | the section |
| `data-schedule-id="<uuid>"` | the section: the schedule it shows, to style one event only |
| `data-grand-style="line"`, `"large"` or `"card"` | the section: the grand-award style |
| `data-tracks-layout="grid"` | the section: the track winners' layout (only `grid` so far) |
| `data-heading-size`, `data-grand-label-size`, `data-grand-winner-size`, `data-track-size`: `"small"`, `"large"` or `"extra_large"` | the section, for each part whose text size is not Default (none at all by default) |
| `--winners-heading-scale`, `--winners-grand-label-scale`, `--winners-grand-winner-scale`, `--winners-track-scale` | the section's `style`, for the same parts: the factor, `0.875`, `1.25` or `1.5` |
| `.schedule-winners-title-emphasis`, `.schedule-winners-title-event` | the heading, and the event name after it |
| `.schedule-grand-winners`, `data-embed-section="schedule-winners-grand"` | the grand awards |
| `.schedule-grand-winner-line` (Line and Large) or `.schedule-grand-winner-card` (Card), with `.is-<class code>` (`.is-cap`, `.is-cse`, …) | one grand award |
| `.schedule-grand-winner-label`; on a card also `.schedule-grand-winner-name` | its label; the winning team |
| `.schedule-winners`, `data-embed-section="schedule-winners-tracks"` | the track winners |
| `.schedule-winners-group`, `.schedule-winner-card`, `.schedule-winner-track`, `.schedule-winner-topic`, `.schedule-winner-name` | a class's track winners, one card per track |
| `.schedule-winners-custom`, `data-custom-html-position="<position>"` (`before_heading`, `after_heading`, …) | the custom HTML blocks at one position |
| `.schedule-winners-custom-block` | one custom HTML block |
| `.schedule-winners-custom-center` | a class a custom HTML block may use to center its text (the example does) |
| `.schedule-winners-custom-banner` | a class for a custom HTML block: white text, centred, on a navy panel (the *Big congratulations banner* example) |
| `.schedule-winners-custom-card`, `.schedule-winners-custom-eyebrow` | classes for a custom HTML block: a white card with a gold top rule, and a small capitalised line above a title (the *Winner spotlight card* example) |

Use the settings before CSS: whether winners show, the heading, the grand-award style, the award labels, what is
shown, the text sizes and the custom HTML blocks are set per event on its **Winners display** page, with a preview
([Django admin](django-admin.md#winners-display)). Custom CSS written for the Line look can clash with Large or
Card: scope it to its style, or remove it before choosing another one. Custom CSS is in a later layer than the text
sizes, so a `font-size` it sets on the section's text wins over the page's **Text sizes**; multiply it by the part's
factor, as below, and both apply. For example:

```css
/* Line only, so Large and Card keep their own look; the Grand award winners text size still applies */
[data-grand-style="line"] .schedule-grand-winner-line { font-size: calc(1.125rem * var(--winners-grand-winner-scale, 1)); }

/* One event only */
[data-schedule-id="<uuid>"] .schedule-grand-winners { margin-bottom: 2rem; }

/* A class for custom HTML blocks: <div class="sponsor-thanks">…</div> (the sanitizer drops style="…") */
.schedule-winners-custom-block .sponsor-thanks { border-left: 4px solid var(--itg-color-primary); }
```

## When changes show

The sheet is cached for five minutes, in the server and in browsers and the CDN. Saving Site Settings clears
the server's copy, so a change reaches visitors within five minutes. The CDN may keep serving the last copy
for up to a day while it fetches the new one, and for up to a week if the backend is down; the frontend's
fallback tokens cover a visitor who gets no sheet at all.
