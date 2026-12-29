"""Browser entry points for steps requiring a signed-in human."""

from django.urls import NoReverseMatch, Resolver404, resolve, reverse

from ...oauth.urls import issuer
from ..inventory.policies import HANDOFFS, HUMAN_ROUTES

BROWSER_STEPS = {
    "admin-send-verification-challenge": ("admin-login", "Sign in and choose the verification option in the browser."),
    "login": ("admin-login", "Sign in using the browser form."),
    "logout": ("admin:index", "Use Log out in the signed-in Admin menu."),
    "password_change_done": (
        "admin:password_change",
        "Finish the signed-in password change to reach its confirmation.",
    ),
    "authn_member_impersonate": (
        "admin:authn_member_change",
        "Open this member in signed-in Admin and choose Impersonate to complete the session handoff.",
    ),
    "mcp_server_mcpconnection_connect_client": (
        "admin:mcp_server_connect",
        "Follow the client setup instructions, then complete OAuth consent while signed in.",
    ),
}


def _browser_url(name, obj):
    route = "admin:" + name if name != "admin-login" else name
    route, instruction = BROWSER_STEPS.get(name, (route, None))
    for args in ([], [obj.pk]) if obj is not None else ([],):
        try:
            return issuer() + reverse(route, args=args), instruction
        except NoReverseMatch:
            continue
    return None, instruction


def view_on_site_step(model_admin, obj):
    """Hand off the same-origin framework URL that Admin offers for a record."""
    if obj is None or not (path := model_admin.get_view_on_site_url(obj)):
        return None
    try:
        if resolve(path).view_name != "admin:view_on_site":
            return None
    except Resolver404:
        return None
    return {
        "page": "view_on_site",
        "reason": HANDOFFS["session"],
        "browser_url": issuer() + path,
        "instruction": "Open the public page from a signed-in Admin browser.",
    }


def continuations(routes, obj=None):
    for name in sorted(set(routes) & HUMAN_ROUTES.keys()):
        kind = HUMAN_ROUTES[name]
        result = {"page": name, "reason": HANDOFFS[kind]}
        if kind in {"identity", "oauth", "session", "credentials", "control"}:
            url, instruction = _browser_url(name, obj)
            if url:
                result["browser_url"] = url
            if instruction:
                result["instruction"] = instruction
        yield result
