# Chapter 9: Dynamic forms

How to build a form, put it on website pages, and work with its responses, files and exports. Everything is under
**Content Management System → Dynamic Forms**. [Back to the handbook](README.md). How it works inside:
[Dynamic Forms architecture](../architecture/dynamic-forms.md).

> **Dynamic forms are the exception to "every Admin can do everything".** Every Admin can list forms, create,
> duplicate and import them, and look at any form's questions. Editing, publishing, responses, files, exports and
> deletion are given **per form** (9.7). You get every right on the forms you create.

## 9.1 Creating a form

1. **Dynamic Forms → Forms → Add Dynamic Form.** Give it a **Title**, a **Slug** (its address and the name pages use
   to find it, for example `project-proposal`; it is frozen once the form is published or placed on a page) and
   choose **Access mode**:
   - **Public**: anyone can respond, without an account. Responses are never linked to an account, even when the
     visitor is signed in.
   - **Login required**: respondents sign in first (and come back to the same form afterwards). Needed for questions
     filled from the member's account, one response per account, saving progress and editing a response.
   - **Restricted**: like Login required, and the member must have a **verified** email address in one of the
     **Allowed email domains** (subdomains count).
2. Save. The form opens in the builder, which has four tabs.

### Questions

- **Add a question** from the palette (Text and identity, Numeric and choice, Date and time, Other, Layout). Each card
  has a label, help text, placeholder, **Required**, a default answer, a custom error message and the settings of
  its type (length, range, options, selection limits, allowed email domains, file types and sizes, and so on).
- **Duplicate**, **Delete** (asks first) and **reorder**: drag a card, use **Move up** / **Move down**, or press
  **Alt+↑** / **Alt+↓** on a focused card.
- **Section** and **Page break** group questions; a page break splits the form into steps with a progress
  indicator. Heading, Description and Divider only add text or space. None of them makes an answer column.
- Mistakes are shown on the card as you type, and the server checks again when you save. If saving fails, nothing
  you typed is lost. Leaving the page with unsaved changes asks first.
- If someone else saved the form after you opened it (questions, settings or any field such as the title, the
  schedule or the response limit), your save is refused with a message and your input is kept: review their change,
  then save again.

### Settings

Title, slug, description (a new title or description reaches respondents with the next publish, like the
questions); **Who can respond**; **Schedule and limits** (opening and closing time in Pacific time,
maximum number of responses, the message shown when the form is closed: these apply immediately); **Responses and
confirmation** (part of the draft, live with the next publish): submission limit (multiple, one per account, one
per verified email address or phone number), the message or page shown after submitting, saving progress, editing
a submitted response and for how many hours, and the total upload size per response.

Switching to **One response per account** counts earlier submissions linked to the same account. If you
republish a form with a consent question, respondents returning to a draft or editing an older response
must agree again. Their existing attachments remain available on file questions that still accept them.

### Responses

Counts and the latest responses, with links to the full list and to **Export all responses** (if you have those
rights).

### Preview

Preview unsaved questions and settings at **Desktop**, **Tablet** and **Mobile** widths. It uses a made-up member ("Alex Example"); nothing
in it sends a code, saves a file, changes an account or submits anything.

## 9.2 Publishing and the form's life

The buttons at the top of the builder (with the **publish** right):

| Button | What it does |
|---|---|
| **Publish** | Makes the current draft the live version. Respondents see it at once. Later draft edits stay private until you publish again. |
| **Schedule** | Shown instead of Publish when the opening time is in the future: the form opens by itself then. |
| **Close** / **Reopen** | Stops or restarts responses by hand. A form also closes by itself at its closing time or when the maximum number of responses is reached. |
| **Archive** / **Unarchive** | Retires a form. Pages that show it say "This form is no longer available."; nothing is deleted. Unarchive brings it back closed (or as a draft if it was never published). |
| **Duplicate** | A new draft copy (`…-copy`) with the same questions and settings, and no responses, files or rights other than yours. |
| **Export design** / **Import design** (Forms list) | A design file (questions and settings only) to copy a form to another site; import creates a new draft. |
| **Access** | Who may do what with this form (9.6). |

Each button opens a confirmation page first. Every action is written to **Dynamic Forms → Audit Log** (visible to
people with the **manage access** right on that form).

A form that has received responses keeps every response readable and exportable after you rename, move, change or
remove questions: each response keeps the wording and answers as they were submitted.

## 9.3 Putting a form on a page

In the page editor (**Page Content**), add a **Dynamic Form** block and pick the form. **Create new form**, **Edit
selected form** and **View responses** open in a new tab, so your page edits are kept; click **Refresh list** after
creating a form. Options: show the title, show the description, width (narrow, standard, wide) and the progress
indicator. Details: [Content Management](../cms-admin/content-management.md#dynamic-form-blocks).

The layout follows the space available inside the block. **Narrow** keeps one question per row. **Standard**
and **Wide** can show up to three short questions or two contact selectors side by side. Long answers, file
uploads and consent keep a full row. The reading and keyboard order follows the order in the builder.

- One form can be on several pages, or twice on one page: all responses arrive in the same list, each with the page
  it came from.
- Every form also has its own page at `/forms/<slug>` (switch off **Allow standalone page** to remove it).
- A page embedded on another website (CMS embed widget) shows an **Open form** link instead of the form.
- Removing the block or the page never deletes the form or its responses.

## 9.4 Questions filled from the member's account

On Login required and Restricted forms, name, organization, job title, email and phone questions can use **Source:
Member profile**. The member then sees their saved value, marked "Automatically filled from your account.", and:

- with **Allow inline edit**, can change their name, organization or job title from the form after a one-time code
  sent to one of their **verified** email addresses or phone numbers. The change is saved to their account at once,
  even if they never submit the form;
- for email and phone, chooses a saved contact and can **Verify** it on their account. **Allow inline edit** lets
  them add a contact or remove an unverified one they just added. Choosing a contact only changes the form answer.

**Required**, **Verification: Required** and the access mode are separate settings: a required question does not
send a code, and an optional verified question can be left empty. With **Accept previously verified contacts**,
an address or number already verified on the member's account counts without a new code. Turning this off for
a linked question requires a fresh form code on each submission or edit. A member with an unverified contact
first verifies it on the account, then requests the form code. Guests on Public forms verify a
typed email or phone with a code that is valid for this form only; it never creates an account or subscribes
anyone. Nothing typed into a form changes an account by itself, and submitting a form sends no email and adds
nobody to a mailing list.

## 9.5 Responses

**Dynamic Forms → Responses** (or **View responses** on the form) lists the responses of the forms you may view:
number, form, time, source page, version, respondent, verified contacts, files and reviewed. Filtered to one form,
the first answers appear as columns.

- **Filters**: form, status (submitted; drafts are members' unsent progress), date range, source page, verification,
  attachments, reviewed. **Search** finds a number (`12` or `#12`), a respondent or the text of an answer (accents
  included); it does not match question names or other internal details.
- **Open a response** to read every answer (questions removed since are still shown), the version and the page it
  came from. With the **review** right, tick **Reviewed** and write **Internal notes** (never shown to the
  respondent).
- **Files**: click a file name to download it (the link works for you only, for 5 minutes). Files are checked for
  their real type but **not scanned for viruses**: open files from people you do not know with care. **Quarantine**
  a suspicious file (with a reason): it can no longer be downloaded or exported. **Release** undoes it.
- **Bulk actions**: **Mark as reviewed**, **Mark as not reviewed**, **Export…**, **Delete selected responses…**
  (type `DELETE`; at most 10,000 at once). Deleting removes the responses and their files for good.

## 9.6 Exports

From the response list (**Export…** on selected responses, or on all filtered responses with "select all"), or
**Export all responses** on the form:

| Format | Contents |
|---|---|
| CSV | One row per response (UTF-8) |
| Excel workbook (XLSX) | The same rows in a real spreadsheet |
| Attachments (ZIP) | The files only |
| Complete archive (ZIP) | `Responses.xlsx`, `Responses.csv` and `Attachments/0001_Name/...` |

- Each row has the submission ID, number, time (Pacific time, with the offset), version, source page and route,
  respondent, reviewed, and one column per question (full names split, verified flags next to emails and phones,
  file paths matching the archive). Removed questions appear as "(retired)" columns.
- Answers are exported as plain text: a value starting with `=`, `+`, `-` or `@` gets a leading `'`, so a
  spreadsheet never runs it; phone numbers and leading zeros are kept.
- Quarantined or missing files are left out and listed in `Omissions.txt`.
- The export is prepared in the background; **Dynamic Forms → Exports** shows its progress. Only you can download
  it, and only while you still have the rights. The file is deleted after **7 days**. Treat downloaded files as
  personal data.

## 9.7 Who may do what

The form's creator gets every right. A person with **manage access** adds others on the form's **Access** page
(Admins only; at least one person always keeps manage access):

| Right | Allows |
|---|---|
| Edit questions and settings | Change the draft |
| Publish, schedule, close, reopen and archive | Those buttons, plus the schedule, limits and closed message |
| View responses | The response list and details |
| Review responses and quarantine files | Reviewed, notes, quarantine and release |
| Export responses | CSV and XLSX exports (also needs View responses) |
| Download attachments | Files, and ZIP exports (also needs View and Export responses) |
| Delete responses | Deleting responses and their files |
| Manage access and delete the form | The Access page; deleting a form that never received a response or file and is on no page |

Editing a page that shows a form gives no access to its responses. A form with responses cannot be deleted:
archive it instead.

## 9.8 What is kept and for how long

| What | Kept |
|---|---|
| Submitted responses and their files | Until someone with the delete right deletes them |
| Unsent files (a respondent uploaded but never submitted) | 24 hours |
| Members' saved progress | 90 days after the last save, or 30 days after the form closed |
| Export files | 7 days |
| Audit log | 2 years |
