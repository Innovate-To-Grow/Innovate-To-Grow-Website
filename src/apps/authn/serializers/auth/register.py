"""
Registration serializer for user signup.
"""

from __future__ import annotations

import re

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from apps.authn.models.security import EmailAuthChallenge
from apps.authn.services import (
    get_pending_registration_member,
    issue_email_challenge,
    normalize_email,
    registration_email_conflicts,
)
from apps.authn.services.email.challenges.registration_password import new_registration_token

from ..shared.encrypted_passwords import decrypt_password_pair
from .pending_member import PendingMemberMixin

Member = get_user_model()

_HTML_TAG_RE = re.compile(r"<[^>]+>")


class RegisterSerializer(PendingMemberMixin, serializers.Serializer):
    """
    Serializer for user registration.
    Requires email and password. Optionally accepts first_name, last_name, organization.
    Passwords should be RSA encrypted with the public key.
    """

    email = serializers.EmailField(
        required=True,
        help_text="Email address for registration.",
    )
    password = serializers.CharField(
        write_only=True,
        required=True,
        help_text="RSA encrypted password (base64 encoded).",
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        help_text="RSA encrypted password confirmation (base64 encoded).",
    )
    key_id = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Key ID used for encryption (for key rotation handling).",
    )
    first_name = serializers.CharField(
        required=True,
        max_length=150,
        help_text="User's first name.",
    )
    last_name = serializers.CharField(
        required=True,
        max_length=150,
        help_text="User's last name.",
    )
    organization = serializers.CharField(
        required=True,
        max_length=255,
        help_text="Organization or company the user belongs to.",
    )
    title = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        help_text="Job title or position.",
    )

    # noinspection PyMethodMayBeStatic
    def validate_first_name(self, value: str) -> str:
        if _HTML_TAG_RE.search(value):
            raise serializers.ValidationError("First name must not contain HTML tags.")
        return value

    # noinspection PyMethodMayBeStatic
    def validate_last_name(self, value: str) -> str:
        if _HTML_TAG_RE.search(value):
            raise serializers.ValidationError("Last name must not contain HTML tags.")
        return value

    # noinspection PyAttributeOutsideInit
    def validate_email(self, value: str) -> str:
        email_lower = normalize_email(value)
        pending_member = get_pending_registration_member(email_lower)
        if registration_email_conflicts(
            email_lower,
            exclude_member_id=pending_member.pk if pending_member else None,
            allow_unclaimed=True,
        ):
            raise serializers.ValidationError("Unable to register with this email address.")
        self._pending_member = pending_member
        return email_lower

    # noinspection PyMethodMayBeStatic
    def validate(self, attrs: dict) -> dict:
        candidate = Member(
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
            organization=attrs.get("organization", ""),
            title=attrs.get("title", ""),
        )
        attrs["_decrypted_password"] = decrypt_password_pair(
            attrs,
            password_key="password",
            confirm_key="password_confirm",
            user=candidate,
            request=self.context.get("request"),
        )
        return attrs

    def create(self, validated_data: dict) -> Member:
        """
        Create a new user with the validated data.
        User is created or updated as inactive until email is verified.
        """
        email = validated_data["email"]
        password = validated_data["_decrypted_password"]

        first_name = validated_data.get("first_name", "")
        last_name = validated_data.get("last_name", "")
        organization = validated_data.get("organization", "")
        title = validated_data.get("title", "")
        candidate = Member(
            first_name=first_name,
            last_name=last_name,
            organization=organization or "",
            title=title or "",
        )
        try:
            validate_password(password, user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc

        member = getattr(self, "_pending_member", None)
        if member is None:
            member = self._create_pending_member(email, first_name, last_name)

        member.first_name = first_name
        member.last_name = last_name
        member.is_active = False
        # Whoever calls /register/ need not own the address, so the chosen password waits on this request's
        # challenge (applied only when this caller's token comes back with the code) and the pending member keeps
        # an unusable one. See services/email/challenges/registration_password.py.
        member.set_unusable_password()

        member.organization = organization or ""
        member.title = title or ""
        # Validation and the fallback lookup can race with an administrator's
        # deactivation. Check the pending flag in the same database statement
        # that writes the profile/password, rather than trusting a stale Member.
        member.updated_at = timezone.now()
        updated = Member.objects.filter(pk=member.pk, is_active=False, registration_pending=True).update(
            first_name=member.first_name,
            last_name=member.last_name,
            organization=member.organization,
            title=member.title,
            password=member.password,
            updated_at=member.updated_at,
        )
        if updated != 1:
            raise serializers.ValidationError({"email": "Unable to register with this email address."})

        token, token_hash = new_registration_token()
        issue_email_challenge(
            member=member,
            purpose=EmailAuthChallenge.Purpose.REGISTER,
            target_email=email,
            link_flow="register",
            link_source="register",
            pending_password=make_password(password),
            registration_token_hash=token_hash,
        )
        # Returned to this caller only (RegisterView); /register/verify-code/ needs it to apply the password.
        self.registration_token = token

        return member
