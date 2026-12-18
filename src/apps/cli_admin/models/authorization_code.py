"""Kept only because ``cli_admin/migrations/0001_initial.py`` references this callable by dotted path."""

from datetime import timedelta

from django.utils import timezone

# The retired CLI authorization-code lifetime (was ``auth.constants.AUTH_CODE_TTL``).
AUTH_CODE_TTL = timedelta(seconds=60)


def default_auth_code_expiry():
    return timezone.now() + AUTH_CODE_TTL
