"""``POST /mcp/oauth/token`` and ``POST /mcp/oauth/revoke``: the machine-to-machine endpoints of the OAuth server.

Plain Django views, not DRF: DRF's default JWT authentication would try to read any ``Authorization: Bearer`` header
as a site JWT and answer with the wrong 401. Clients post no cookies, so CSRF does not apply. Bodies are form-encoded
per RFC 6749; a JSON body is accepted too because some clients send one.
"""

import json

from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ..services.oauth import tokens
from ..services.oauth.errors import OAuthError

GRANTS = {"authorization_code": tokens.exchange_code, "refresh_token": tokens.refresh}


def _body(request) -> dict:
    if request.content_type == "application/json":
        try:
            data = json.loads(request.body or b"{}")
        except (ValueError, UnicodeDecodeError) as exc:
            raise OAuthError("invalid_request", "The request body is not valid JSON.") from exc
        if not isinstance(data, dict):
            raise OAuthError("invalid_request", "The request body must be a JSON object.")
        return {key: value for key, value in data.items() if isinstance(value, str)}
    return request.POST.dict()


def _no_store(response):
    response["Cache-Control"] = "no-store"
    response["Pragma"] = "no-cache"
    return response


def _error(exc: OAuthError):
    return _no_store(JsonResponse(exc.as_dict(), status=400))


@method_decorator(csrf_exempt, name="dispatch")
class TokenView(View):
    rate_limit_scope = "mcp"
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        try:
            data = _body(request)
            grant_type = data.get("grant_type")
            if not grant_type:
                raise OAuthError("invalid_request", "Missing parameter: grant_type.")
            if grant_type not in GRANTS:
                raise OAuthError("unsupported_grant_type", "Use authorization_code or refresh_token.")
            payload = GRANTS[grant_type](data)
        except OAuthError as exc:
            return _error(exc)
        return _no_store(JsonResponse(payload))


@method_decorator(csrf_exempt, name="dispatch")
class RevokeView(View):
    rate_limit_scope = "mcp"
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        try:
            tokens.revoke(_body(request))
        except OAuthError as exc:
            return _error(exc)
        return _no_store(JsonResponse({}))
