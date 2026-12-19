"""Temporary uploads of file questions: ``POST dynamic-forms/<slug>/uploads/`` (multipart) and removing one."""

from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.authn.security import SoftJWTAuthentication
from apps.dynamic_forms.serializers import UploadSerializer
from apps.dynamic_forms.services.submissions.common.gate import find_form, require_access, require_open
from apps.dynamic_forms.services.submissions.common.principal import principal_for_request
from apps.dynamic_forms.services.uploads import create_upload, delete_upload
from apps.dynamic_forms.services.uploads.intake.limits import check_request_size

from .base import FormApiView, validated


class FormSessionView(FormApiView):
    """Establish the guest cookie before parallel uploads or verification requests bind to it."""

    rate_limit_scope = "public-write"
    authentication_classes = [SoftJWTAuthentication]
    permission_classes = [AllowAny]

    def post(self, request, slug):
        form = find_form(slug)
        require_open(form)
        # Resolve a stale cookie before deriving a principal from the session key.
        request.session.keys()
        require_access(form, principal_for_request(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


class FormUploadsView(FormApiView):
    """``multipart {version_id, field_id, file}`` -> 201 ``{"id", "name", "size", "content_type", "expires_at",
    "scan_status"}``. The upload belongs to the member, or to the guest's browser session."""

    rate_limit_scope = "public-write"
    authentication_classes = [SoftJWTAuthentication]
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, slug):
        check_request_size(request.META.get("CONTENT_LENGTH"))
        data = validated(UploadSerializer, request.data)
        body = create_upload(
            request, slug, version_id=data["version_id"], field_id=data["field_id"], file=request.FILES.get("file")
        )
        return Response(body, status=status.HTTP_201_CREATED)


class FormUploadDetailView(FormApiView):
    """``DELETE dynamic-forms/<slug>/uploads/<id>/``: the caller's own temporary upload only (404 else)."""

    rate_limit_scope = "public-write"
    authentication_classes = [SoftJWTAuthentication]
    permission_classes = [AllowAny]

    def delete(self, request, slug, upload_id):
        delete_upload(request, slug, upload_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
