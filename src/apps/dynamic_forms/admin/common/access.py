"""Per-form capability checks for the dynamic forms admin pages (``apps.dynamic_forms.access`` is the source).

Every Admin may list forms, create them and read their question design; everything else needs a grant on the form.
Capabilities are read once per form and request (the change page asks for several of them).
"""

from django.core.exceptions import PermissionDenied

from ...access import can_use_forms_admin, form_capabilities

_CACHE_ATTR = "_dynamic_form_capabilities"

DENIED_MESSAGE = "You do not have permission to do this on this form. Ask someone who manages its access."


def capabilities(request, form) -> frozenset:
    """The requesting user's capabilities on ``form`` (empty for an unsaved form or a non-Admin)."""
    if form is None or getattr(form, "pk", None) is None:
        return frozenset()
    cache = request.__dict__.setdefault(_CACHE_ATTR, {})
    if form.pk not in cache:
        cache[form.pk] = form_capabilities(request.user, form)
    return cache[form.pk]


def has(request, form, capability: str) -> bool:
    return capability in capabilities(request, form)


def require(request, form, capability: str) -> None:
    """Raise ``PermissionDenied`` unless the user holds ``capability`` on ``form``."""
    if not has(request, form, capability):
        raise PermissionDenied(DENIED_MESSAGE)


def require_admin(request) -> None:
    if not can_use_forms_admin(request.user):
        raise PermissionDenied


def forget(request) -> None:
    """Drop the cached capabilities (after the request changed grants)."""
    request.__dict__.pop(_CACHE_ATTR, None)
