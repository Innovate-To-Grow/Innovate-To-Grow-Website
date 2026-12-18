"""Account step-up for ordinary profile edits: send a code to a verified contact, check it, then edit with the grant.

The code goes to a contact the member picks among their own VERIFIED emails and US phones (masked in every answer);
a correct code returns a short-lived grant secret once; the edit names the grant and the values it showed the member.
"""

from collections.abc import Mapping

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authn.constants import VERIFICATION_INVALID
from apps.authn.security.throttles import (
    EmailCodeUserRequestThrottle,
    EmailCodeVerifyThrottle,
    PhoneCodeRequestThrottle,
)
from apps.authn.security.tokens import access_session_id
from apps.authn.serializers import ProfileSerializer
from apps.authn.serializers.account.step_up import StepUpContactSerializer, StepUpVerifySerializer
from apps.authn.services import (
    AuthChallengeInvalid,
    AuthChallengeThrottled,
    PhoneVerificationInvalid,
    PhoneVerificationThrottled,
)
from apps.authn.services.account import (
    ProfileConflict,
    ProfileUpdateInvalid,
    StepUpContactError,
    StepUpRequired,
    apply_verified_profile_update,
    request_step_up_code,
    resolve_step_up_target,
    verify_step_up_code,
)
from apps.authn.services.account.step_up import CONTACT_INVALID
from apps.authn.services.send_verification import OP_ACCOUNT_UPDATE_REQUEST_CODE, fingerprint_payload, guarded_send
from apps.authn.services.send_verification.rules.constants import EMAIL_CHANNEL, KIND_PHONE, SMS_CHANNEL

from ..shared.responses import challenge_error_response, read_body_string

STEP_UP_REQUIRED = "Confirm your identity to update your account."
PROFILE_CONFLICT = "Your account information changed. Review the current values and try again."


def _contact_error(_exc: StepUpContactError) -> Response:
    # The service raises only CONTACT_INVALID; answer with the constant, never the exception text.
    return Response({"detail": CONTACT_INVALID, "code": "step_up_contact_invalid"}, status=status.HTTP_400_BAD_REQUEST)


def _no_store(response: Response) -> Response:
    response["Cache-Control"] = "no-store"
    return response


class ProfileStepUpRequestCodeView(APIView):
    rate_limit_scope = "auth-code-send"
    permission_classes = [IsAuthenticated]
    # The channel is the contact the member picks, so both per-member send caps apply (as for change password).
    throttle_classes = [EmailCodeUserRequestThrottle, PhoneCodeRequestThrottle]

    def post(self, request):
        serializer = StepUpContactSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        kind = serializer.validated_data["contact_kind"]
        contact_id = serializer.validated_data["contact_id"]
        try:
            target = resolve_step_up_target(request.user, contact_kind=kind, contact_id=contact_id)
        except StepUpContactError as exc:
            return _contact_error(exc)

        def perform():
            try:
                sent = request_step_up_code(member=request.user, contact_kind=kind, contact_id=contact_id)
            except StepUpContactError as exc:
                return {"detail": str(exc), "code": "step_up_contact_invalid"}, status.HTTP_400_BAD_REQUEST
            return {"detail": "Verification code sent.", **sent}, status.HTTP_200_OK

        return guarded_send(
            request,
            operation=OP_ACCOUNT_UPDATE_REQUEST_CODE,
            destination_kind=target.kind,
            destination_normalized=target.destination,
            fingerprint=fingerprint_payload({"destination": target.destination, "kind": target.kind}),
            channel=SMS_CHANNEL if target.kind == KIND_PHONE else EMAIL_CHANNEL,
            perform=perform,
        )


class ProfileStepUpVerifyCodeView(APIView):
    rate_limit_scope = "auth-code-verify"
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmailCodeVerifyThrottle]

    def post(self, request):
        serializer = StepUpVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data
        try:
            secret, expires_at = verify_step_up_code(
                member=request.user,
                session_id=access_session_id(request),
                contact_kind=data["contact_kind"],
                contact_id=data["contact_id"],
                challenge_id=data["challenge_id"],
                code=data["code"],
            )
        except StepUpContactError as exc:
            return _contact_error(exc)
        except (AuthChallengeInvalid, PhoneVerificationInvalid):
            payload = {"detail": VERIFICATION_INVALID, "code": "verification_invalid"}
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)
        except (AuthChallengeThrottled, PhoneVerificationThrottled) as exc:
            return challenge_error_response(exc)
        payload = {"detail": "Identity confirmed.", "grant": secret, "expires_at": expires_at.isoformat()}
        return _no_store(Response(payload, status=status.HTTP_200_OK))


class VerifiedProfileUpdateView(APIView):
    rate_limit_scope = "member-write"
    permission_classes = [IsAuthenticated]

    def patch(self, request):
        data = request.data if isinstance(request.data, Mapping) else {}
        try:
            member = apply_verified_profile_update(
                member=request.user,
                session_id=access_session_id(request),
                secret=read_body_string(request, "grant"),
                changes=data.get("changes"),
                expected=data.get("expected"),
            )
        except StepUpRequired:
            payload = {"detail": STEP_UP_REQUIRED, "code": "step_up_required"}
            return _no_store(Response(payload, status=status.HTTP_403_FORBIDDEN))
        except ProfileUpdateInvalid as exc:
            return _no_store(Response(exc.errors, status=status.HTTP_400_BAD_REQUEST))
        except ProfileConflict as exc:
            payload = {"detail": PROFILE_CONFLICT, "code": "profile_conflict", "current": exc.current}
            return _no_store(Response(payload, status=status.HTTP_409_CONFLICT))
        return _no_store(Response(ProfileSerializer(instance=member).data, status=status.HTTP_200_OK))
