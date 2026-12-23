"""Inbox operations shared by the HTML views, fragment views and the administrative API."""

from apps.core.models import EmailServiceConfig

from . import services as inbox_api
from .helpers import build_original_from, build_reply_references


def mailbox_page(
    *, account="", limit=inbox_api.INBOX_DEFAULT_LIMIT, folder=inbox_api.INBOX_FOLDER, cursor=None, force_refresh=False
):
    """Read one page and its account availability in the same mailbox state scope."""
    with inbox_api.inbox_state_scope():
        return _read_page(account, limit, folder, cursor, force_refresh)


def _read_page(account, limit, folder, cursor, force_refresh):
    error_message = busy_message = ""
    showing_stale = False
    inbox_messages = []
    cursor = inbox_api.paging.decode(cursor) if cursor else {}
    next_cursor = dict(cursor)
    shown, _hidden = _connectable(retry=force_refresh)
    account = account.strip() or inbox_api.ALL_ACCOUNTS
    by_key = {item.key: item for item in shown}
    if account != inbox_api.ALL_ACCOUNTS and account not in by_key:
        # A remembered account that is no longer configured, or cannot connect: show every account instead.
        account = inbox_api.ALL_ACCOUNTS

    try:
        if account == inbox_api.ALL_ACCOUNTS:
            listing = inbox_api.list_all_inbox_messages(
                limit=limit, force_refresh=force_refresh, folder=folder, cursor=cursor
            )
            inbox_messages, showing_stale, next_cursor = listing.messages, listing.showing_stale, listing.cursor
            busy_message = " ".join(listing.busy)
        else:
            inbox_messages = inbox_api.list_inbox_messages(
                limit=limit, force_refresh=force_refresh, folder=folder, account=account, cursor=cursor
            )
            start = inbox_api.paging.position(cursor, by_key[account])
            if start is not None:
                inbox_api.paging.advance(next_cursor, by_key[account], start, inbox_messages, inbox_messages, limit)
    except inbox_api.InboxBusy as exc:
        # Reads are held back (the provider asked to wait): show the list as last read, with a banner.
        busy_message, showing_stale = str(exc), exc.stale is not None
        inbox_messages = exc.stale or []
    except inbox_api.InboxError as exc:
        inbox_api.logger.warning("Inbox fragment could not be loaded: %s", exc)
        error_message = inbox_api.INBOX_CONFIG_ERROR_MESSAGE
    except Exception:
        inbox_api.logger.exception("Unexpected error refreshing inbox fragment.")
        error_message = inbox_api.INBOX_UNEXPECTED_ERROR_MESSAGE
    # After the read, which recorded whether each account connected.
    accounts, hidden = _connectable()
    return {
        "inbox_accounts": accounts,
        "hidden_accounts": hidden,
        "selected_account": account,
        "inbox_messages": inbox_messages,
        "error_message": error_message,
        "busy_message": busy_message,
        "showing_stale": showing_stale,
        "limit": limit,
        "folder": folder,
        # Retry a failed page with its original cursor.
        "older_cursor": inbox_api.paging.encode(cursor if error_message else next_cursor),
        "has_older": inbox_api.paging.has_more(next_cursor),
    }


def _connectable(*, retry: bool = False) -> tuple[list, list]:
    """``(shown, hidden)`` inbox accounts (``connectable_accounts``); ``([], [])`` when they cannot be listed."""
    try:
        return inbox_api.connectable_accounts(retry=retry)
    except Exception:
        inbox_api.logger.exception("Could not list the inbox accounts.")
        return [], []


def reply_senders(msg) -> dict:
    """The From choices of the reply form, and the one it starts with."""
    try:
        identities = inbox_api.send_identities()
    except Exception:
        inbox_api.logger.exception("Could not list the reply senders.")
        identities = []
    selected = inbox_api.default_identity_for(identities, msg.get("account_address", ""))
    return {
        "senders": identities,
        "selected_sender": selected.key if selected else inbox_api.DEFAULT_SENDER,
        "from_address": selected.label if selected else EmailServiceConfig.load().source_address,
    }


def reply_fields(params, msg, reply_subject) -> dict:
    return {
        "reply_body": params.get("reply_body", "").strip(),
        "subject": params.get("subject", reply_subject).strip(),
        "to_email": params.get("to_email", msg["from_email"]).strip(),
        "cc_email": params.get("cc_email", "").strip(),
        "sender": params.get("sender", inbox_api.DEFAULT_SENDER).strip() or inbox_api.DEFAULT_SENDER,
    }


def send_quoted_reply(msg, fields) -> str:
    return inbox_api.send_reply(
        to_email=fields["to_email"],
        subject=fields["subject"],
        reply_body=fields["reply_body"],
        in_reply_to=msg.get("message_id", ""),
        references=build_reply_references(msg),
        original_from=build_original_from(msg),
        original_date=msg.get("date", ""),
        quoted_text=msg.get("text", ""),
        cc_email=fields["cc_email"],
        sender=fields["sender"],
    )
