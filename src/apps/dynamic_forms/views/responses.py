"""Submitting a response (guests too) and a member's own response (``GET|PUT``)."""

from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.authn.security import SoftJWTAuthentication
from apps.dynamic_forms.serializers import SubmitResponseSerializer, UpdateResponseSerializer
from apps.dynamic_forms.services.submissions.flows.editing import own_response_body, update_own_response
from apps.dynamic_forms.services.submissions.flows.submit import submit_response

from .base import FormApiView, validated


class FormResponsesView(FormApiView):
    """``POST dynamic-forms/<slug>/responses/``: a valid token identifies the member; anyone else is a guest
    (bound to the browser session)."""

    rate_limit_scope = "public-write"
    authentication_classes = [SoftJWTAuthentication]
    permission_classes = [AllowAny]

    def post(self, request, slug):
        body, status_code = submit_response(request, slug, validated(SubmitResponseSerializer, request.data))
        return Response(body, status=status_code)


class OwnResponseView(FormApiView):
    """``GET|PUT dynamic-forms/<slug>/responses/<id>/``: the member the response is linked to only (404 else)."""

    rate_limit_scope = {"GET": "member-read", "*": "member-write"}
    permission_classes = [IsAuthenticated]

    def get(self, request, slug, response_id):
        return Response(own_response_body(request, slug, response_id))

    def put(self, request, slug, response_id):
        data = validated(UpdateResponseSerializer, request.data)
        body, status_code = update_own_response(request, slug, response_id, data)
        return Response(body, status=status_code)
