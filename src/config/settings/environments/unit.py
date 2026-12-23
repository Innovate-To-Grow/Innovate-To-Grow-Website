"""Fast settings for isolated unit tests, selected explicitly by CI test jobs.

Browser E2E and production checks use their separate settings modules. Keep
the default hashers available so existing password fixtures still verify.
"""

import os

from django.conf import global_settings

from .test import *  # noqa: F403

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
    *global_settings.PASSWORD_HASHERS,
]

# CI sets APP_UNDER_TEST only for the full per-app coverage job. Focused tests keep the default runner.
if os.environ.get("APP_UNDER_TEST") == "mcp_server":
    TEST_RUNNER = "apps.mcp_server.tests.helpers.parity.AdminParityRunner"
