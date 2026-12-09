"""
Public key API for password encryption in transit.

``public_key`` / ``key_id`` are the RSA-OAEP key (unchanged, read by every existing browser). ``kem`` is the hybrid
post-quantum key (HPKE, X-Wing ML-KEM-768 + X25519), present unless ``AUTH_PASSWORD_ENCRYPTION`` is ``rsa``; a browser
that can use it encrypts with it and labels the value ``hpke1:``, any other browser keeps using RSA-OAEP.
"""

import logging

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authn.services import get_public_key_pem
from apps.authn.services.security.hybrid.kem_manager import get_kem_public_key

logger = logging.getLogger(__name__)


def _kem_payload() -> dict | None:
    """The hybrid key to advertise, or None (RSA-only mode, or the hybrid key store failed: RSA still works)."""
    if getattr(settings, "AUTH_PASSWORD_ENCRYPTION", "hybrid_preferred") == "rsa":
        return None
    try:
        algorithm, public_key, key_id = get_kem_public_key()
    except Exception:
        logger.exception("Failed to retrieve hybrid public key; advertising RSA only")
        return None
    return {"algorithm": algorithm, "public_key": public_key, "key_id": key_id}


class PublicKeyView(APIView):
    """
    API endpoint to retrieve the current public key(s) for password encryption.
    """

    rate_limit_scope = "auth-challenge"

    authentication_classes = []
    permission_classes = [AllowAny]

    # noinspection PyUnusedLocal
    def get(self, request):
        """
        Get the current RSA public key PEM and key ID, plus the hybrid key when enabled.
        The client should use one of them to encrypt passwords before sending.
        """
        try:
            public_key_pem, key_id = get_public_key_pem()
        except Exception:
            logger.exception("Failed to retrieve public key")
            return Response(
                {"detail": "Failed to retrieve public key."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        payload = {"public_key": public_key_pem, "key_id": key_id}
        kem = _kem_payload()
        if kem is not None:
            payload["kem"] = kem
        return Response(payload, status=status.HTTP_200_OK)
