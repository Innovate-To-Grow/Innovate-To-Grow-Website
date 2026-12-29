"""Fit Admin inbox pages into MCP responses without advancing past omitted messages."""

from apps.mail.admin.inbox import services as api

from ...tools.core import ToolError
from ...tools.core.results import MAX_RESULT_CHARS, to_json


def _resume_page(data, cursor, rows, visible):
    """Rewind only the accounts with omitted rows. Leave exhausted accounts and stale snapshots alone."""
    before = api.paging.decode(cursor)
    after = api.paging.decode(data["older_cursor"])
    accounts = {a.key: a for a in [*data["inbox_accounts"], *data["hidden_accounts"]]}
    for key in {row["account"] for row in rows[len(visible) :]}:
        account = accounts.get(key)
        if not account:
            raise ToolError("Mailbox accounts changed. Refresh the inbox.")
        if data["showing_stale"] and after.get(key) == before.get(key):
            continue
        read = [row for row in rows if row["account"] == key]
        kept = api.paging.prefix(account, read, [row for row in visible if row["account"] == key])
        visible = [row for row in visible if row["account"] != key or row in kept]
        # An account the full page exhausted can still have unread rows on the shorter page.
        position = dict(before)
        api.paging.advance(position, account, api.paging.position(before, account), read, kept, data["limit"])
        after[key] = position[key]
    return visible, api.paging.encode(after) if api.paging.has_more(after) else None


def fit_inbox_page(result, data, cursor):
    """Keep the mailbox cursor in step with the rows MCP can actually return, without another provider read."""
    # Reserve room for dispatch's operation and description, and for the recomputed cursor.
    budget = MAX_RESULT_CHARS - 512
    if len(to_json(result)) <= budget:
        return
    rows = result["messages"]
    remaining = budget - api.paging.MAX_TOKEN_LENGTH - len(to_json({**result, "messages": [], "cursor": None}))
    visible = []
    for row in rows:
        remaining -= len(to_json(row)) + 2
        if remaining < 0:
            break
        visible.append(row)
    if not visible and rows:
        # Even one recipient list or subject may be larger than an entire response.
        visible.append(rows[0])
        for key in ("subject", "snippet", "from_name", "to"):
            rows[0].pop(key)
        rows[0]["details_omitted"] = "Open this message in Admin for full headers and text."
    result["messages"], result["cursor"] = _resume_page(data, cursor, rows, visible)
    if not result["messages"] or len(to_json(result)) > budget:
        raise ToolError("Inbox page too large. Select one account or request fewer messages.")
