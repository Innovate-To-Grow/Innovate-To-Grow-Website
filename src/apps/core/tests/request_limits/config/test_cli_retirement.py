"""The retired i2g-admin CLI leaves no request-limit trace: no scope, identity kind or fallback key, overrides that
still name them are refused, and migration 0052 removes the rows it seeded."""

import copy
import importlib
import json

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import RequestFactory, SimpleTestCase, TestCase

from apps.core.models import RequestRateLimitPolicy, RequestRateLimitState
from apps.core.models.base.site_controls.request_limits import IdentityKind
from apps.core.services.request_limits.classification import scopes
from config.settings.base.integrations import request_limits as limits_settings
from config.settings.base.integrations.request_limits.validation import load_request_limits, validate_request_limits
from config.settings.base.integrations.request_limits.validation.schema import IDENTITY_KINDS, SECTION_KEYS

MIGRATION = importlib.import_module("apps.core.migrations.0052_retire_cli_request_limits")
RETIRED = ("cli", "view-cli-read", "view-cli-write")


def broken(mutate):
    config = copy.deepcopy(settings.REQUEST_RATE_LIMITS)
    mutate(config)
    return config


class RetiredSettingsTests(SimpleTestCase):
    def test_the_defaults_validate_without_any_cli_entry(self):
        config = load_request_limits(limits_settings.DEFAULTS)
        validate_request_limits(config)
        self.assertFalse([name for name in config["scopes"] if name == "cli" or name.startswith("view-cli-")])
        self.assertFalse([spec for spec in config["scopes"].values() if spec["identity"] == "cli"])
        self.assertNotIn("cli", IDENTITY_KINDS)
        self.assertNotIn("cli", IdentityKind.values)
        self.assertEqual(set(config["fallback"]), set(SECTION_KEYS["fallback"]))
        self.assertFalse({"cli", "cli_prefix"} & set(config["fallback"]))

    def test_a_scope_counted_per_cli_token_is_refused(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "scopes.member-read.identity must be one of"):
            validate_request_limits(broken(lambda c: c["scopes"]["member-read"].update(identity="cli")))

    def test_the_retired_fallback_keys_are_refused(self):
        for key, value in (("cli_prefix", "/admin-api/"), ("cli", "member-read")):
            with self.subTest(key=key), self.assertRaisesMessage(ImproperlyConfigured, "fallback must have exactly"):
                validate_request_limits(broken(lambda c, k=key, v=value: c["fallback"].update({k: v})))

    def test_an_override_naming_the_cli_is_refused_at_startup(self):
        for overrides, where in (
            ({"fallback": {"cli_prefix": "/admin-api/"}}, "fallback.cli_prefix"),
            ({"scopes": {"cli": {"requests": 10}}}, "scopes.cli"),
            ({"scopes": {"view-cli-read": {"requests": 10}}}, "scopes.view-cli-read"),
        ):
            with self.subTest(where=where):
                with self.assertRaisesMessage(ImproperlyConfigured, f"{where} is not a request-limit setting"):
                    load_request_limits(limits_settings.DEFAULTS, json.dumps(overrides))

    def test_the_old_cli_prefix_falls_back_like_any_other_path(self):
        factory = RequestFactory()
        for method, signed_in, expected in (
            ("GET", False, "public-read"),
            ("POST", False, "public-write"),
            ("GET", True, "member-read"),
            ("DELETE", True, "member-write"),
        ):
            with self.subTest(method=method, signed_in=signed_in):
                self.assertEqual(scopes.fallback("/admin-api/x/", method, signed_in), expected)
        request = factory.get("/admin-api/records/core/x/", HTTP_AUTHORIZATION="Bearer opaque")
        self.assertEqual(scopes.classify(request, lambda r: None).scope, "public-read")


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
