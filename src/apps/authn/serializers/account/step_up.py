"""Request bodies of the account step-up flow (the profile edit itself is validated by ``verified_profile``)."""

from rest_framework import serializers


class StepUpContactSerializer(serializers.Serializer):
    """One of the member's verified contacts: ``contact_kind`` "email" or "phone" and the contact's id."""

    contact_kind = serializers.ChoiceField(choices=["email", "phone"])
    contact_id = serializers.UUIDField()


class StepUpVerifySerializer(StepUpContactSerializer):
    """The code the member received, for the challenge the request step returned."""

    challenge_id = serializers.UUIDField()
    code = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "Enter the 6-digit code."})
