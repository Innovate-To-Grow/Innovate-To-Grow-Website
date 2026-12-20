"""``GET dynamic-forms/<slug>/me/``: the signed-in member's private view of a form (strict JWT, never cached)."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.dynamic_forms.services.submissions.flows.member import member_context

from .base import FormApiView


class FormMemberContextView(FormApiView):
    rate_limit_scope = "member-read"
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        return Response(member_context(request, slug))
