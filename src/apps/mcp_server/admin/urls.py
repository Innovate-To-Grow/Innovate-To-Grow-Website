"""Custom pages of the MCP admin, added to the admin site's URLs (as ``apps.core.apps`` does for its pages).

"Connect an AI client" is the page staff use to set a client up: the MCP URL and each client's steps. Staff never
create a secret there; every client signs in with OAuth on the consent page.
"""

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import path, reverse

from apps.core.utils.access import user_is_admin
from apps.mcp_server.services.oauth.urls import resource_url

from .connect_clients import clients_for

CONNECT_PAGE = "mcp_server_connect"


def connect_view(request):
    if not user_is_admin(request.user):
        raise PermissionDenied
    url = resource_url()
    context = {
        **admin.site.each_context(request),
        "title": "Connect an AI client",
        "mcp_url": url,
        "clients": clients_for(url),
        "connections_url": reverse("admin:mcp_server_mcpconnection_changelist"),
        "approvals_url": reverse("admin:mcp_server_mcpapproval_changelist"),
        "call_log_url": reverse("admin:mcp_server_mcpcalllog_changelist"),
    }
    return TemplateResponse(request, "admin/mcp_server/connect.html", context)


def get_mcp_admin_urls(admin_site=None):
    site = admin_site or admin.site
    from ..services.operations.files.download import download_view
    from ..services.operations.site.cms import preview_link

    return [
        path("mcp_server/connect/", site.admin_view(connect_view), name=CONNECT_PAGE),
        path("mcp_server/preview/<uuid:call_id>/", site.admin_view(preview_link), name="mcp_server_preview"),
        path("mcp_server/download/<uuid:call_id>/", site.admin_view(download_view), name="mcp_server_download"),
    ]


def patch_admin_urls() -> None:
    """Put the MCP pages before the admin's own URLs (once, however often ``ready()`` runs)."""
    if getattr(admin.AdminSite, "_mcp_server_urls_patched", False):
        return
    original_get_urls = admin.AdminSite.get_urls

    def patched_get_urls(site_self):
        return get_mcp_admin_urls(site_self) + original_get_urls(site_self)

    admin.AdminSite.get_urls = patched_get_urls
    admin.AdminSite._mcp_server_urls_patched = True
