"""Request bodies of the form-scoped code endpoints (``verification/send/`` and ``verification/verify/``).

The ALTCHA proof fields of a send are read by ``guarded_send`` itself, not here."""

from rest_framework import serializers

ITEM_ID_MAX_LENGTH = 40
DESTINATION_MAX_LENGTH = 320


class SendCodeSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    field_id = serializers.CharField(max_length=ITEM_ID_MAX_LENGTH)
    destination = serializers.CharField(max_length=DESTINATION_MAX_LENGTH)


class VerifyCodeSerializer(SendCodeSerializer):
    challenge_id = serializers.UUIDField()
    code = serializers.RegexField(r"^\d{6}$")
