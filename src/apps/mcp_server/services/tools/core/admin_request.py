"""Driving a registered ModelAdmin from a tool: the request it sees, the messages it emits, its permission checks.

A tool never goes through the admin's views (those add the typed confirmation page, redirects and templates); it
calls the same hooks a view calls (``get_form``, ``save_form``, ``save_model``, ``save_related``, ``log_*``,
actions) with a request built here. That request carries the connection's owner as ``user``, a POST of exactly the
submitted data, an unsaved session and a message store whose messages are returned to the AI.
"""

from urllib.parse import urlsplit

from django.contrib import admin
from django.contrib.messages.storage.base import BaseStorage
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.http import HttpRequest, QueryDict
from django.utils.datastructures import MultiValueDict

from apps.mcp_server.services.oauth.urls import issuer

from .base import PermissionDeniedError, ToolError


class CollectingMessages(BaseStorage):
    """A message store that keeps what the admin says (``message_user``, ``messages.warning``) for the result."""

    def __init__(self, request, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.collected = []

    def _get(self, *args, **kwargs):
        return [], True

    def _store(self, messages, response, *args, **kwargs):
        return []

    def add(self, level, message, extra_tags=""):
        self.collected.append({"level": _LEVELS.get(level, "info"), "message": str(message)})


_LEVELS = {10: "debug", 20: "info", 25: "success", 30: "warning", 40: "error"}


def build_admin_request(ctx, *, method: str = "POST", data: dict | QueryDict | None = None, path: str = "/admin/"):
    """A request for ModelAdmin hooks, acting as the connection's owner. ``data`` becomes ``request.POST``
    (lists become multi-valued keys)."""
    request = HttpRequest()
    request.method = method
    request.user = ctx.user
    request.path = request.path_info = path
    host = urlsplit(issuer())
    request.META = {
        # AdminSite.each_context() reads it: an action that renders its own page must fail cleanly, not with KeyError.
        "SCRIPT_NAME": "",
        "REMOTE_ADDR": ctx.client_ip or "127.0.0.1",
        "HTTP_HOST": host.netloc,
        "SERVER_NAME": host.hostname or "localhost",
        "SERVER_PORT": str(host.port or (443 if host.scheme == "https" else 80)),
        "wsgi.url_scheme": host.scheme,
        "HTTP_USER_AGENT": "I2G MCP",
    }
    if host.scheme == "https":
        request.META["HTTP_X_FORWARDED_PROTO"] = "https"
    request.POST = _querydict(data)
    request.GET = QueryDict(mutable=True)
    request.FILES = MultiValueDict()
    request.session = SessionStore()
    request._messages = CollectingMessages(request)
    # Hooks can offer personal recovery links to a signed-in browser. They must never enter a tool result.
    request.allow_private_links = False
    request.mcp_context = ctx
    return request


def collected_messages(request) -> list[dict]:
    storage = getattr(request, "_messages", None)
    return list(getattr(storage, "collected", []))


def _querydict(data) -> QueryDict:
    if isinstance(data, QueryDict):
        return data
    query = QueryDict(mutable=True)
    for key, value in (data or {}).items():
        if isinstance(value, list | tuple):
            query.setlist(key, [str(item) for item in value])
        elif value is not None:
            query[key] = str(value)
    return query


def model_admin_for(model):
    """The registered ModelAdmin of ``model``, or ToolError when the admin does not manage it."""
    model_admin = admin.site._registry.get(model)
    if model_admin is None:
        raise ToolError(f"{model._meta.label} is not managed in I2G Admin.")
    return model_admin


def require_permission(model_admin, request, permission: str, obj=None) -> None:
    """Refuse unless the owner may ``permission`` (view / add / change / delete) in this admin, as in the UI."""
    checks = {
        "view": lambda: model_admin.has_view_or_change_permission(request, obj),
        "add": lambda: model_admin.has_add_permission(request),
        "change": lambda: model_admin.has_change_permission(request, obj),
        "delete": lambda: model_admin.has_delete_permission(request, obj),
    }
    if not checks[permission]():
        label = model_admin.model._meta.verbose_name
        raise PermissionDeniedError(f"I2G Admin does not allow you to {permission} this {label}.")
