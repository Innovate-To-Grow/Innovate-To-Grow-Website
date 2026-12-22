"""Inbox list admin views."""

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import reverse

from apps.core.utils.access import user_can_access_app

from . import services as inbox_api
from .helpers import inbox_account_summary, parse_account, parse_folder, parse_limit
from .workflows import mailbox_page

# While the inbox page is open and visible it reloads its list this often (from the poller's snapshot and the
# container cache, so it seldom connects to a mailbox).
AUTO_REFRESH_SECONDS = 60
FULL_TEMPLATE = "admin/mail/inbox/detail/_inbox_full_body.html"
# "Load older" (``?older=1&cursor=``): only the next page of rows and its own "Load older" footer.
OLDER_TEMPLATE = "admin/mail/inbox/list/_inbox_older.html"


def inbox_list_view(request):
    """Render the inbox shell instantly; JS fetches content asynchronously."""
    # A plain Admin check, in case the URL is ever mounted without ``admin_view``.
    if not user_can_access_app(request.user, "mail"):
        raise PermissionDenied("You do not have permission to access the mail inbox.")
    context = {
        **admin.site.each_context(request),
        "title": "Inbox",
        "fragment_url": reverse("admin:mail_inbox_fragment"),
    }
    return TemplateResponse(request, "admin/mail/inbox/list/list.html", context)


def inbox_fragment_view(request):
    """Return HTML partial for inbox list and config stats.

    ``?account=all`` (the default) merges the newest messages of every account that connects; an account key shows
    that one. Accounts that could not connect recently are left out of both and named in a note; Refresh
    (``?refresh=1``) tries every account again. ``?older=1&cursor=<token>`` returns the page after the one the
    cursor ends (``services.inbox.paging``). The accounts' states are loaded once for the whole request.
    """
    if not user_can_access_app(request.user, "mail"):
        raise PermissionDenied("You do not have permission to access the mail inbox.")
    older = request.GET.get("older") == "1"
    context = _fragment_context(request, older=older)
    return TemplateResponse(request, OLDER_TEMPLATE if older else FULL_TEMPLATE, context)


def _fragment_context(request, *, older: bool) -> dict:
    page = mailbox_page(
        limit=parse_limit(request),
        folder=parse_folder(request),
        account=parse_account(request, default=inbox_api.ALL_ACCOUNTS),
        cursor=request.GET.get("cursor") if older else None,
        force_refresh=request.GET.get("refresh") == "1",
    )
    accounts, account = page["inbox_accounts"], page["selected_account"]
    hidden = page.pop("hidden_accounts")
    hidden_message = ""
    if hidden:
        hidden_message = (
            f"Not shown because they could not connect: {', '.join(item.address for item in hidden)}. "
            "They are tried again automatically, or now with Refresh."
        )
    return {
        **page,
        "inbox_account": inbox_account_summary(accounts, account),
        "all_accounts": inbox_api.ALL_ACCOUNTS,
        "show_account_column": account == inbox_api.ALL_ACCOUNTS and len(accounts) > 1,
        "hidden_message": hidden_message,
        "auto_refresh_seconds": AUTO_REFRESH_SECONDS,
        "limit_choices": inbox_api.INBOX_LIMIT_CHOICES,
        "older_page": older,
    }
