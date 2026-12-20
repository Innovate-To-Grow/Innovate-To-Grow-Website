"""A login session spans the access and refresh tokens issued for one sign-in."""

from uuid import uuid4

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken


class SessionRefreshToken(RefreshToken):
    """Stamp a new login before SimpleJWT registers it, and upgrade older refresh tokens on first rotation."""

    def __init__(self, token=None, verify=True):
        super().__init__(token, verify)
        # SimpleJWT copies custom claims into access tokens and preserves them when rotating the refresh token.
        if "sid" not in self:
            self["sid"] = uuid4().hex


def access_session_id(request) -> str:
    """Use only the JWT validated by DRF. A pre-upgrade access token can authorize edits until its own expiry."""
    token = request.auth
    if isinstance(token, AccessToken):
        session_id = token.get("sid", token.get("jti"))
        if isinstance(session_id, str) and session_id:
            return session_id
    raise AuthenticationFailed("Sign in again to confirm your identity.")
