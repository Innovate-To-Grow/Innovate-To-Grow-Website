"""The form fields of an upload (``POST uploads/``, multipart). The file part is read and checked by the upload
service (type sniffing, size, quotas), so it is not a serializer field."""

from rest_framework import serializers

from .verification import ITEM_ID_MAX_LENGTH


class UploadSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    field_id = serializers.CharField(max_length=ITEM_ID_MAX_LENGTH)
