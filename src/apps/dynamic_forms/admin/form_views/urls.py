"""The builder's own admin pages: lifecycle confirmations, duplicate, design export/import, access, delete and the
JSON endpoints the CMS page editor uses (picker options, preview definition).

Every view is wrapped in ``admin_view`` (Admin login + CSRF) and re-checks the user and the per-form capability
inside; state changes happen only on the POST of a confirmation page.
"""

from django.http import Http404
from django.urls import path

from ..common import require_admin
from . import copies, delete, endpoints, grants, lifecycle

INFO = "dynamic_forms_dynamicform"
LIFECYCLE_ROUTES = ("publish", "close", "reopen", "archive", "unarchive")


def form_or_404(model_admin, request, object_id):
    """The form ``object_id`` for an Admin (any Admin may open a form's pages; capabilities are checked after)."""
    require_admin(request)
    form = model_admin.get_object(request, str(object_id))
    if form is None:
        raise Http404("No such dynamic form.")
    return form


class FormViewsMixin:
    def get_urls(self):
        wrap = self.admin_site.admin_view
        custom = [
            path("picker-options/", wrap(self.picker_options_view), name=f"{INFO}_picker_options"),
            path("preview-definition/", wrap(self.preview_definition_view), name=f"{INFO}_preview_definition"),
            path("import/", wrap(self.import_view), name=f"{INFO}_import"),
            path("<uuid:object_id>/duplicate/", wrap(self.duplicate_view), name=f"{INFO}_duplicate"),
            path("<uuid:object_id>/export-design/", wrap(self.export_design_view), name=f"{INFO}_export_design"),
            path("<uuid:object_id>/access/", wrap(self.access_view), name=f"{INFO}_access"),
        ]
        for name in LIFECYCLE_ROUTES:
            view = wrap(self._lifecycle_route(name))
            custom.append(path(f"<uuid:object_id>/{name}/", view, name=f"{INFO}_{name}"))
        return custom + super().get_urls()

    def _lifecycle_route(self, name):
        def view(request, object_id):
            return lifecycle.lifecycle_view(self, request, form_or_404(self, request, object_id), name)

        view.__name__ = f"{name}_view"
        return view

    def picker_options_view(self, request):
        require_admin(request)
        return endpoints.picker_options_response(request)

    def preview_definition_view(self, request):
        require_admin(request)
        return endpoints.preview_definition_response(request)

    def import_view(self, request):
        require_admin(request)
        return copies.import_view(self, request)

    def duplicate_view(self, request, object_id):
        return copies.duplicate_view(self, request, form_or_404(self, request, object_id))

    def export_design_view(self, request, object_id):
        return copies.export_design_view(self, request, form_or_404(self, request, object_id))

    def access_view(self, request, object_id):
        return grants.access_view(self, request, form_or_404(self, request, object_id))

    def delete_view(self, request, object_id, extra_context=None):
        """Replaces Django's delete page: deletion is refused while the form holds responses, files or placements."""
        return delete.delete_view(self, request, form_or_404(self, request, object_id))
