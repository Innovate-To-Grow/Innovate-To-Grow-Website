"""Form-scoped codes for typed-in email/phone answers that require verification (guests too, DESIGN 5.7).

A code proves the respondent controls the address or number for THIS form, version, question and respondent only;
it never touches an account. Sends go through ``guarded_send`` (ALTCHA proof, destination cooldown and quotas, SMS
budget) after every business check passed.
"""

from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.authn.security import SoftJWTAuthentication
from apps.authn.security.throttles import (
    EmailCodeUserRequestThrottle,
    EmailCodeVerifyThrottle,
    PhoneCodeRequestThrottle,
    sms_request_throttles,
)
from apps.dynamic_forms.serializers import SendCodeSerializer, VerifyCodeSerializer
from apps.dynamic_forms.services.verification.codes import resolve_target, send_code, verify_code

from .base import FormApiView, validated


class FormCodeSendView(FormApiView):
    """``POST .../verification/send/`` -> 200 ``{"detail", "challenge_id"}`` (or the guard's refusal).

    Throttles follow the question's channel, so they run once the question is known: the per-member email or SMS
    limits (no-ops for guests) and, for SMS only, the per-IP fallback while no SMS daily budget is configured."""

    rate_limit_scope = "auth-code-send"
    authentication_classes = [SoftJWTAuthentication]
    permission_classes = [AllowAny]
    channel = None

    def get_throttles(self):
        if self.channel == "phone":
            return [PhoneCodeRequestThrottle(), *sms_request_throttles()]
        if self.channel == "email":
            return [EmailCodeUserRequestThrottle()]
        return []

    def post(self, request, slug):
        target = resolve_target(request, slug, validated(SendCodeSerializer, request.data))
        self.channel = target.kind
        self.check_throttles(request)
        return send_code(request, target)


class FormCodeVerifyView(FormApiView):
    """``POST .../verification/verify/`` -> 200 ``{"verified": true, "challenge_id"[, "verification_token"]}``.

    The proof is consumed at submit; the per-code attempt limit bounds guessing (the throttle is per member)."""

    rate_limit_scope = "auth-code-verify"
    authentication_classes = [SoftJWTAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [EmailCodeVerifyThrottle]

    def post(self, request, slug):
        data = validated(VerifyCodeSerializer, request.data)
        target = resolve_target(request, slug, data)
        return Response(verify_code(target, code=data["code"], challenge_id=str(data["challenge_id"])))
