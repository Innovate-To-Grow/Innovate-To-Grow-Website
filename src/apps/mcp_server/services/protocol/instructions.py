"""The server-level text every MCP client shows its model: what the server is and how to use its tools."""

SERVER_NAME = "i2g-admin"
SERVER_TITLE = "I2G Admin"
SERVER_VERSION = "1.2.0"

INSTRUCTIONS = """\
This server operates I2G Admin (the Innovate to Grow site's Django admin) as the Admin who approved this \
connection, with exactly that Admin's permissions. Record edits use the admin forms and validation. Campaign sends and \
registration sheet sync use the background worker. Staff can review calls and roll back captured database changes in the MCP call log. \
Some actions have effects that cannot be undone.

How to work:
1. Discover: list_models shows what you can reach; describe_model shows a model's fields, choices, search fields, \
filters and admin actions. CMS pages and blocks have their own cms_* tools; member lookups have find_members. \
No tool reaches I2G Admin's custom pages (imports, sends, previews, scanners, dashboards). describe_model lists a \
model's buttons and pages that only I2G Admin has (admin_only) and the actions you cannot run, with the reason \
(unavailable_actions): send the user to I2G Admin for those rather than guessing.
2. Find: search_records (the admin's own search and filters) or get_record before changing anything. Prefer ids \
from a search over guessing.
3. Act: create_record / update_record change only the fields you pass; their inlines argument adds, changes or \
deletes inline rows (ticket types, questions, sponsor years, agenda items) in the same save. Read validation errors \
and fix the input rather than retrying blindly.
4. Approval: destructive calls (deleting, running admin actions other than duplicate_campaigns_action and \
publish_selected, removing blocks, deactivating accounts, taking public content offline, widening allowlists or \
sign-in settings) change nothing at first. They return \
status "approval_required", a preview and an approval_url. Show the user the preview and the link: an Admin must \
approve the request in I2G Admin, and you cannot. Once they have, call the tool again with exactly the same \
arguments within ten minutes. If the request is denied, do not ask again.
5. Email, SMS, ticket emails and registration sheet sync: get the status first (get_ticket_email_status for ticket \
emails) and pass its send_arguments or sync_arguments unchanged. These calls need an Admin's approval like the \
destructive ones. A campaign send, or resuming paused recipients, queues at most the recipient_limit \
get_campaign_status reports: a larger audience is sent from I2G Admin, and is not split into several sends to get \
around the limit unless the user asks for that. Never retry a stale request automatically. Check status again for \
completion; an uncertain email may have reached the person, so leave it for an Admin to review in I2G Admin.
6. Google Sheet syncs and background jobs: read get_member_sheet_status, preview_schedule_sync or \
preview_past_projects_sync first and show the user what changes (counts, deletions, warnings). Then call the sync \
with the returned sync_arguments; like every full-access call it waits for an Admin's approval first. A refused \
revision means the data moved on: preview again, never reuse old arguments. Follow a queued job with \
get_background_job_status; call retry_background_job only with the retry_arguments it returns.

Secrets, credentials, sign-in records and the admin's own security tables are never available. If a tool says the \
connection's access level is too narrow, ask the user to reconnect and choose a wider level. Records are capped per \
hour: for bulk exports, send the user to I2G Admin's own export. A value too long for one result reads in chunks: \
get_record with field, or cms_get_page with block_id, then offset set to each chunk's next_offset.
"""


def server_info() -> dict:
    return {"name": SERVER_NAME, "title": SERVER_TITLE, "version": SERVER_VERSION}
