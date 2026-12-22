"""The discovery documents an MCP client reads before it starts OAuth.

``/.well-known/oauth-protected-resource[/mcp]`` (RFC 9728) says which authorization server guards /mcp;
``/.well-known/oauth-authorization-server`` (RFC 8414) describes that server. Both are built from
``settings.BACKEND_URL`` only, so every request sees byte-identical URLs whatever Host it came in on. There is no
``registration_endpoint``: clients identify themselves with a Client ID Metadata Document instead of registering.
"""

from django.http import JsonResponse
from django.views import View

from ..services.oauth.urls import SCOPE, endpoint, issuer, resource_url


class ProtectedResourceMetadataView(View):
    rate_limit_scope = "mcp"
    http_method_names = ["get", "head", "options"]

    def get(self, request, *args, **kwargs):
        return JsonResponse(
            {
                "resource": resource_url(),
                "authorization_servers": [issuer()],
                "scopes_supported": [SCOPE],
                "bearer_methods_supported": ["header"],
                "resource_name": "I2G Admin",
            }
        )


class AuthorizationServerMetadataView(View):
    rate_limit_scope = "mcp"
    http_method_names = ["get", "head", "options"]

    def get(self, request, *args, **kwargs):
        return JsonResponse(
            {
                "issuer": issuer(),
                "authorization_endpoint": endpoint("/mcp/oauth/authorize"),
                "token_endpoint": endpoint("/mcp/oauth/token"),
                "revocation_endpoint": endpoint("/mcp/oauth/revoke"),
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
                "revocation_endpoint_auth_methods_supported": ["none"],
                "scopes_supported": [SCOPE],
                "client_id_metadata_document_supported": True,
                "authorization_response_iss_parameter_supported": True,
            }
        )
