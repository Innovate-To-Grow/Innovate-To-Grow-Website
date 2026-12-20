"""``GET dynamic-forms/<slug>/``: the public definition of a published form (cacheable, same for everyone)."""

from rest_framework.permissions import AllowAny

from apps.core.utils.http_cache import public_json_response
from apps.dynamic_forms.services.submissions.flows.definition import form_definition

from .base import FormApiView

# Short public caching: closing or republishing a form shows within seconds (the server re-checks on submit anyway).
DEFINITION_MAX_AGE = 15


class FormDefinitionView(FormApiView):
    rate_limit_scope = "public-read"
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, slug):
        # Unknown query parameters (the SPA's ``?fresh=`` cache-buster) are ignored.
        return public_json_response(
            request,
            form_definition(slug),
            max_age=DEFINITION_MAX_AGE,
            stale_while_revalidate=DEFINITION_MAX_AGE,
        )
