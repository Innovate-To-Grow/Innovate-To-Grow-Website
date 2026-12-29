"""Routes of the MCP server, mounted at the site root (``config/routing/urls.py``).

``/mcp`` and the ``/.well-known/...`` documents have no trailing slash on purpose: clients compare these URLs as
exact strings (the PRM ``resource`` must equal the URL the user pasted), and RFC 8414 / RFC 9728 fix the paths.
"""

from django.urls import path

from .services.operations.files.download import download_export
from .views.authorize import AuthorizeView
from .views.consent import ConsentView
from .views.endpoint import McpEndpointView
from .views.metadata import AuthorizationServerMetadataView, ProtectedResourceMetadataView
from .views.token import RevokeView, TokenView

app_name = "mcp_server"

urlpatterns = [
    path("mcp", McpEndpointView.as_view(), name="endpoint"),
    path("mcp/download/<uuid:call_id>", download_export, name="download"),
    path("mcp/oauth/authorize", AuthorizeView.as_view(), name="authorize"),
    path("mcp/oauth/consent/<uuid:pk>", ConsentView.as_view(), name="consent"),
    path("mcp/oauth/token", TokenView.as_view(), name="token"),
    path("mcp/oauth/revoke", RevokeView.as_view(), name="revoke"),
    path(
        ".well-known/oauth-protected-resource/mcp",
        ProtectedResourceMetadataView.as_view(),
        name="protected-resource-metadata",
    ),
    path(
        ".well-known/oauth-protected-resource",
        ProtectedResourceMetadataView.as_view(),
        name="protected-resource-metadata-root",
    ),
    path(
        ".well-known/oauth-authorization-server",
        AuthorizationServerMetadataView.as_view(),
        name="authorization-server-metadata",
    ),
]
