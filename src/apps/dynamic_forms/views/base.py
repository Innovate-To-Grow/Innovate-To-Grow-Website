"""The shared base of the public and member API views: one error shape and no caching of private answers.

Every refusal renders as ``{"detail", "code"}`` (+ ``field_errors`` / extras): ``FormApiError`` from the services,
malformed bodies as 400 ``invalid_request``, and DRF's own refusals (401, 403, 405, 415, 429) with their DRF code
(``not_authenticated``, ``throttled``, ...). Responses are ``Cache-Control: private, no-store`` unless the view set
its own header (only the public definition does).
"""

from rest_framework import status
from rest_framework.exceptions import APIException, ParseError, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dynamic_forms.services.submissions.common.errors import FormApiError

INVALID_REQUEST_DETAIL = "The request is not valid."
PRIVATE_CACHE_CONTROL = "private, no-store"


class FormApiView(APIView):
    parser_classes = [JSONParser]

    def handle_exception(self, exc):
        if isinstance(exc, FormApiError):
            return Response(exc.payload(), status=exc.status)
        if isinstance(exc, ValidationError):
            body = {"detail": INVALID_REQUEST_DETAIL, "code": "invalid_request", "errors": exc.detail}
            return Response(body, status=status.HTTP_400_BAD_REQUEST)
        if isinstance(exc, ParseError):
            return Response(
                {"detail": INVALID_REQUEST_DETAIL, "code": "invalid_request"}, status=status.HTTP_400_BAD_REQUEST
            )
        response = super().handle_exception(exc)
        if isinstance(exc, APIException) and isinstance(response.data, dict) and "code" not in response.data:
            codes = exc.get_codes()
            response.data["code"] = codes if isinstance(codes, str) else exc.default_code
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if not response.has_header("Cache-Control"):
            response["Cache-Control"] = PRIVATE_CACHE_CONTROL
        return response


def validated(serializer_class, data) -> dict:
    """The validated body (a DRF ``ValidationError`` renders as 400 ``invalid_request``)."""
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data
