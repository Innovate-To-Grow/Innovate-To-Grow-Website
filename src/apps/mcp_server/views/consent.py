"""``/mcp/oauth/consent/<id>``: an Admin signs in and decides whether an AI client may act as them, and for how long.

The page answers one stored, already validated authorization request, so the form can only approve exactly what
``/authorize`` checked. The answer goes back to the client through a 200 "continue" page rather than a 302: the site's
CSP ``form-action`` would block a form POST that redirects to claude.ai or to a loopback port.
"""

from urllib.parse import urlsplit

from django import forms
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from apps.core.utils.access import user_is_admin
from apps.core.utils.client_ip import client_ip

from ..models import McpAuthorizationRequest, McpConnection
from ..services.oauth.grants import (
    DEFAULT_DURATION,
    DURATIONS,
    approve,
    default_connection_name,
    replaced_connections,
)
from ..services.oauth.redirects import callback_url
from ..services.tools import all_tools
from .authorize import error_page

ADMIN_LOGIN_URL = "/admin/login/"
CONSENT_TEMPLATE = "mcp_server/oauth/consent.html"
CONTINUE_TEMPLATE = "mcp_server/oauth/continue.html"


class ConsentForm(forms.Form):
    name = forms.CharField(label="Connection name", max_length=120)
    # Read only unless the Admin picks more (A-S4): edits and destructive calls are a deliberate choice.
    access_level = forms.ChoiceField(
        label="Access level", choices=McpConnection.AccessLevel.choices, initial=McpConnection.AccessLevel.READ
    )
    allow_delivery = forms.BooleanField(
        required=False,
        label="Allow email and SMS campaign sends, ticket and test emails, and registration sheet sync (requires full "
        "access).",
    )
    allow_sheet_sync = forms.BooleanField(
        required=False,
        label="Allow Google Sheet syncs (member sheet, project schedule, past projects) and safe background job "
        "retries (requires full access).",
    )
    duration = forms.ChoiceField(
        label="Allow for", choices=[(key, label) for key, (label, _) in DURATIONS.items()], initial=DEFAULT_DURATION
    )

    def clean(self):
        data = super().clean()
        if data.get("allow_delivery") and data.get("access_level") != McpConnection.AccessLevel.FULL:
            self.add_error("allow_delivery", "Choose full access or uncheck this option.")
        if data.get("allow_sheet_sync") and data.get("access_level") != McpConnection.AccessLevel.FULL:
            self.add_error("allow_sheet_sync", "Choose full access or uncheck this option.")
        return data


@method_decorator(never_cache, name="dispatch")
class ConsentView(View):
    rate_limit_scope = "mcp"
    http_method_names = ["get", "post", "head", "options"]

    def dispatch(self, request, *args, **kwargs):
        if not user_is_admin(request.user):
            return redirect_to_login(request.get_full_path(), login_url=ADMIN_LOGIN_URL)
        self.authorization = get_object_or_404(McpAuthorizationRequest, pk=kwargs["pk"])
        if self.authorization.completed_at is not None or self.authorization.is_expired:
            return error_page(request, "This authorization request has expired or was already answered.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        form = ConsentForm(initial={"name": default_connection_name(self.authorization.client_name)})
        return self._render(request, form)

    def post(self, request, *args, **kwargs):
        authorization = self.authorization
        deny = request.POST.get("decision") != "approve"
        form = ConsentForm(request.POST)
        if not deny and not form.is_valid():
            return self._render(request, form, status=400)
        if not authorization.try_complete():
            return error_page(request, "This authorization request has expired or was already answered.")
        if deny:
            params = {"error": "access_denied", "error_description": "The Admin denied the request."}
        else:
            code = approve(
                authorization,
                request.user,
                ip=client_ip(request),
                user_agent=request.META.get("HTTP_USER_AGENT", ""),
                **form.cleaned_data,
            )
            params = {"code": code}
        url = callback_url(authorization.redirect_uri, {**params, "state": authorization.state})
        response = render(request, CONTINUE_TEMPLATE, {"url": url, "client_name": authorization.client_name})
        response["Referrer-Policy"] = "no-referrer"
        return response

    def _render(self, request, form, *, status=200):
        authorization = self.authorization
        client_host = urlsplit(authorization.client_id).netloc
        redirect_host = urlsplit(authorization.redirect_uri).netloc
        context = {
            "form": form,
            "authorization": authorization,
            "client_host": client_host,
            "redirect_host": redirect_host,
            "admin_account": request.user.get_primary_email() or request.user.get_full_name(),
            "replaces": list(replaced_connections(request.user, authorization)),
            "tools": all_tools(),
        }
        return render(request, CONSENT_TEMPLATE, context, status=status)
