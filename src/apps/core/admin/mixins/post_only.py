"""POST-only guard for Unfold detail actions that change state or make paid calls.

Unfold routes a detail action for any method, so a plain GET (a link, a prefetch, a cross-site navigation with a
``SameSite=Lax`` cookie) would otherwise act. A GET here only shows a confirmation page whose form POSTs back to the
same URL with the CSRF token; the POST (checked by ``CsrfViewMiddleware``) is the only thing that runs the action.
"""

from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed
from django.template.response import TemplateResponse

TEMPLATE = "admin/core/confirmation/confirm_post_action.html"


def post_only_action(*, title, message, button="Confirm"):
    """Wrap ``method(self, request, object_id)`` so only a POST runs it; a GET renders the confirmation form."""

    def decorator(method):
        @wraps(method)
        def wrapper(self, request, object_id, *args, **kwargs):
            if request.method == "POST":
                return method(self, request, object_id, *args, **kwargs)
            if request.method not in ("GET", "HEAD"):
                return HttpResponseNotAllowed(["GET", "HEAD", "POST"])
            obj = self.get_object(request, object_id)
            if obj is None or not self.has_change_permission(request, obj):
                raise PermissionDenied
            context = {
                **self.admin_site.each_context(request),
                "title": title,
                "message": message,
                "object_label": str(obj),
                "button": button,
                "cancel_url": request.build_absolute_uri(request.path.rsplit("/", 2)[0] + "/change/"),
            }
            return TemplateResponse(request, TEMPLATE, context)

        return wrapper

    return decorator
