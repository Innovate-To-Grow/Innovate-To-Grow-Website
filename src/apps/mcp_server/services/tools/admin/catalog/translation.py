"""Expose the Admin interface's active JavaScript translation catalog."""

from django.contrib import admin

from ...core import Tool, register
from ...core.admin_request import build_admin_request


def javascript_catalog(ctx, arguments):
    request = build_admin_request(ctx, method="GET")
    response = admin.site.i18n_javascript(request)
    return {
        "content_type": response.headers["Content-Type"],
        "javascript": response.content.decode(response.charset),
    }


register(
    Tool(
        "get_admin_javascript_catalog",
        "Read Admin interface translations",
        "Get the same JavaScript translation catalog as the signed-in Admin interface for the current locale.",
        javascript_catalog,
    )
)
