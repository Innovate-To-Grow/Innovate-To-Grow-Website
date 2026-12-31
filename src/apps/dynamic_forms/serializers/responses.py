"""Request bodies of submitting, editing and saving progress (shape only: answers are checked by the services)."""

from rest_framework import serializers


class AnswersField(serializers.DictField):
    """``{"<item id>": <answer>}``: any JSON values; the submission service validates each one."""

    def __init__(self, **kwargs):
        super().__init__(allow_empty=True, **kwargs)


class SubmitResponseSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    submission_key = serializers.UUIDField()
    source = serializers.DictField()
    answers = AnswersField()


class UpdateResponseSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    answers = AnswersField()


class SaveDraftSerializer(serializers.Serializer):
    version_id = serializers.UUIDField()
    submission_key = serializers.UUIDField(required=False)
    answers = AnswersField()
