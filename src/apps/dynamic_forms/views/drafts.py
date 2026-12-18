"""``GET|PUT|DELETE dynamic-forms/<slug>/draft/``: the signed-in member's saved progress on a form."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.dynamic_forms.serializers import SaveDraftSerializer
from apps.dynamic_forms.services.submissions.flows.drafts import delete_draft, get_draft, save_draft

from .base import FormApiView, validated


class FormDraftView(FormApiView):
    rate_limit_scope = {"GET": "member-read", "*": "member-write"}
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        return Response(get_draft(request, slug))

    def put(self, request, slug):
        return Response(save_draft(request, slug, validated(SaveDraftSerializer, request.data)))

    def delete(self, request, slug):
        delete_draft(request, slug)
        return Response(status=status.HTTP_204_NO_CONTENT)
