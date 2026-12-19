"""Kept only because ``cli_admin/migrations/0001_initial.py`` references this callable by dotted path."""

from datetime import timedelta

from django.utils import timezone

# The retired CLI access-token lifetime (was ``auth.constants.ACCESS_TOKEN_TTL``).
ACCESS_TOKEN_TTL = timedelta(hours=8)


def default_access_token_expiry():
    return timezone.now() + ACCESS_TOKEN_TTL
