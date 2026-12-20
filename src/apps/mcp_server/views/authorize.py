"""``GET /mcp/oauth/authorize``: validate a client's authorization request and hand it to the consent page.

The client and its redirect URI are checked first; a bad one gets an error page here and never a redirect (that would
make us an open redirector). Any later problem goes back to the client's redirect URI with ``error`` and ``iss``.
A good request is stored and the browser goes to the short consent URL, which handles sign-in.
"""

from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from ..services.oauth.errors import OAuthError, UntrustedRequestError
from ..services.oauth.grants import create_request, resolve_client
from ..services.oauth.redirects import callback_url

ERROR_TEMPLATE = "mcp_server/oauth/error.html"


def error_page(request, message: str, *, status: int = 400):
    return render(request, ERROR_TEMPLATE, {"message": message}, status=status)


@method_decorator(never_cache, name="dispatch")
class AuthorizeView(View):
    rate_limit_scope = "mcp"
    http_method_names = ["get", "head", "options"]

    def get(self, request, *args, **kwargs):
        params = request.GET
        try:
            client, redirect_uri = resolve_client(params)
        except UntrustedRequestError as exc:
            return error_page(request, exc.public_message)
        try:
            authorization = create_request(params, client, redirect_uri)
        except OAuthError as exc:
            error = {**exc.as_dict(), "state": params.get("state") or ""}
            return HttpResponseRedirect(callback_url(redirect_uri, error))
        return HttpResponseRedirect(reverse("mcp_server:consent", args=[authorization.pk]))
