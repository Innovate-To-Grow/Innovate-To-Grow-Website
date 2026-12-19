"""The server-level text every MCP client shows its model: what the server is and how to use its tools."""

SERVER_NAME = "i2g-admin"
SERVER_TITLE = "I2G Admin"
SERVER_VERSION = "1.0.0"

INSTRUCTIONS = """\
This server operates I2G Admin (the Innovate to Grow site's Django admin) as the Admin who approved this \
connection, with exactly that Admin's permissions. Every write goes through the same admin forms, validation and \
save logic a person uses. Staff can review calls and roll back captured database changes in the MCP call log. \
Some actions have effects that cannot be undone.

How to work:
1. Discover: list_models shows what you can reach; describe_model shows a model's fields, choices, search fields, \
filters and admin actions. CMS pages and blocks have their own cms_* tools; member lookups have find_members.
2. Find: search_records (the admin's own search and filters) or get_record before changing anything. Prefer ids \
from a search over guessing.
3. Act: create_record / update_record change only the fields you pass. Read validation errors and fix the input \
rather than retrying blindly.
4. Confirm: delete_record, run_admin_action and other destructive tools first return a preview and a \
confirmation_code. Show the preview to the user and call again with the same arguments plus the code only after \
they agree. Never confirm on the user's behalf.

Secrets, credentials, sign-in records and the admin's own security tables are never available. If a tool says the \
connection's access level is too narrow, ask the user to reconnect and choose a wider level.
"""


def server_info() -> dict:
    return {"name": SERVER_NAME, "title": SERVER_TITLE, "version": SERVER_VERSION}
