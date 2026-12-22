"""Migration 0052 deletes the request-limit rows of the retired CLI scopes and moves every other row off the
retired "cli" identity."""

import importlib

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase

from apps.core.models import RequestRateLimitPolicy, RequestRateLimitState

MIGRATION = importlib.import_module("apps.core.migrations.0052_retire_cli_request_limits")
RETIRED = ("cli", "view-cli-read", "view-cli-write")


class RetirementMigrationTests(TestCase):
    def setUp(self):
        cache.clear()
        # The models as the migration sees them (no custom save or clean), at the state 0052 starts from.
        loader = MigrationExecutor(connection).loader
        self.historical = loader.project_state([("core", "0051_graph_exception_reference_admin")]).apps

    def test_the_seeded_rows_have_no_cli_scope(self):
        self.assertFalse(RequestRateLimitPolicy.objects.filter(scope__in=RETIRED).exists())
        self.assertFalse(RequestRateLimitPolicy.objects.filter(identity="cli").exists())

    def _seed_stale_rows(self):
        # bulk_create skips the model's full_clean, which refuses scopes the settings no longer know.
        RequestRateLimitPolicy.objects.bulk_create(
            [
                RequestRateLimitPolicy(scope=scope, label=scope, identity=identity, manual_requests=60)
                for scope, identity in (("cli", "cli"), ("view-cli-read", "view"), ("view-cli-write", "view"))
            ]
            + [RequestRateLimitPolicy(scope="gone", label="Gone", identity="cli", manual_requests=1)]
        )
        for scope in RETIRED:
            RequestRateLimitState.objects.create(scope=scope, factor=0.5)
        RequestRateLimitPolicy.objects.filter(scope="member-read").update(identity="cli")
        RequestRateLimitPolicy.objects.filter(scope="auth-sign-in").update(
            description=MIGRATION.OLD_SIGN_IN_DESCRIPTION
        )

    def test_the_cleanup_deletes_the_cli_rows_and_moves_every_other_row_off_the_cli_identity(self):
        self._seed_stale_rows()
        kept = RequestRateLimitState.objects.exclude(scope__in=RETIRED).count()
        MIGRATION.retire_cli_request_limits(self.historical, None)
        self.assertFalse(RequestRateLimitPolicy.objects.filter(scope__in=RETIRED).exists())
        self.assertFalse(RequestRateLimitState.objects.filter(scope__in=RETIRED).exists())
        self.assertEqual(RequestRateLimitState.objects.count(), kept)
        self.assertFalse(RequestRateLimitPolicy.objects.filter(identity="cli").exists())
        self.assertEqual(RequestRateLimitPolicy.objects.get(scope="member-read").identity, "member")
        self.assertEqual(RequestRateLimitPolicy.objects.get(scope="gone").identity, MIGRATION.REPLACEMENT_IDENTITY)
        description = RequestRateLimitPolicy.objects.get(scope="auth-sign-in").description
        self.assertEqual(description, settings.REQUEST_RATE_LIMITS["scopes"]["auth-sign-in"]["description"])
        MIGRATION.retire_cli_request_limits(self.historical, None)  # idempotent
        self.assertEqual(RequestRateLimitPolicy.objects.get(scope="auth-sign-in").description, description)

    def test_a_sign_in_description_staff_never_saw_changed_is_kept_otherwise(self):
        RequestRateLimitPolicy.objects.filter(scope="auth-sign-in").update(description="Custom.")
        MIGRATION.retire_cli_request_limits(self.historical, None)
        self.assertEqual(RequestRateLimitPolicy.objects.get(scope="auth-sign-in").description, "Custom.")
