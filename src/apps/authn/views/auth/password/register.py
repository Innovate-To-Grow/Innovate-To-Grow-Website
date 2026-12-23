"""
Registration view for user signup.
"""

from django.utils.crypto import salted_hmac
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authn.serializers import RegisterSerializer
from apps.authn.services.send_verification import OP_REGISTER, fingerprint_payload, guarded_send
from apps.authn.services.send_verification.rules.constants import EMAIL_CHANNEL, KIND_EMAIL


class RegisterView(APIView):
    """
    API endpoint for user registration.
    Creates or updates an inactive user and sends a verification code.
    """

    rate_limit_scope = "auth-code-send"

    authentication_classes = []
    permission_classes = [AllowAny]
    # No per-IP throttle by design (campus users share one IP): the ALTCHA proof and the per-destination
    # cooldown / hourly cap bound the verification emails this can trigger.

    # noinspection PyMethodMayBeStatic
    def post(self, request):
        serializer = RegisterSerializer(data=request.data, context={"request": request})

        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data["email"]
        response = guarded_send(
            request,
            operation=OP_REGISTER,
            destination_kind=KIND_EMAIL,
            destination_normalized=email,
            fingerprint=fingerprint_payload(
                {
                    "email": email,
                    "first_name": serializer.validated_data.get("first_name", ""),
                    "last_name": serializer.validated_data.get("last_name", ""),
                    "organization": serializer.validated_data.get("organization", ""),
                    "title": serializer.validated_data.get("title", ""),
                    "password_digest": salted_hmac(
                        "send-verification.register.password",
                        serializer.validated_data["_decrypted_password"],
                        algorithm="sha256",
                    ).hexdigest(),
                }
            ),
            channel=EMAIL_CHANNEL,
            perform=_register_payload(serializer),
        )
        # Only the request that ran the registration gets its token; a replayed request (same fingerprint) does
        # not, so the token never sits in the stored send record. Without it the account still activates, with no
        # password (see services/email/challenges/registration_password.py).
        token = getattr(serializer, "registration_token", "")
        if token and response.status_code == status.HTTP_202_ACCEPTED and isinstance(response.data, dict):
            response.data = {**response.data, "registration_token": token}
        return response


def _register_payload(serializer):
    def perform():
        serializer.save()
        return (
            {
                "message": "Registration started. Check your email for a verification code.",
                "next_step": "verify_code",
            },
            status.HTTP_202_ACCEPTED,
        )

    return perform
