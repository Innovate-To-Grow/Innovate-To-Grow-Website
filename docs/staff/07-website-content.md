# Chapter 7: Website content

How to edit images, sponsors, redirects, pages, navigation and event archives. [Back to the handbook](README.md).

Every task in this chapter is open to every Admin. Forms on pages (the **Dynamic Form** block) have their own
chapter: [Dynamic forms](09-dynamic-forms.md).

## 7.1 Images and files

### Site images and page assets

Upload images and documents in **Content Management System → Page Content → Assets**. In **Site Settings**, select
the images for the organization wordmark, site logo, compact logo and browser tab icon. A square image works best
for the compact logo and tab icon. Clear the image selections to use the original site artwork.

### Uploading an image

There are two ways, and both create a CMS asset:

- **From a page:** in the page editor, next to any image field (for example **Image URL** in an Image + Text block) click **Select Asset**. Search for an existing asset, or choose a file and
  click **Upload and insert**. Rich text fields have **Insert Asset**, which adds the image or a link to the file
  into the HTML.
- **From the Assets tab:** **Page Content → Assets → Add CMS Asset**, give it a name, choose the file, save. Copy the
  **Public URL** shown on the asset page into any field that takes a link.

Allowed files: PNG, JPEG, GIF, WebP, SVG, PDF, Word, Excel, PowerPoint, CSV and plain text, up to 20 MB each.

### Name every asset well

The website stores each uploaded file under a generated folder name, for example
`.../media/cms/assets/1b2c…/asset.png`, so the original file name is lost. The **Name** is the only label you
have later.

- Use names such as `Sponsor logo – Acme Corp` or `Map – campus parking 2026`.
- The search box on the **Assets** tab looks at the name and the stored file path. To list every image, search for
  `png`, `jpeg`, `jpg`, `webp` or `svg`. Searching for the word "images" only finds assets with "images" in their
  name.

### Where is an asset used?

The website does not keep track of which pages use an asset: a page only stores the asset's link. Before you
delete or replace an asset, search the pages that might use it. Deleting an asset that a page still uses leaves a
broken image on that page.

To replace a logo with a better version, upload the new file as a new asset and change the link in the page,
then delete the old asset.

## 7.2 Sponsor logos (the Partners & Sponsors page)

Sponsor logos are kept in one list, **Content Management System → Page Content → Sponsors**, and shown on the
**Partners & Sponsors** page (`/acknowledgement`) by a **Sponsor Wall** block: a section "*Year* Sponsors" for every
year, newest first. Edit the sponsor list under **Sponsors**. Change the year heading in the **Sponsor Wall** block on the page.

### What a sponsor has

| Field | Notes |
|---|---|
| **Name** | Shown under the logo and read out by screen readers. Rename freely (see spellings below). |
| **Logo** | An image from CMS assets: type to search, or click **+** to upload a new one. Without a logo the first letter of the name is shown. |
| **Website** | Optional. When filled, the logo links to it. Type the full address, starting with `https://`. |
| **Hidden** | Takes the sponsor off the page in every year. |
| **Years** | The years the sponsor is listed under. Add one by hand, or tick a year's **Hidden** box to hide the sponsor in that year only. |
| **Spellings** | How the organization is written in the project sheets. A scan uses these to recognise it. |

### Adding sponsors from the projects

Click **Scan projects** at the top of the Sponsors list. It reads the organization of every project in a published
past-projects semester and of every team on the live event schedule, and:

- creates a sponsor for each organization it does not recognise yet, listed under the year(s) of its projects;
- adds missing years to sponsors it already knows.

A scan never deletes, renames, un-hides or changes a logo, so run it as often as you like, for example after each
event's schedule or the past-projects sheet is updated. Case, punctuation and spacing are ignored when names are
compared ("Foo, Inc." and "foo inc" are the same). Placeholders such as "TBD" or "N/A" are skipped.

### When the same organization is written differently

The sheets may write one organization several ways ("UC Merced", "University of California, Merced"). Each way
first shows up as its own sponsor. To fix it:

- **Merge them:** tick the sponsors in the list, choose **Merge selected sponsors**, pick the one to keep. Its name,
  logo and website stay; the others' spellings and years move to it, so later scans find it under any of the
  spellings.
- **Or teach the spelling in advance:** open the sponsor and add the other way of writing it under **Spellings**.

To change how a name looks on the page, just edit **Name**.

### Sponsors that are not in the projects

Sponsors who did not have a project (for example donors) can be added by hand: **Add Sponsor**, fill in the name and
logo, and add their years. The name is saved as its first spelling, so a later scan recognises the sponsor if a
project names it the same way.

### Removing a sponsor

Sponsors cannot be deleted, because a scan would add a deleted sponsor back, without its logo, as long as a project
names it. Tick **Hidden** to take a sponsor off the page, or hide it in single years only. Merging removes the
sponsors merged into another one.

### Putting the wall on a page

In the page editor, add a **Sponsor Wall (all years)** block. It has an optional heading and a switch for showing
sponsors without a logo. Changes in the Sponsors list appear on the page within a few minutes.

### Showing only some sponsors

To show part of the wall, for example one year's sponsors on an event page, add a **Customized Sponsor Wall** block
instead. It shows one grid of logos, A to Z, under an optional title, and picks its sponsors in two ways that can be
combined:

- **Whole years:** tick a year to show every sponsor listed under it, including sponsors added to that year later.
- **Single sponsors:** search the list and tick sponsors one by one. Sponsors already shown through a ticked year are
  ticked and greyed out.

The block only lists sponsors that are on the wall (not hidden, and with at least one visible year). Names, logos and
years still come from the Sponsors list, so editing a sponsor there updates every block that shows it, and merging
sponsors keeps the kept sponsor picked. Single sponsors are remembered by their record, so a page exported to another
site (for example from staging to production) keeps only its whole years: tick the single sponsors again there.

## 7.3 Short links and redirects

**Content Management System → Route Redirects** sends visitors from one address on the site to another, for
example from `/event` to `/2026-fall-event`.

Rules to know:

- A redirect is created switched off. Select it in the list and choose **Enable selected permanent redirects**.
- The "from" address cannot be changed once saved, and redirects cannot be deleted; switch one off with **Disable
  selected redirects**. The "to" address can be changed at any time.
- The "from" address cannot be the address of any existing page, including draft and archived pages. Change or
  delete that page first.
- The "to" address must be a published page (or a fixed part of the site, such as `/schedule`).
- Redirects are **permanent** (HTTP 301): browsers remember them. If you later point the redirect somewhere else,
  people who used it before may still be sent to the old page for a while.

### Recommended: one event page, edited each term

Because browsers remember redirects, the simplest way to keep `/event` current is:

1. Keep `/event` as the page you edit for the upcoming event.
2. After the event, select the `/event` page in **Page Content** and choose **Duplicate selected pages as drafts**.
   Open the copy (it is a draft at `/event-copy`), change its address to a dated one such as `/2026-fall-event`,
   and publish it as the record of that event.
3. Update `/event` for the next event.

This way you only ever edit one page, and links people saved to `/event` always show the next event.

## 7.4 Choosing the right editor

Open **Content Management System → Page Content**. If a tab is missing on a narrow screen, look in the overflow menu.

| To change | Open |
|---|---|
| Which page appears at the home address | **Site Settings** → **Homepage page**. Choose a published page. |
| The site name, short name, default search description, header logos, organization link or menu date | **Site Settings** → **Site identity and navigation** |
| The privacy links on account and form screens | **Site Settings** → **Privacy page** for a published CMS notice and **Organization privacy URL** for the external HTTPS statement |
| The main menu | **Menus** to edit the links, then **Site Settings** → **Header menu** to choose which menu appears |
| Directory, Apply and Give, including the phone menu | **Header Links**. Clear **Is active** to hide a link. |
| Footer column titles, social links or copyright | **Footer**. Choose the active footer. Each column can hide its heading. Place social links in one column or in a separate row. Use `{year}` for the current year. |
| An ordinary page, including Event or Partners & Sponsors | **Pages**. Edit the blocks and preview the page before publishing. |
| Contact introduction, proposal card labels or annual sponsor headings | **Pages** → the relevant page → **Contact Info**, **Proposal Cards** or **Sponsor Wall** |
| The heading, opening text or search description on News, the four project lists, registration, schedule or subscriptions | **App Pages**. The interactive controls stay in place. The schedule uses its own event name and description when available. |
| An empty list message, project search hint, schedule table heading or instructions for signed-in subscribers | **App Pages** → open the matching page and scroll below the search description. Each form shows the fields for that page. |
| A past presentation grid at an address like `/events/2025-fall` | **Event Archives**. Match each class code to the project catalog and enter one track per line. Enable **Is active** to publish. |

For an app page, use `{site_name}`, `{site_short_name}` and `{organization_name}` below the title to follow site
settings. Use `{past_projects_title}` for the name of the archive. You can clear the opening paragraph.
After saving site settings, app pages or active archives, reload the public page to check your change.
If the browser still shows a cached version, try a hard refresh. See [Content management](../cms-admin/content-management.md)
for the archive fields and how to assign track numbers.
