"""The server-level text every MCP client shows its model: what the server is and how to use its tools."""

SERVER_NAME = "i2g-admin"
SERVER_TITLE = "I2G Admin"
SERVER_VERSION = "1.1.0"

INSTRUCTIONS = """\
This server operates I2G Admin (the Innovate to Grow site's Django admin) as the Admin who approved this \
connection, with exactly that Admin's permissions. Record edits use the admin forms and validation. Campaign sends and \
registration sheet sync use the background worker. Staff can review calls and roll back captured database changes in the MCP call log. \
Some actions have effects that cannot be undone.

How to work:
1. Discover: list_models shows what you can reach; describe_model shows a model's fields, choices, search fields, \
filters and admin actions. CMS pages and blocks have their own cms_* tools; member lookups have find_members.
2. Find: search_records (the admin's own search and filters) or get_record before changing anything. Prefer ids \
from a search over guessing.
3. Act: create_record / update_record change only the fields you pass. Read validation errors and fix the input \
rather than retrying blindly.
4. Confirm: delete_record, cms_delete_page and run_admin_action first return a preview and a \
confirmation_code. Show the preview to the user and call again with the same arguments plus the code only after \
they agree. Never confirm on the user's behalf.
5. For email, SMS or a registration sheet sync, get the status first. Show the target, recipient count when \
applicable, and the irreversible effect. Use the client's approval prompt for the single write call with the \
returned arguments. Never bypass approval or retry a stale request automatically. Check status for completion.

Secrets, credentials, sign-in records and the admin's own security tables are never available. If a tool says the \
connection's access level is too narrow, ask the user to reconnect and choose a wider level.
"""


def server_info() -> dict:
    return {"name": SERVER_NAME, "title": SERVER_TITLE, "version": SERVER_VERSION}
