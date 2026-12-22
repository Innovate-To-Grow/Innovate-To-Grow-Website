"""The errors of the authorization server, split by who may see them.

``OAuthError`` is an RFC 6749 error a client is told about: as JSON from the token and revocation endpoints, or as
``error=`` on a redirect back to an already validated ``redirect_uri``. ``UntrustedRequestError`` is a request whose
client or redirect URI could not be validated: redirecting it would make the server an open redirector, so it is only
ever shown to the person in the browser. Both carry fixed, server-written text, never echoed input.
"""


class OAuthError(Exception):
    """An RFC 6749 error code plus a short, fixed description."""

    def __init__(self, error: str, description: str):
        super().__init__(description)
        self.error = error
        self.description = description

    def as_dict(self) -> dict:
        return {"error": self.error, "error_description": self.description}


class UntrustedRequestError(Exception):
    """The client or the redirect URI is not one we can redirect to; show ``public_message`` on an error page."""

    def __init__(self, public_message: str):
        super().__init__(public_message)
        self.public_message = public_message
