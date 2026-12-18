"""Logout view — blacklists the supplied refresh token and revokes the member's account step-up grants."""

import logging
from collections.abc import Mapping

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

logger = logging.getLogger(__name__)


class LogoutView(APIView):
    """Blacklist the caller's refresh token so it can no longer be used.

    Runs no authentication (the refresh token in the body is the credential), so an expired or otherwise
    invalid access token can't block logout.
    """

    rate_limit_scope = "member-write"

    permission_classes = [AllowAny]
    # Authenticated by the refresh token in the body: a stale, expired or other-account Bearer must never 401 this.
    authentication_classes = []

    # noinspection PyMethodMayBeStatic
    def post(self, request):
        # A JSON body may be any value (null, a list, ...); only an object can carry the refresh token.
        data = request.data
        refresh = data.get("refresh", "") if isinstance(data, Mapping) else ""
        if not isinstance(refresh, str) or not refresh.strip():
            return Response({"detail": "Refresh token is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            token = RefreshToken(refresh)
            token.blacklist()
        except (TokenError, UnicodeEncodeError):  # the latter: a lone surrogate can't be decoded as a JWT at all
            return Response({"detail": "Invalid or already-blacklisted token."}, status=status.HTTP_400_BAD_REQUEST)
        _revoke_step_up(token)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _revoke_step_up(token) -> None:
    """A grant must not outlive the sign-out it was made in: an access token issued before logout stays valid for up
    to an hour, so a lingering copy of the grant could otherwise still change the account. Revokes every live grant
    of the member (a grant is not bound to one session; another device needs one more code)."""
    from apps.authn.models import Member
    from apps.authn.services.account import revoke_step_up_grants

    member = Member.objects.filter(pk=token.get(api_settings.USER_ID_CLAIM)).first()
    if member is not None:
        revoke_step_up_grants(member)
